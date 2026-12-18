"""python -m alias_pipeline.generate enable <kind> | status | run [--force] | measure
                                    | celeb [--force] | celeb --dry --topic <male_idol|female_idol|football> --out <폴더> [--targets <json>]
                                    | unpublish <quiz_id>

자동 공개 스위치를 켜는 유일한 경로(사람이 직접 실행). 서비스·n8n 에는 켜는 경로가 없다."""
import sys
from datetime import datetime, timezone
from pathlib import Path

from .state import STREAK_NEEDED, _write_atomic, load_config, load_state, pending_count, streak

KIND_DEFAULT = "song_quiz"


def _runs_dir() -> Path:
    from ..config import RUNS_DIR
    return RUNS_DIR


def _paths() -> tuple[Path, Path]:
    auto = _runs_dir() / "auto"
    return auto / "generate_state.json", auto / "generate_config.json"


def enable(kind: str, state_path: Path, config_path: Path, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    n = streak(load_state(state_path), kind, now)
    if n < STREAK_NEEDED:
        print(f"거부: 연속 통과 {n} < {STREAK_NEEDED}. 자동 공개를 켤 수 없습니다.")
        return 1
    cfg = load_config(config_path)
    cfg.setdefault("auto_publish", {})[kind] = True
    _write_atomic(config_path, cfg)
    print(f"{kind} 자동 공개를 켰습니다 (연속 통과 {n}).")
    return 0


def status(state_path: Path, config_path: Path, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    state, cfg = load_state(state_path), load_config(config_path)
    for kind, on in sorted(cfg.setdefault("auto_publish", {}).items()):
        print(f"{kind}: 연속 통과 {streak(state, kind, now)}/{STREAK_NEEDED}, 대기 {pending_count(state, kind)}, 자동 공개 {'ON' if on else 'OFF'}")
    return 0


def run_cmd(force: bool) -> int:
    """생성 한 번(오늘 이미 성공했으면 건너뜀, --force 면 다시). 결과 요약을 출력한다."""
    from . import deps as gen_deps
    from . import run as gen_run
    run_id = f"gen-{datetime.now():%Y%m%d-%H%M%S}"
    s = gen_run.run_generate(gen_deps.LocalGenDeps(), runs_dir=_runs_dir(), run_id=run_id, force=force,
                             progress=lambda step: print(f"[{step}]", flush=True))
    print(s.model_dump_json(indent=1))
    return 1 if s.status == "failed" else 0


def measure_cmd() -> int:
    """측정: 기본 8주제로 resolve 까지만 돌려 표를 쓴다(초안 등록 없음). 모든 주제가 LLMUnavailable 이면 1."""
    from . import deps as gen_deps
    from . import measure as gen_measure
    now = datetime.now()
    out = _runs_dir() / f"gen-measure-{now:%Y%m%d}.md"
    rows = gen_measure.measure(gen_deps.LocalGenDeps(), gen_measure.default_topics(now.date()), out,
                               run_dir=_runs_dir() / f"gen-measure-{now:%Y%m%d-%H%M%S}")
    print(out)
    return 1 if rows and all(r.get("llm_unavailable") for r in rows) else 0


def celeb_cmd(force: bool) -> int:
    """연예인 사진 퀴즈 한 번(48시간 안에 성공했으면 건너뜀, --force 면 다시). 통과하면 바로 공개한다(스위치 ON 일 때)."""
    from . import celeb
    from . import deps as gen_deps
    run_id = f"gen-{datetime.now():%Y%m%d-%H%M%S}-celeb"
    s = celeb.run_celeb(gen_deps.LocalGenDeps(), runs_dir=_runs_dir(), run_id=run_id, force=force,
                        progress=lambda step: print(f"[{step}]", flush=True))
    print(s.model_dump_json(indent=1))
    return 1 if s.status == "failed" else 0


def celeb_dry_cmd(topic: str, out: Path, targets: Path | None) -> int:
    """시험 실행: 실제 위키데이터·커먼즈·누끼 모델로 초안까지만. 올리기·제출·기록 쓰기 없음."""
    from . import celeb
    from . import deps as gen_deps

    class DryDeps(gen_deps.LocalGenDeps):
        def targets_file(self) -> Path:
            return targets if targets else super().targets_file()

        def node(self, cmd, payload, out_dir, **kw):
            if cmd != "validate":
                raise RuntimeError(f"시험 실행에서 {cmd} 금지")
            return super().node(cmd, payload, out_dir, **kw)

    rep = celeb.dry_run(DryDeps(), topic, out, runs_dir=_runs_dir())
    a = rep["attempt"]
    print(f"{topic}: 후보 {a.get('candidates', 0)}명, 검사 {a.get('checked', 0)}명, 통과 {a.get('chosen', 0)}명, 건너뜀 {a.get('skipped', {})}")
    print(f"ok={rep['ok']} {a.get('stage_failed') or ''} {a.get('why') or ''} {rep.get('reason') or ''}".strip())
    return 0 if rep["ok"] else 1


def unpublish_cmd(quiz_id: str) -> int:
    """생성 퀴즈 하나를 비공개로 내린다(관리자 API, 사유 manual)."""
    from . import deps as gen_deps
    out = gen_deps.LocalGenDeps().node("unpublish", {"id": quiz_id, "reason": "manual"}, _runs_dir() / f"unpublish-{datetime.now():%Y%m%d-%H%M%S}")
    print(f"{quiz_id}: {'내렸습니다' if out.get('ok') else '실패 HTTP ' + str(out.get('http'))}")
    return 0 if out.get("ok") else 1


def _opt(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


def main(argv: list[str]) -> int:
    if argv[:1] == ["celeb"]:
        if "--dry" in argv:
            topic, out = _opt(argv, "--topic"), _opt(argv, "--out")
            from .celeb import BY_KEY
            if topic in BY_KEY and out:
                t = _opt(argv, "--targets")
                return celeb_dry_cmd(topic, Path(out), Path(t) if t else None)
        elif argv[1:] in ([], ["--force"]):
            return celeb_cmd(force=argv[1:] == ["--force"])
    if argv[:1] == ["unpublish"] and len(argv) == 2:
        return unpublish_cmd(argv[1])
    if argv[:1] == ["run"] and argv[1:] in ([], ["--force"]):
        return run_cmd(force=argv[1:] == ["--force"])
    if argv == ["measure"]:
        return measure_cmd()
    state_path, config_path = _paths()
    if argv[:1] == ["enable"] and len(argv) == 2:
        return enable(argv[1], state_path, config_path)
    if argv[:1] == ["status"]:
        return status(state_path, config_path)
    print("usage: python -m alias_pipeline.generate enable <kind> | status | run [--force] | measure | celeb [--force]"
          " | celeb --dry --topic <male_idol|female_idol|football> --out <폴더> [--targets <json>] | unpublish <quiz_id>")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
