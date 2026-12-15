"""매일 자동 실행 한 번: 대상 → 새·변경 곡 고르기 → 별칭 생성·검증 → (안전장치) → HIGH 반영 → 되돌리기 SQL → 반영 검증
→ LOW 검토 목록 → 상태·지표 기록. 외부 호출(Node CLI·Ollama)은 Deps 로 주입한다(테스트는 가짜, 운영은 deps.LocalDeps).

실패해도 예외를 밖으로 던지지 않고 RunSummary(status=failed, step, error)로 돌려준다. 실패한 실행은 상태(state.json)를
바꾸지 않으므로 다음 실행이 같은 곡을 다시 시도한다(enrich 는 이어하기, 반영은 멱등)."""
import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Literal, Protocol

from pydantic import BaseModel, Field

from ..models import EnrichResult, Song
from ..pipeline import load_targets, read_results
from .audit import MAX_AUDIT, VideoQ, _KIND, apply_audit, load_audit_state, load_videos, save_audit_state, select_audit, write_audit_files
from .monitor import write_report
from .review import dryrun_added, low_candidates, other_titles_from, write_review
from .state import MAX_FAILS, bump_fails, load_fails, load_state, mark_done, save_fails, save_state, seed_from_runs, select_new

# 검증기 이상 징후 안전장치: 처리 곡 수 대비 HIGH 곡 비율이 이보다 크면 자동 반영하지 않는다(처리 곡이 RATIO_MIN_SONGS 이상일 때만).
# 고정 곡 수 상한(처음 설계의 40곡)은 두지 않는다: 하루 300곡이면 정상 비율(P2 실측 14.6%)로도 40곡을 넘기 때문이다.
HIGH_MAX_RATIO = 0.30
RATIO_MIN_SONGS = 10
HIGH_LIST_MAX = 15

Status = Literal["queued", "running", "succeeded", "failed", "needs_review", "skipped"]


class StepFailed(Exception):
    def __init__(self, step: str, detail: str):
        super().__init__(f"{step}: {detail}")
        self.step, self.detail = step, detail


class Deps(Protocol):
    def now(self) -> datetime: ...
    def export_targets(self) -> Path: ...
    def enrich(self, targets: list[Song], out_dir: Path) -> dict: ...
    def apply(self, out_dir: Path, *, apply: bool, approve: Path | None) -> dict: ...
    def verify(self, batch_id: str) -> dict: ...
    def rollback_sql(self, batch_id: str) -> str: ...
    def audit_videos(self, items: list[VideoQ], out_dir: Path) -> list[dict]: ...
    def audit_llm(self): ...


class RunSummary(BaseModel):
    run_id: str
    status: Status
    step: str | None = None
    started_at: str
    finished_at: str | None = None
    songs: int = 0
    high_songs: int = 0
    applied: int = 0
    unchanged: int = 0
    rejected: int = 0
    low_review: int = 0
    errors: int = 0
    gave_up: int = 0   # 이번 실행으로 오류 MAX_FAILS 번에 닿아 더 이상 고르지 않을 곡 수
    latency_mean_s: float | None = None
    latency_p95_s: float | None = None
    out_dir: str | None = None
    rollback_sql_path: str | None = None
    high_list: list[str] = Field(default_factory=list)
    error: str | None = None
    audited: int = 0
    audit_new_suspects: int = 0
    audit_dead: int = 0        # 새 의심 중 영상 없음
    audit_llm_cleared: int = 0
    audit_held: int = 0
    audit_suspect_list: list[str] = Field(default_factory=list)
    audit_error: str | None = None


def _applied_run_dirs(runs_dir: Path) -> list[Path]:
    """실제로 운영에 반영한 사람 실행 폴더: apply-apply-*.json(반영 리포트) 또는 rollback.sql(나눠서 반영한 배치) 이 있다.
    시험 실행·평가 폴더는 '처리함'이 아니다."""
    if not runs_dir.exists():
        return []
    return sorted(d for d in runs_dir.iterdir()
                  if d.is_dir() and not d.name.startswith("auto") and (any(d.glob("apply-apply-*.json")) or (d / "rollback.sql").exists()))


def _past_results(runs_dir: Path, run_id: str) -> list[EnrichResult]:
    """지난 실행(사람이 반영한 폴더 + 자동 실행 폴더)의 결과. LOW 검토에서 '다른 곡의 이름'을 거르는 데만 쓴다."""
    dirs = set(_applied_run_dirs(runs_dir))
    dirs |= {d for d in runs_dir.glob("auto-*") if d.is_dir() and d.name != run_id}
    out: list[EnrichResult] = []
    for d in sorted(dirs):
        p = d / "results.jsonl"
        if p.exists():
            try:
                out.extend(read_results(p))
            except Exception:  # noqa: BLE001 — 깨진 옛 파일은 거르기 참고용이라 건너뛴다
                continue
    return out


def _has_high(r: EnrichResult) -> bool:
    return any(a.grade == "HIGH" for a in r.aliases)


def high_guard_tripped(songs: int, high_songs: int) -> bool:
    return songs >= RATIO_MIN_SONGS and high_songs > HIGH_MAX_RATIO * songs


def run_auto(deps: Deps, *, runs_dir: Path, run_id: str, max_songs: int = 300,
             max_audit: int = MAX_AUDIT, progress: Callable[[str], None] = lambda step: None) -> RunSummary:
    runs_dir = Path(runs_dir)
    auto_dir = runs_dir / "auto"
    state_path = auto_dir / "state.json"
    fails_path = auto_dir / "failures.json"
    s = RunSummary(run_id=run_id, status="running", started_at=deps.now().isoformat(timespec="seconds"))

    def step(name: str) -> None:
        s.step = name
        progress(name)

    targets_path: Path | None = None
    try:
        step("targets")
        targets_path = deps.export_targets()
        targets = load_targets(targets_path)
        state = load_state(state_path) if state_path.exists() else seed_from_runs(_applied_run_dirs(runs_dir))
        fails = load_fails(fails_path)
        todo = select_new(targets, state, max_songs, fails)
        if not todo:
            save_state(state_path, state)
            s.status = "succeeded"
        else:
            out_dir = runs_dir / run_id
            s.out_dir = str(out_dir)
            step("enrich")
            summary = deps.enrich(todo, out_dir)
            s.errors = int(summary.get("errors") or 0)
            s.latency_mean_s, s.latency_p95_s = summary.get("latency_mean_s"), summary.get("latency_p95_s")
            if summary.get("aborted"):
                raise StepFailed("enrich", str(summary["aborted"]))
            results = [r for r in read_results(out_dir / "results.jsonl") if r.song.key in {t.key for t in todo}]
            s.songs = len(results)
            highs = [r for r in results if _has_high(r)]
            s.high_songs = len(highs)
            s.high_list = [f"{r.song.artist} - {r.song.title} → {', '.join(a.text for a in r.aliases if a.grade == 'HIGH')}"
                           for r in highs[:HIGH_LIST_MAX]]

            guard = high_guard_tripped(s.songs, s.high_songs)
            if highs and not guard:
                step("apply")
                items = deps.apply(out_dir, apply=True, approve=None).get("items", [])
                s.applied = sum(1 for i in items if i.get("status") == "applied")
                s.unchanged = sum(1 for i in items if i.get("status") == "unchanged")
                s.rejected = sum(1 for i in items if i.get("status") == "rejected")
                step("rollback")
                sql_path = out_dir / "rollback.sql"
                sql_path.write_text(deps.rollback_sql(run_id), encoding="utf-8")
                s.rollback_sql_path = str(sql_path)
                step("verify")
                v = deps.verify(run_id)
                if v.get("failed"):
                    raise StepFailed("verify", f"{len(v['failed'])}문제 검증 실패: " + json.dumps(v["failed"][:3], ensure_ascii=False))

            step("review")
            rows = low_candidates(results, other_titles_from(results + _past_results(runs_dir, run_id), targets))
            added: set[tuple[str, str]] = set()
            if rows:
                approve = out_dir / "approve.dryrun.json"
                approve.write_text(json.dumps([{"song_key": r.key, "alias": r.text, "approve": True} for r in rows],
                                              ensure_ascii=False), encoding="utf-8")
                added = dryrun_added(deps.apply(out_dir, apply=False, approve=approve), results)
            s.low_review = write_review(rows, added, out_dir)

            # 검토 필요여도 '처리함'으로 기록한다: HIGH 는 이 폴더에서 사람이 검토·반영하고(README), 다음 실행은 뒤의 곡으로 넘어간다.
            step("state")
            save_state(state_path, mark_done(state, results))
            new_fails = bump_fails(fails, results)
            s.gave_up = sum(1 for k, n in new_fails.items() if n >= MAX_FAILS and fails.get(k, 0) < MAX_FAILS)
            save_fails(fails_path, new_fails)
            s.status = "needs_review" if guard else "succeeded"
    except StepFailed as e:
        s.status, s.step, s.error = "failed", e.step, e.detail[:500]
    except Exception as e:  # noqa: BLE001 — 어떤 오류든 실행 기록과 알림으로 남긴다
        s.status, s.error = "failed", f"{type(e).__name__}: {e}"[:500]

    if s.status != "failed":
        try:
            progress("audit")
            videos = load_videos(targets_path)
            audit_state_path = auto_dir / "audit_state.json"
            audit_state = load_audit_state(audit_state_path)
            chosen = select_audit(videos, audit_state, deps.now(), max_audit)
            if chosen:
                audit_out = runs_dir / run_id
                mech = deps.audit_videos(chosen, audit_out)
                audit_state, outcome = apply_audit(chosen, mech, audit_state, deps.audit_llm(), deps.now())
                save_audit_state(audit_state_path, audit_state)
                write_audit_files(audit_out, auto_dir, audit_state, outcome, videos)
                s.audited, s.audit_llm_cleared, s.audit_held = outcome.audited, outcome.llm_cleared, outcome.held
                s.audit_new_suspects = len(outcome.new_suspects)
                s.audit_dead = sum(1 for r in outcome.new_suspects if r["verdict"] == "dead")
                s.audit_suspect_list = [f"{r['quiz_title']} · {r['answer']} ↔ {r['video_title'] or '-'} ({_KIND[r['verdict']]})"
                                        for r in outcome.new_suspects[:5]]
        except Exception as e:  # noqa: BLE001 — 점검 실패는 별칭 실행 결과를 바꾸지 않는다
            s.audit_error = f"{type(e).__name__}: {e}"[:500]

    s.finished_at = deps.now().isoformat(timespec="seconds")
    auto_dir.mkdir(parents=True, exist_ok=True)
    with (auto_dir / "runs.jsonl").open("a", encoding="utf-8") as f:
        f.write(s.model_dump_json() + "\n")
    try:
        write_report(runs_dir, targets_path)
    except Exception:  # noqa: BLE001 — 리포트 실패는 실행 결과를 바꾸지 않는다
        pass
    return s
