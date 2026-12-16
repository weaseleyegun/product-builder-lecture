import time

import httpx

from ..models import CallMetrics
from .base import LLMFormatError, LLMUnavailable, parse_json_object

# 비교 기준선 전용(키가 있을 때만 쓴다). 기본 모델은 저장소가 이미 쓰는 것이며, 폐기됐으면 모델 목록을 확인해 바꾼다.
BASE_URL = "https://generativelanguage.googleapis.com"
# 요즘 flash 모델은 답하기 전에 생각(thinking)하고, 그 토큰도 maxOutputTokens 에 들어간다(측정: 15곡 요청에 생각 555 토큰).
# 호출 쪽 max_tokens 는 "답" 예산이라 생각 몫을 더해 보낸다. 안 그러면 답이 잘려 JSON 이 깨진다.
THINKING_HEADROOM = 4096


class GeminiClient:
    """Gemini REST `generateContent`. 키는 URL 이 아니라 헤더(`x-goog-api-key`)로 보낸다(로그·히스토리에 남지 않게)."""

    def __init__(self, model: str, api_key: str, timeout: float = 120.0,
                 transport: httpx.BaseTransport | None = None):
        self.model = model
        self.name = model
        self._key = api_key
        self._http = httpx.Client(base_url=BASE_URL, timeout=timeout, transport=transport)

    def chat_json(self, system: str, user: str, schema: dict | None = None,
                  max_tokens: int | None = None) -> tuple[dict, CallMetrics]:
        # Gemini 의 responseSchema 는 OpenAPI 부분집합이라 pydantic 스키마($defs 등)를 그대로 못 쓴다 → JSON MIME 만 요구하고 호출 쪽이 검증한다.
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
        if max_tokens:
            body["generationConfig"]["maxOutputTokens"] = max_tokens + THINKING_HEADROOM
        latency = 0.0
        prompt_tokens = completion_tokens = 0
        for attempt in range(2):
            t0 = time.perf_counter()
            try:
                r = self._http.post(f"/v1beta/models/{self.model}:generateContent", json=body,
                                    headers={"x-goog-api-key": self._key})
            except httpx.TransportError as e:
                raise LLMUnavailable(f"gemini unreachable: {type(e).__name__}") from e
            latency += time.perf_counter() - t0
            if r.status_code >= 400:
                raise LLMUnavailable(f"gemini HTTP {r.status_code}")
            payload = r.json()
            usage = payload.get("usageMetadata") or {}
            prompt_tokens += usage.get("promptTokenCount") or 0
            completion_tokens += usage.get("candidatesTokenCount") or 0
            try:
                parts = payload["candidates"][0]["content"]["parts"]
                data = parse_json_object("".join(p.get("text", "") for p in parts))
            except (KeyError, IndexError, TypeError, LLMFormatError):
                if attempt == 1:
                    raise LLMFormatError("gemini response was not a JSON object")
                continue
            return data, CallMetrics(model=self.model, latency_s=latency, prompt_tokens=prompt_tokens,
                                     completion_tokens=completion_tokens, retries=attempt)
        raise LLMFormatError("unreachable")  # pragma: no cover
