"""실행 요약(지표)과 검수 시트."""
import json
import math
from collections import Counter
from pathlib import Path

from .models import EnrichResult
from .text import norm


def _p95(values: list[float]) -> float:
    s = sorted(values)
    return s[max(math.ceil(0.95 * len(s)) - 1, 0)]   # 최근접 순위법


def summarize(results: list[EnrichResult]) -> dict:
    high = low = songs_with_high = songs_with_alias = displays = errors = 0
    dropped: Counter = Counter()
    unavailable: Counter = Counter()
    latencies: list[float] = []
    prompt_tokens = completion_tokens = 0
    for r in results:
        errors += 1 if r.error else 0
        h = sum(1 for a in r.aliases if a.grade == "HIGH")
        high += h
        low += len(r.aliases) - h
        songs_with_high += 1 if h else 0
        songs_with_alias += 1 if r.aliases else 0
        displays += 1 if r.display else 0
        dropped.update(d.reason for d in r.dropped)
        unavailable.update(r.unavailable_sources)
        if r.metrics:
            prompt_tokens += r.metrics.prompt_tokens
            completion_tokens += r.metrics.completion_tokens
            if r.metrics.latency_s > 0:   # 근거가 없어 모델을 부르지 않은 곡(0초)은 지연 통계에서 뺀다
                latencies.append(r.metrics.latency_s)
    return {
        "songs": len(results), "errors": errors, "high": high, "low": low,
        "songs_with_high": songs_with_high, "songs_with_any_alias": songs_with_alias, "display_suggestions": displays,
        "dropped": dict(dropped), "unavailable_sources": dict(unavailable),
        "latency_mean_s": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
        "latency_p95_s": round(_p95(latencies), 3) if latencies else 0.0,
        "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
    }


def _snippet(r: EnrichResult, alias: str) -> str:
    a = norm(alias)
    for e in r.evidence:
        if a and a in norm(e.text):
            return f"[{e.source}] {e.text[:100]}"
    return ""


def write_review_sheet(results: list[EnrichResult], out_dir: Path) -> None:
    """LOW 별칭과 표시 이름 제안만 검수 대상이다. approve.template.json 의 approve 를 true 로 바꿔 승인한다(HIGH 는 자동 적용이라 없다)."""
    out_dir = Path(out_dir)
    template: list[dict] = []
    md = ["# 검수 대기 (LOW 별칭 · 표시 이름 제안)", "",
          "승인할 항목은 `approve.template.json` 에서 `\"approve\": true` 로 바꾼 뒤 `node scripts/alias_apply.mjs <이 폴더> --approve <그 파일>` 로 반영한다.", ""]
    for r in results:
        if r.error:
            continue
        low = [a for a in r.aliases if a.grade == "LOW"]
        if not low and not r.display:
            continue
        md.append(f"## {r.song.artist} - {r.song.title}  (`{r.song.key}`)")
        for a in low:
            template.append({"song_key": r.song.key, "alias": a.text, "approve": False})
            warn = f", 경고: {', '.join(a.warnings)}" if a.warnings else ""
            md.append(f"- 별칭 **{a.text}** — 근거: {', '.join(a.sources)}, 유튜브 서로 다른 채널 {a.yt_hits}곳{warn}")
            snip = _snippet(r, a.text)
            if snip:
                md.append(f"  > {snip}")
        if r.display:
            template.append({"song_key": r.song.key, "display": r.display.text, "approve": False})
            md.append(f"- 표시 이름 제안 **{r.display.text}** — 근거: {', '.join(r.display.sources)}")
        md.append("")
    if not template:
        md.append("검수 대기 항목이 없습니다.")
    md += ["", "## 자동 적용 예정(HIGH) — 훑어보기", "",
           "승인 대상이 아니라 `--apply` 때 그대로 반영되는 별칭이다. 가수·채널·앨범 이름처럼 엉뚱한 것이 섞였는지 눈으로 확인한다.", ""]
    high = [(r, a) for r in results if not r.error for a in r.aliases if a.grade == "HIGH"]
    for r, a in high:
        md.append(f"- {r.song.artist} - {r.song.title}: **{a.text}** — 근거: {', '.join(a.sources)}, 유튜브 서로 다른 채널 {a.yt_hits}곳")
    if not high:
        md.append("없습니다.")
    (out_dir / "approve.template.json").write_text(json.dumps(template, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "review.md").write_text("\n".join(md) + "\n", encoding="utf-8")
