"""매일 자동 실행 기록(auto/runs.jsonl)을 사람이 보는 리포트(auto/report.md)로 만든다. 리포트는 docs/private 아래에만 둔다(커밋 안 함)."""
import json
import sys
from collections import Counter
from pathlib import Path

from .audit import SUSPECT, load_audit_state
from .state import load_state

RECENT = 14
GUIDE = "docs/alias-pipeline-ops-guide.md"


def _n(r: dict, k: str) -> int:
    return int(r.get(k) or 0)


def _f(v) -> str:
    return "-" if v is None else f"{float(v):.1f}"


def _read_runs(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue  # 깨진 줄은 건너뛴다
    return out


def build_report(runs: list[dict], *, songs_done: int, songs_total: int | None, open_suspects: int, dead_open: int) -> str:
    L = ["# 별칭 자동 실행 리포트", ""]
    remaining = "알 수 없음" if songs_total is None else str(max(songs_total - songs_done, 0))
    total_txt = "알 수 없음" if songs_total is None else str(songs_total)
    if not runs:
        L += ["실행 기록 없음", ""]
    else:
        L += [f"## 최근 {min(RECENT, len(runs))}회", "",
              "| 날짜 | 실행 | 상태 | 곡 | HIGH | 반영 | LOW 대기 | 오류 | 포기 | 지연 평균/p95(초) | 점검 | 새 의심 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in reversed(runs[-RECENT:]):
            st = r.get("status", "?") + (f"@{r['step']}" if r.get("status") == "failed" and r.get("step") else "")
            L.append(f"| {str(r.get('started_at') or '')[:16]} | {r.get('run_id', '?')} | {st} | {_n(r, 'songs')} | {_n(r, 'high_songs')} "
                     f"| {_n(r, 'applied')} | {_n(r, 'low_review')} | {_n(r, 'errors')} | {_n(r, 'gave_up')} "
                     f"| {_f(r.get('latency_mean_s'))}/{_f(r.get('latency_p95_s'))} | {_n(r, 'audited')} | {_n(r, 'audit_new_suspects')} |")
        L.append("")
        failed = Counter(r.get("step") or "?" for r in runs if r.get("status") == "failed")
        by_step = ", ".join(f"{k} {v}" for k, v in sorted(failed.items())) or "없음"
        L += ["## 누적", "",
              f"- 처리한 곡(실행 합계): {sum(_n(r, 'songs') for r in runs)}",
              f"- 반영 문제 누적: {sum(_n(r, 'applied') for r in runs)}",
              f"- needs_review {sum(1 for r in runs if r.get('status') == 'needs_review')}회",
              f"- 실패 {sum(failed.values())}회 (단계별: {by_step})",
              f"- 실행 {len(runs)}회", ""]
    L += ["## 진행", "", f"- 처리 완료 곡: {songs_done} / 전체 {total_txt}", f"- 남은 곡: {remaining}", ""]
    cleared = sum(_n(r, "audit_llm_cleared") for r in runs)
    kept = sum(_n(r, "audit_new_suspects") - _n(r, "audit_dead") for r in runs)  # 새 의심 중 different·unsure
    ratio = "-" if cleared + kept == 0 else f"{round(100 * cleared / (cleared + kept))}%"
    L += ["## 점검", "", f"- 열린 의심: {open_suspects}", f"- 영상 없음(열린 것 중): {dead_open}",
          f"- LLM 이 걸러낸 오탐 비율(근사): {ratio}", "", f"지표 뜻은 {GUIDE}", ""]
    return "\n".join(L)


def write_report(runs_dir: Path, targets_path: Path | None) -> Path:
    auto = Path(runs_dir) / "auto"
    runs = _read_runs(auto / "runs.jsonl")
    total = None
    live_ids = None  # 대상 파일에 아직 있는 영상 문제 id. 파일이 없거나 못 읽으면 None(전부 센다)
    if targets_path and Path(targets_path).exists():
        try:
            data = json.loads(Path(targets_path).read_text(encoding="utf-8"))
            total = len(data.get("songs", []))
            live_ids = {v.get("question_id") for v in data.get("videos", [])}
        except (ValueError, OSError, AttributeError):
            total, live_ids = None, None
    audit = load_audit_state(auto / "audit_state.json")
    suspects = [r for qid, r in audit.items()
                if r.get("verdict") in SUSPECT and (live_ids is None or qid in live_ids)]
    md = build_report(runs, songs_done=len(load_state(auto / "state.json")), songs_total=total,
                      open_suspects=len(suspects), dead_open=sum(1 for r in suspects if r.get("verdict") == "dead"))
    out = auto / "report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    return out


def main() -> None:
    from ..config import REPO, RUNS_DIR
    print(write_report(RUNS_DIR, REPO / "docs" / "private" / "alias_targets.json"))


if __name__ == "__main__":
    sys.exit(main())
