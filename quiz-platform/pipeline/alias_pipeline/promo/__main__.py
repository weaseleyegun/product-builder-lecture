"""python -m alias_pipeline.promo run [--force]

사람이 직접 홍보 묶음을 만들 때(오늘 이미 성공했으면 건너뜀, --force 면 다시). 결과 요약을 출력한다."""
import sys
from datetime import datetime
from pathlib import Path


def _runs_dir() -> Path:
    from ..config import RUNS_DIR
    return RUNS_DIR


def _deps():
    from .deps import LocalPromoDeps
    return LocalPromoDeps()


def run_cmd(force: bool) -> int:
    from . import run as promo_run
    run_id = f"promo-{datetime.now():%Y%m%d-%H%M%S}"
    s = promo_run.run_promo(_deps(), runs_dir=_runs_dir(), run_id=run_id, force=force,
                            progress=lambda step: print(f"[{step}]", flush=True))
    print(s.model_dump_json(indent=1))
    return 1 if s.status == "failed" else 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["run"] and argv[1:] in ([], ["--force"]):
        return run_cmd(force=argv[1:] == ["--force"])
    print("usage: python -m alias_pipeline.promo run [--force]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
