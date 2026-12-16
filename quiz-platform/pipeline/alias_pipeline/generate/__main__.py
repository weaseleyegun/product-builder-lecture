"""python -m alias_pipeline.generate enable <kind> | status

자동 공개 스위치를 켜는 유일한 경로(사람이 직접 실행). 서비스·n8n 에는 켜는 경로가 없다."""
import sys
from datetime import datetime, timezone
from pathlib import Path

from .state import STREAK_NEEDED, _write_atomic, load_config, load_state, pending_count, streak

KIND_DEFAULT = "song_quiz"


def _paths() -> tuple[Path, Path]:
    from ..config import RUNS_DIR
    auto = RUNS_DIR / "auto"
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


def main(argv: list[str]) -> int:
    state_path, config_path = _paths()
    if argv[:1] == ["enable"] and len(argv) == 2:
        return enable(argv[1], state_path, config_path)
    if argv[:1] == ["status"]:
        return status(state_path, config_path)
    print("usage: python -m alias_pipeline.generate enable <kind> | status")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
