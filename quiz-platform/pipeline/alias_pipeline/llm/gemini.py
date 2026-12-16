import time

import httpx

from ..models import CallMetrics
from .base import LLMFormatError, LLMUnavailable, parse_json_object

# 비교 기준선 전용(키가 있을 때만 쓴다). 기본 모델은 저장소가 이미 쓰는 것이며, 폐기됐으면 모델 목록을 확인해 바꾼다.
BASE_URL = "https://generativelanguage.googleapis.com"
# 요즘 flash 모델은 답하기 전에 생각(thinking)하고, 그 토큰도 maxOutputTokens 에 들어간다(측정: 15곡 요청에 생각 555 토큰).
# 호출 쪽 max_tokens 는 "답" 예산이라 생각 몫을 더해 보낸다. 안 그러면 답이 잘려 JSON 이 깨진다.
THINKING_HEADROOM = 4096
# 혼잡(503)·한도(429)·서버 오류(500)·시간 초과는 잠깐 뒤 다시 시도한다(2026-12-16 측정: flash 모델들이 번갈아 503·시간 초과).
# 하루 한 번 도는 작업이라 기다려도 된다. 400·401·403·404 는 다시 해도 같으니 바로 실패한다.
BUSY_WAITS = (10.0, 30.0, 60.0, 120.0)
_BUSY = {429, 500, 503}
# 무료 등급은 모델마다 하루 요청 수가 정해져 있다(2026-12-16: 20회). 하루 한도 429 는 기다려도 안 풀리므로
# 쉬지 않고 다음 모델로 넘어가고, 마지막 모델이면 바로 실패한다. 분당 한도 429 는 위 BUSY_WAITS 로 기다린다.
_DAILY_QUOTA = "PerDay"


class _DailyQuota(Exception):
    """이 모델의 오늘 무료 한도가 찼다."""


class _StillBusy(Exception):
    """BUSY_WAITS 를 다 기다려도 이 모델이 계속 혼잡하다."""


class GeminiClient:
    """Gemini REST `generateContent`. 키는 URL 이 아니라 헤더(`x-goog-api-key`)로 보낸다(로그·히스토리에 남지 않게)."""

    def __init__(self, model: str, api_key: str, timeout: float = 180.0,
                 transport: httpx.BaseTransport | None = None, sleep=time.sleep,
                 fallback_models: tuple[str, ...] = ()):
        self._sleep = sleep
        self.fallback_models = list(fallback_models)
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
            r = self._post(body)
            latency += time.perf_counter() - t0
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

    def _post(self, body: dict) -> httpx.Response:
        """하루 한도가 찬 모델은 다음 모델로 바꿔 가며 보낸다. 남은 모델이 없으면 LLMUnavailable."""
        while True:
            try:
                return self._post_one(body)
            except _DailyQuota:
                if not self.fallback_models:
                    raise LLMUnavailable(f"gemini daily quota exhausted ({self.model})") from None
            except _StillBusy as e:  # 한 모델만 붐비는 경우가 많다(측정 2026-12-16) → 다른 모델로
                if not self.fallback_models:
                    raise LLMUnavailable(str(e)) from None
            self.model = self.name = self.fallback_models.pop(0)

    def _post_one(self, body: dict) -> httpx.Response:
        """한 번 보내고, 일시적 오류면 BUSY_WAITS 만큼 쉬며 다시 보낸다. 끝내 안 되면 LLMUnavailable."""
        for wait in (*BUSY_WAITS, None):
            try:
                r = self._http.post(f"/v1beta/models/{self.model}:generateContent", json=body,
                                    headers={"x-goog-api-key": self._key})
            except httpx.TransportError as e:
                problem = f"gemini unreachable: {type(e).__name__}"
            else:
                if r.status_code < 400:
                    return r
                problem = f"gemini HTTP {r.status_code}"
                if r.status_code == 429 and _DAILY_QUOTA in r.text:
                    raise _DailyQuota()
                if r.status_code not in _BUSY:
                    raise LLMUnavailable(problem)
            if wait is None:
                raise _StillBusy(problem)
            self._sleep(wait)
        raise LLMUnavailable("unreachable")  # pragma: no cover
