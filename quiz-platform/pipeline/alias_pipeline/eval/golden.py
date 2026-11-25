"""골든셋: 사람이 라벨한 정답 별칭(accept)과 받아들이면 안 되는 별칭(reject). 파이프라인 결과를 채점해 모델을 비교한다.

고정 관문: **HIGH 등급 별칭이 reject 에 걸린 수는 0** 이어야 한다(`high_reject_hits`). 나머지 수치 목표는 측정 후 사람이 정한다."""
import json
import random
from pathlib import Path

from pydantic import BaseModel, Field

from ..models import EnrichResult, Song
from ..report import summarize
from ..text import norm

_EVIDENCE_DROPS = {"not_in_evidence", "quote_not_in_evidence"}


class GoldenSong(BaseModel):
    artist: str
    title: str
    accept: list[str] = Field(default_factory=list)
    reject: list[str] = Field(default_factory=list)
    note: str = ""


class SongScore(BaseModel):
    tp: int
    fp: int
    fn: int
    high_fp: int               # HIGH 인데 accept 에 없는 것
    reject_hits: int           # 유지된(HIGH+LOW) 별칭 중 reject 에 걸린 것
    high_reject_hits: int      # 그중 HIGH — 고정 관문(0 이어야 한다)
    raw_hallucinations: int    # 근거에 없다는 이유로 검증기가 버린 별칭 수(모델이 지어낸 것)
    error: bool = False


class ModelReport(BaseModel):
    model: str
    songs: int
    precision: float | None
    recall: float | None
    high_precision: float | None
    high_reject_hits: int
    hallucination_rate: float
    error_rate: float
    latency_mean_s: float
    latency_p95_s: float
    prompt_tokens: int
    completion_tokens: int


def load_golden(path: Path) -> list[GoldenSong]:
    return [GoldenSong.model_validate(x) for x in json.loads(Path(path).read_text(encoding="utf-8"))]


def labeled(golden: list[GoldenSong]) -> list[GoldenSong]:
    """라벨이 있는 곡만(초안 파일의 빈 항목은 건너뛴다)."""
    return [g for g in golden if g.accept or g.reject]


def score_song(result: EnrichResult, g: GoldenSong) -> SongScore:
    accept = {norm(x) for x in g.accept}
    reject = {norm(x) for x in g.reject}
    kept = [(norm(a.text), a.grade) for a in result.aliases]
    kept_set = {k for k, _ in kept}
    tp = sum(1 for k, _ in kept if k in accept)
    high = [k for k, grade in kept if grade == "HIGH"]
    error = bool(result.error)
    return SongScore(
        tp=tp, fp=len(kept) - tp, fn=len(accept) if error else len(accept - kept_set),
        high_fp=sum(1 for k in high if k not in accept),
        reject_hits=sum(1 for k, _ in kept if k in reject),
        high_reject_hits=sum(1 for k in high if k in reject),
        raw_hallucinations=sum(1 for d in result.dropped if d.reason in _EVIDENCE_DROPS),
        error=error,
    )


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def aggregate(model: str, scores: list[SongScore], results: list[EnrichResult]) -> ModelReport:
    tp, fp, fn = (sum(getattr(s, f) for s in scores) for f in ("tp", "fp", "fn"))
    high_total = sum(1 for r in results for a in r.aliases if a.grade == "HIGH")
    proposed = sum(len(r.aliases) + len(r.dropped) for r in results)
    stats = summarize(results)
    return ModelReport(
        model=model, songs=len(scores),
        precision=_ratio(tp, tp + fp), recall=_ratio(tp, tp + fn),
        high_precision=_ratio(high_total - sum(s.high_fp for s in scores), high_total),
        high_reject_hits=sum(s.high_reject_hits for s in scores),
        hallucination_rate=sum(s.raw_hallucinations for s in scores) / proposed if proposed else 0.0,
        error_rate=sum(1 for s in scores if s.error) / len(scores) if scores else 0.0,
        latency_mean_s=stats["latency_mean_s"], latency_p95_s=stats["latency_p95_s"],
        prompt_tokens=stats["prompt_tokens"], completion_tokens=stats["completion_tokens"],
    )


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def render_comparison(reports: dict[str, ModelReport]) -> str:
    rows = ["| 모델 | 곡 | 정밀도 | 재현율 | HIGH 정밀도 | 관문(HIGH∩reject=0) | 환각률 | 오류율 | 지연 평균/p95(s) | 토큰(입력/출력) |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for name, r in reports.items():
        gate = "통과" if r.high_reject_hits == 0 else f"**관문 실패({r.high_reject_hits})**"
        rows.append(f"| {name} | {r.songs} | {_pct(r.precision)} | {_pct(r.recall)} | {_pct(r.high_precision)} | {gate} | "
                    f"{_pct(r.hallucination_rate)} | {_pct(r.error_rate)} | {r.latency_mean_s:.1f} / {r.latency_p95_s:.1f} | "
                    f"{r.prompt_tokens} / {r.completion_tokens} |")
    return "\n".join(rows)


def sample_golden_candidates(songs: list[Song], n: int, seed: int) -> list[dict]:
    """골든셋 초안용 표본: priority 0 은 전부, 나머지는 priority 1·2 에서 반반(한쪽이 모자라면 다른 쪽에서). 라벨은 비워 둔다."""
    rnd = random.Random(seed)
    p0 = [s for s in songs if s.priority == 0][:n]
    p1 = [s for s in songs if s.priority == 1]
    p2 = [s for s in songs if s.priority == 2]
    rest = max(n - len(p0), 0)
    k1 = min(len(p1), (rest + 1) // 2)
    k2 = min(len(p2), rest - k1)
    k1 = min(len(p1), rest - k2)
    picked = p0 + rnd.sample(p1, k1) + rnd.sample(p2, k2)
    return [{"artist": s.artist, "title": s.title, "accept": [], "reject": [], "note": ""} for s in picked]
