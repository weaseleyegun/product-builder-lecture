"""명령줄 진입점: `python -m alias_pipeline.cli <ping|enrich|golden-draft> ...`"""
import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from .config import CACHE_DIR, DEFAULT_MODEL, OLLAMA_URL, REPO, RUNS_DIR
from .llm.base import LLMClient, LLMFormatError, LLMUnavailable

_PING_SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
_BATCH_ID = re.compile(r"[A-Za-z0-9_-]{6,64}")   # Worker 의 batch_id 규칙과 같다(Task 12)


def ping_command(client: LLMClient) -> dict:
    """모델이 응답하고 JSON 을 내는지, 속도는 어떤지 한 번 재 본다."""
    data, m = client.chat_json("Reply with JSON only.", 'Return {"ok": true}.', _PING_SCHEMA)
    tps = round(m.completion_tokens / m.latency_s, 2) if m.latency_s > 0 else 0.0
    return {"ok": data.get("ok") is True, "model": m.model, "latency_s": m.latency_s,
            "completion_tokens": m.completion_tokens, "tokens_per_s": tps, "retries": m.retries}


def ensure_utf8_output() -> None:
    """출력이 파이프·파일로 리다이렉트되면 Windows 파이썬은 cp949 로 쓰다가 일본어·한자 곡명에서 UnicodeEncodeError 로 죽는다."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def batch_id_ok(name: str) -> bool:
    return bool(_BATCH_ID.fullmatch(name))


def default_out_dir(model: str, runs_dir: Path, now: datetime | None = None) -> Path:
    """RUNS_DIR/<YYYYMMDD-HHMMSS>-<모델>. 폴더 이름이 batch_id 라서 모델 이름의 `:`·`.` 등은 `-` 로 바꾼다."""
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", model).strip("-")[:40]
    return Path(runs_dir) / f"{stamp}-{slug}"


def _make_llm(model: str, gemini: bool) -> LLMClient:
    if gemini:
        from .llm.gemini import GeminiClient
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise SystemExit("--gemini 는 환경변수 GEMINI_API_KEY 가 필요합니다.")
        return GeminiClient(model, api_key=key)
    from .llm.ollama import OllamaClient
    return OllamaClient(model, base_url=OLLAMA_URL)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="alias_pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ping = sub.add_parser("ping", help="Ollama 모델 연결·속도 확인")
    p_ping.add_argument("--model", default=DEFAULT_MODEL)
    p_ping.add_argument("--url", default=OLLAMA_URL)

    p_enr = sub.add_parser("enrich", help="대상 곡의 별칭 후보를 만들고 검증한다(DB 는 건드리지 않음)")
    p_enr.add_argument("--targets", default=str(REPO / "docs" / "private" / "alias_targets.json"))
    p_enr.add_argument("--model", default=DEFAULT_MODEL)
    p_enr.add_argument("--gemini", action="store_true", help="Ollama 대신 Gemini(환경변수 GEMINI_API_KEY) — 비교 기준선용")
    p_enr.add_argument("--limit", type=int, default=None, help="이 출력 폴더의 총 곡 수(이미 끝낸 곡 포함)")
    p_enr.add_argument("--priority-max", type=int, default=2, choices=[0, 1, 2])
    p_enr.add_argument("--out", default=None, help="출력 폴더(이름은 [A-Za-z0-9_-] 6~64자)")
    p_enr.add_argument("--no-resume", action="store_true")
    p_enr.add_argument("--retry-errors", action="store_true", help="이어하기에서 오류가 났거나 근거 소스를 못 쓴 곡도 다시 처리")

    p_gd = sub.add_parser("golden-draft", help="골든셋 초안(라벨 없음)을 대상 곡에서 뽑는다 — 라벨은 사람이 채운다")
    p_gd.add_argument("--targets", default=str(REPO / "docs" / "private" / "alias_targets.json"))
    p_gd.add_argument("--n", type=int, default=50)
    p_gd.add_argument("--seed", type=int, default=7)
    p_gd.add_argument("--out", default=str(REPO / "pipeline" / "golden" / "golden_draft.json"))
    args = parser.parse_args(argv)
    ensure_utf8_output()

    if args.cmd == "golden-draft":
        import json
        from .eval.golden import sample_golden_candidates
        from .pipeline import load_targets
        draft = sample_golden_candidates(load_targets(Path(args.targets)), args.n, args.seed)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(draft, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"골든셋 초안 {len(draft)}곡 → {out} (accept·reject 를 채워 golden_set.json 으로 옮기세요)")
        return 0

    if args.cmd == "ping":
        from .llm.ollama import OllamaClient
        try:
            r = ping_command(OllamaClient(args.model, base_url=args.url))
        except (LLMUnavailable, LLMFormatError) as e:
            print(f"FAIL {args.model}: {e}", file=sys.stderr)
            return 1
        print(f"{'ok' if r['ok'] else 'NOT-OK'} model={r['model']} latency={r['latency_s']:.2f}s "
              f"tokens/s={r['tokens_per_s']} retries={r['retries']}")
        return 0 if r["ok"] else 1

    if args.cmd == "enrich":
        from .evidence.http import Http
        from .pipeline import load_known_titles, load_targets, run_enrich
        out = Path(args.out) if args.out else default_out_dir(args.model, RUNS_DIR)
        if not batch_id_ok(out.name):
            print(f"출력 폴더 이름 '{out.name}' 은 batch_id 규칙([A-Za-z0-9_-] 6~64자)에 맞지 않습니다.", file=sys.stderr)
            return 2
        targets = load_targets(Path(args.targets))
        summary = run_enrich(targets, _make_llm(args.model, args.gemini), Http(cache_dir=CACHE_DIR), out,
                             limit=args.limit, priority_max=args.priority_max, resume=not args.no_resume, retry_errors=args.retry_errors,
                             known_titles=load_known_titles(Path(args.targets)), log=print)
        print(f"처리 {summary['processed']}곡(이미 완료 {summary['skipped_done']}) · HIGH {summary['high']} · LOW {summary['low']} · "
              f"오류 {summary['errors']} · 지연 평균 {summary['latency_mean_s']}s / p95 {summary['latency_p95_s']}s")
        print(f"저장: {out}")
        if summary["aborted"]:
            print(summary["aborted"], file=sys.stderr)
            return 1
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
