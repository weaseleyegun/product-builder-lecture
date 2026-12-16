"""매일 자동 실행 기록(auto/runs.jsonl)을 사람이 보는 리포트(auto/report.md)로 만든다. 리포트는 docs/private 아래에만 둔다(커밋 안 함)."""
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from .audit import SUSPECT, load_audit_state
from ..generate.state import STREAK_NEEDED, load_config, pending_count, streak
from ..generate.state import load_state as load_gen_state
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


def build_gen_section(gen_runs: list[dict], state, config: dict, now: datetime, kind: str = "song_quiz") -> list[str]:
    """P5 생성 섹션. 생성 기록도 상태도 없으면 빈 목록(섹션 없음)."""
    if not gen_runs and not state.entries:
        return []
    L = ["## 생성", ""]
    if gen_runs:
        L += ["| 날짜 | 실행 | 상태 | 제목 | 곡 | 기계 판정 | 사유 |", "|---|---|---|---|---|---|---|"]
        for r in reversed(gen_runs[-3:]):
            ok = {True: "ok", False: "검토"}.get(r.get("machine_ok"), "-")
            why = r.get("reason") or (r.get("error") or "")[:60] or "-"
            L.append(f"| {str(r.get('started_at') or '')[:16]} | {r.get('run_id', '?')} | {r.get('status', '?')} "
                     f"| {r.get('title') or '-'} | {_n(r, 'songs')} | {ok} | {why} |")
        L.append("")
    drops = Counter(a.get("stage_failed") for r in gen_runs[-RECENT:] for a in r.get("attempts") or [] if a.get("stage_failed"))
    L.append("- 단계별 탈락(최근 %d회 합계): %s" % (min(RECENT, len(gen_runs)), ", ".join(f"{k} {v}" for k, v in sorted(drops.items())) or "없음"))
    mine = [e for e in state.entries if e.kind == kind]
    ok_n = sum(1 for e in mine if e.machine_ok)
    L.append(f"- 기계 판정 ok 비율: {'-' if not mine else f'{round(100 * ok_n / len(mine))}%'} ({ok_n}/{len(mine)})")
    out = Counter(e.outcome for e in mine)
    L.append("- 사람 결과: " + ", ".join(f"{o} {out.get(o, 0)}" for o in ("as_is", "edited", "rejected", "pending")))
    on = config.get("auto_publish", {}).get(kind) is True
    L.append(f"- 노래 퀴즈 연속 통과: {streak(state, kind, now)} / {STREAK_NEEDED} · 대기 {pending_count(state, kind)} · 자동 공개 {'ON' if on else 'OFF'}")
    # 사람이 봐야 하는 것: 최근 실행에서 못 내린 퀴즈, 내린 퀴즈, 스위치가 꺼진 이유
    for r in gen_runs[-RECENT:]:
        rid = r.get("run_id", "?")
        if r.get("unpublish_failed"):
            L.append(f"- ⚠ {rid} 내리지 못한 퀴즈: {', '.join(r['unpublish_failed'])} (관리자 화면에서 직접 비공개로)")
        if r.get("unpublished"):
            L.append(f"- {rid} 점검 의심으로 내린 퀴즈: {', '.join(r['unpublished'])}")
        if r.get("switch_disabled"):
            L.append(f"- ⚠ {rid} 자동 공개 꺼짐: {r['switch_disabled']}")
    L.append("")
    return L


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def build_promo_section(promo_runs: list[dict], ref_stats: dict | None, now: datetime) -> list[str]:
    """P6 홍보·유입 섹션. 홍보 기록도 출처 통계도 없으면 빈 목록(섹션 없음)."""
    rows = (ref_stats or {}).get("rows") or []
    if not promo_runs and not rows:
        return []
    L = ["## 홍보·유입", ""]
    if promo_runs:
        L += ["| 날짜 | 실행 | 상태 | 영상 | 부족 사유 |", "|---|---|---|---|---|"]
        for r in reversed(promo_runs[-7:]):
            why = "; ".join(str(x) for x in r.get("short") or []) or r.get("reason") or (r.get("error") or "")[:60] or "-"
            L.append(f"| {str(r.get('started_at') or '')[:16]} | {r.get('run_id', '?')} | {r.get('status', '?')} "
                     f"| {len(r.get('videos') or [])} | {why} |")
        L.append("")
    if rows:
        L += ["| 출처 | 7일 플레이 | 7일 세션 | 28일 플레이 | 28일 세션 |", "|---|---|---|---|---|"]
        for r in sorted(rows, key=lambda r: _n(r, "plays28"), reverse=True):
            ref = "(출처 없음)" if r.get("ref") == "(none)" else r.get("ref", "?")
            L.append(f"| {ref} | {_n(r, 'plays7')} | {_n(r, 'sessions7')} | {_n(r, 'plays28')} | {_n(r, 'sessions28')} |")
        L.append("")
        L += [f"- 출처 통계 기준: {(ref_stats or {}).get('generated_at') or '알 수 없음'}", ""]
    return L


def build_report(runs: list[dict], *, songs_done: int, songs_total: int | None, open_suspects: int, dead_open: int,
                 gen: list[str] | None = None, promo: list[str] | None = None) -> str:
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
          f"- LLM 이 걸러낸 오탐 비율(근사): {ratio}", ""]
    L += gen or []
    L += promo or []
    L += [f"지표 뜻은 {GUIDE}", ""]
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
    try:   # 생성 섹션이 깨져도 별칭 리포트는 쓴다
        gen = build_gen_section(_read_runs(auto / "gen_runs.jsonl"), load_gen_state(auto / "generate_state.json"),
                                load_config(auto / "generate_config.json"), datetime.now())
    except Exception as e:  # noqa: BLE001 — 깨진 생성 기록 한 줄이 별칭 리포트를 막으면 안 된다
        gen = ["## 생성", "", f"생성 섹션 읽기 실패: {type(e).__name__}", ""]
    try:   # 홍보 섹션이 깨져도 별칭 리포트는 쓴다
        promo = build_promo_section(_read_runs(auto / "promo_runs.jsonl"), _read_json(auto / "ref_stats.json"), datetime.now())
    except Exception as e:  # noqa: BLE001
        promo = ["## 홍보·유입", "", f"홍보 섹션 읽기 실패: {type(e).__name__}", ""]
    md = build_report(runs, songs_done=len(load_state(auto / "state.json")), songs_total=total,
                      open_suspects=len(suspects), dead_open=sum(1 for r in suspects if r.get("verdict") == "dead"), gen=gen, promo=promo)
    out = auto / "report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    return out


def main() -> None:
    from ..config import REPO, RUNS_DIR
    print(write_report(RUNS_DIR, REPO / "docs" / "private" / "alias_targets.json"))


if __name__ == "__main__":
    sys.exit(main())
