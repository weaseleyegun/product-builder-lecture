"""한 번만 돌리는 전체 정답-영상 점검: python -m alias_pipeline.auto.audit_cli [--all] [--max N]

매일 실행의 점검과 같은 부품(run_audit_pass)을 쓰되, 하루 상한 없이(--all) 또는 --max N 개까지 돈다.
서비스가 작업 중(auto/current.json)이면 거절한다. 디스코드·runs.jsonl 에는 기록하지 않는다(매일 실행이 아니다)."""
import argparse
import sys
from pathlib import Path

from .audit import MAX_AUDIT, AuditOutcome, load_videos, run_audit_pass


def sweep(deps, runs_dir: Path, run_id: str, *, max_audit: int | None) -> AuditOutcome:
    """max_audit=None 이면 상한 없이 전체."""
    runs_dir = Path(runs_dir)
    auto_dir = runs_dir / "auto"
    if (auto_dir / "current.json").exists():
        raise RuntimeError("서비스가 실행 중입니다(auto/current.json). 끝난 뒤에 다시 하세요.")
    videos = load_videos(deps.export_targets())
    cap = len(videos) if max_audit is None else max_audit
    return run_audit_pass(deps, videos, auto_dir, auto_dir / run_id, cap) or AuditOutcome()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="정답-영상 일치 점검(한 번)")
    ap.add_argument("--all", action="store_true", help="하루 상한 없이 전체")
    ap.add_argument("--max", type=int, default=None, help=f"최대 문제 수(기본 {MAX_AUDIT}, --all 이면 무제한)")
    args = ap.parse_args(argv)

    from ..config import REPO, RUNS_DIR
    from .deps import LocalDeps

    deps = LocalDeps(REPO, log=print)
    run_id = "audit-sweep-" + deps.now().strftime("%Y%m%d-%H%M%S")
    max_audit = None if args.all else (args.max if args.max is not None else MAX_AUDIT)
    try:
        o = sweep(deps, RUNS_DIR, run_id, max_audit=max_audit)
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 1
    avg = f"{o.llm_seconds / o.llm_calls:.1f}s" if o.llm_calls else "-"
    print(f"{run_id}: audited={o.audited} llm_calls={o.llm_calls} avg_llm={avg} "
          f"new_suspects={len(o.new_suspects)} dead={o.dead} held={o.held} → {RUNS_DIR / 'auto' / run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
