import json

import httpx
import pytest

from alias_pipeline.cli import ping_command
from alias_pipeline.llm.base import LLMFormatError, LLMUnavailable
from alias_pipeline.llm.gemini import BUSY_WAITS, THINKING_HEADROOM, GeminiClient
from alias_pipeline.llm.ollama import OllamaClient
from alias_pipeline.models import CallMetrics

SCHEMA = {"type": "object", "properties": {"aliases": {"type": "array"}}}


def ollama_reply(content, total_duration=2_000_000_000, prompt=50, completion=20):
    return {"message": {"role": "assistant", "content": content}, "total_duration": total_duration,
            "prompt_eval_count": prompt, "eval_count": completion}


def make(handler, model="gemma3:4b"):
    return OllamaClient(model, base_url="http://ollama.test", transport=httpx.MockTransport(handler))


def test_ollama_parses_json_and_metrics():
    client = make(lambda req: httpx.Response(200, json=ollama_reply('{"aliases": []}')))
    data, m = client.chat_json("sys", "user", SCHEMA)
    assert data == {"aliases": []}
    assert (m.prompt_tokens, m.completion_tokens, m.retries, m.model) == (50, 20, 0, "gemma3:4b")
    assert abs(m.latency_s - 2.0) < 0.01


def test_ollama_request_body():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=ollama_reply("{}"))

    make(handler).chat_json("SYS", "USER", SCHEMA)
    body = seen[0]
    assert body["stream"] is False and body["options"]["temperature"] == 0
    assert body["format"] == SCHEMA
    assert [(m["role"], m["content"]) for m in body["messages"]] == [("system", "SYS"), ("user", "USER")]
    assert "think" not in body
    make(handler, model="qwen3:8b").chat_json("SYS", "USER", SCHEMA)
    assert seen[1]["think"] is False


def test_ollama_think_rejected_by_old_server_is_retried_without_it():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        if "think" in body:
            return httpx.Response(400, json={"error": "think not supported"})
        return httpx.Response(200, json=ollama_reply("{}"))

    data, m = make(handler, model="qwen3:8b").chat_json("s", "u")
    assert data == {} and "think" not in seen[-1] and len(seen) == 2


def test_ollama_retries_once_on_invalid_json():
    replies = iter([ollama_reply("not json"), ollama_reply('{"aliases": []}')])
    data, m = make(lambda req: httpx.Response(200, json=next(replies))).chat_json("s", "u")
    assert data == {"aliases": []} and m.retries == 1
    assert m.prompt_tokens == 100 and m.completion_tokens == 40  # 재시도 비용까지 합산


def test_ollama_raises_format_error_after_retry():
    client = make(lambda req: httpx.Response(200, json=ollama_reply("still not json")))
    with pytest.raises(LLMFormatError):
        client.chat_json("s", "u")


def test_ollama_accepts_fenced_json():
    client = make(lambda req: httpx.Response(200, json=ollama_reply('```json\n{"aliases": []}\n```')))
    assert client.chat_json("s", "u")[0] == {"aliases": []}


def test_ollama_connect_error_is_unavailable():
    def handler(req):
        raise httpx.ConnectError("refused", request=req)

    with pytest.raises(LLMUnavailable):
        make(handler).chat_json("s", "u")


def test_ollama_server_error_is_unavailable():
    with pytest.raises(LLMUnavailable):
        make(lambda req: httpx.Response(500, text="boom")).chat_json("s", "u")


def test_gemini_parses_and_sends_key_in_header():
    seen = {}

    def handler(req):
        seen["req"] = req
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": '{"aliases": []}'}]}}],
            "usageMetadata": {"promptTokenCount": 30, "candidatesTokenCount": 7},
        })

    client = GeminiClient("gemini-2.0-flash", api_key="SECRET-KEY", transport=httpx.MockTransport(handler))
    data, m = client.chat_json("sys", "user", SCHEMA)
    assert data == {"aliases": []}
    assert (m.prompt_tokens, m.completion_tokens, m.retries) == (30, 7, 0)
    assert seen["req"].headers["x-goog-api-key"] == "SECRET-KEY"
    assert "SECRET-KEY" not in str(seen["req"].url)


class FakeClient:
    name = "fake-model"

    def chat_json(self, system, user, schema=None):
        return {"ok": True}, CallMetrics(model="fake-model", latency_s=2.0, prompt_tokens=10, completion_tokens=40)


def test_ping_command_reports_latency_and_throughput():
    r = ping_command(FakeClient())
    assert r["ok"] is True and r["latency_s"] == 2.0 and r["tokens_per_s"] == 20.0


def test_ollama_caps_the_answer_length():
    import json, httpx
    from alias_pipeline.llm.ollama import OllamaClient
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    OllamaClient("m", transport=httpx.MockTransport(handler)).chat_json("s", "u")
    assert seen[0]["options"]["num_predict"] == 2048


def test_ollama_answer_budget_can_be_set_per_call():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "{}"}})

    c = OllamaClient("m", transport=httpx.MockTransport(handler))
    c.chat_json("s", "u", None, max_tokens=1024)
    c.chat_json("s", "u")
    assert [b["options"]["num_predict"] for b in seen] == [1024, 2048]


def test_gemini_answer_budget_is_sent_only_when_given():
    # 생각(thinking) 토큰도 maxOutputTokens 에 들어가므로, 답 예산에 생각 몫(THINKING_HEADROOM)을 더해 보낸다.
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    c = GeminiClient("g", api_key="k", transport=httpx.MockTransport(handler))
    c.chat_json("s", "u", None, max_tokens=1024)
    c.chat_json("s", "u")
    assert seen[0]["generationConfig"]["maxOutputTokens"] == 1024 + THINKING_HEADROOM
    assert "maxOutputTokens" not in seen[1]["generationConfig"]


def test_gemini_retries_busy_and_timeouts_then_succeeds():
    calls, slept = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, json={"error": {"message": "high demand"}})
        if len(calls) == 2:
            raise httpx.ReadTimeout("slow", request=req)
        if len(calls) == 3:
            return httpx.Response(429, json={})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]})

    c = GeminiClient("g", api_key="k", transport=httpx.MockTransport(handler), sleep=slept.append)
    data, _ = c.chat_json("s", "u")
    assert data == {"ok": 1} and len(calls) == 4
    assert slept == list(BUSY_WAITS[:3])


def test_gemini_gives_up_after_busy_waits_and_never_retries_bad_request():
    slept = []
    c = GeminiClient("g", api_key="k", sleep=slept.append,
                     transport=httpx.MockTransport(lambda req: httpx.Response(503, json={})))
    with pytest.raises(LLMUnavailable):
        c.chat_json("s", "u")
    assert slept == list(BUSY_WAITS)

    calls = []
    c = GeminiClient("g", api_key="k", sleep=slept.append,
                     transport=httpx.MockTransport(lambda req: calls.append(1) or httpx.Response(400, json={})))
    with pytest.raises(LLMUnavailable):
        c.chat_json("s", "u")
    assert len(calls) == 1


_DAILY = {"error": {"code": 429, "details": [{"violations": [
    {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}
_OK = {"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]}


def test_gemini_daily_quota_moves_to_next_model_without_waiting():
    paths, slept = [], []

    def handler(req):
        paths.append(req.url.path)
        return httpx.Response(429, json=_DAILY) if "/models/A:" in req.url.path else httpx.Response(200, json=_OK)

    c = GeminiClient("A", api_key="k", fallback_models=("B",), transport=httpx.MockTransport(handler),
                     sleep=slept.append)
    assert c.chat_json("s", "u")[0] == {"ok": 1}
    assert c.chat_json("s", "u")[0] == {"ok": 1}
    assert slept == [] and c.model == "B"
    assert ["/models/A:" in p for p in paths] == [True, False, False]  # 한 번 넘어가면 그 뒤로는 B 만 부른다


def test_gemini_daily_quota_on_last_model_fails_at_once():
    calls, slept = [], []
    c = GeminiClient("A", api_key="k", sleep=slept.append,
                     transport=httpx.MockTransport(lambda req: calls.append(1) or httpx.Response(429, json=_DAILY)))
    with pytest.raises(LLMUnavailable, match="daily quota"):
        c.chat_json("s", "u")
    assert len(calls) == 1 and slept == []


def test_gemini_model_still_busy_after_waits_moves_to_next_model():
    slept = []

    def handler(req):
        return httpx.Response(503, json={}) if "/models/A:" in req.url.path else httpx.Response(200, json=_OK)

    c = GeminiClient("A", api_key="k", fallback_models=("B",), transport=httpx.MockTransport(handler),
                     sleep=slept.append)
    assert c.chat_json("s", "u")[0] == {"ok": 1}
    assert c.model == "B" and slept == list(BUSY_WAITS)
