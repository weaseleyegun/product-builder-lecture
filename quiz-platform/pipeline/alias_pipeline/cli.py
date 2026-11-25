"""명령줄 진입점: `python -m alias_pipeline.cli <ping|enrich|golden-draft> ...` (서브커맨드는 Task 별로 추가된다)."""
import argparse
import sys

from .config import DEFAULT_MODEL, OLLAMA_URL
from .llm.base import LLMClient, LLMFormatError, LLMUnavailable

_PING_SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def ping_command(client: LLMClient) -> dict:
    """모델이 응답하고 JSON 을 내는지, 속도는 어떤지 한 번 재 본다."""
    data, m = client.chat_json("Reply with JSON only.", 'Return {"ok": true}.', _PING_SCHEMA)
    tps = round(m.completion_tokens / m.latency_s, 2) if m.latency_s > 0 else 0.0
    return {"ok": data.get("ok") is True, "model": m.model, "latency_s": m.latency_s,
            "completion_tokens": m.completion_tokens, "tokens_per_s": tps, "retries": m.retries}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="alias_pipeline")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ping = sub.add_parser("ping", help="Ollama 모델 연결·속도 확인")
    p_ping.add_argument("--model", default=DEFAULT_MODEL)
    p_ping.add_argument("--url", default=OLLAMA_URL)
    args = parser.parse_args(argv)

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
    return 2


if __name__ == "__main__":
    sys.exit(main())
