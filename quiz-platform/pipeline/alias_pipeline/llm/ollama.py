import httpx

from ..config import OLLAMA_URL
from ..models import CallMetrics
from .base import LLMFormatError, LLMUnavailable, parse_json_object


DEFAULT_NUM_PREDICT = 2048   # 같은 말을 끝없이 반복하는 답을 끊는다


class OllamaClient:
    """로컬 Ollama(`/api/chat`). temperature 0, 구조화 출력(`format`), 비스트리밍."""

    def __init__(self, model: str, base_url: str = OLLAMA_URL, timeout: float = 180.0,
                 transport: httpx.BaseTransport | None = None):
        self.model = model
        self.name = model
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def _post(self, body: dict) -> dict:
        try:
            r = self._http.post("/api/chat", json=body)
            # 옛 Ollama 는 `think` 필드를 400으로 거절한다 → 필드 없이 한 번 더
            if r.status_code == 400 and "think" in body:
                body.pop("think")
                r = self._http.post("/api/chat", json=body)
        except httpx.TransportError as e:  # 연결 거부·타임아웃 등
            raise LLMUnavailable(f"ollama unreachable: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise LLMUnavailable(f"ollama HTTP {r.status_code}: {r.text[:200]}")
        try:
            return r.json()
        except ValueError as e:
            raise LLMUnavailable("ollama returned a non-JSON HTTP body") from e

    def chat_json(self, system: str, user: str, schema: dict | None = None,
                  max_tokens: int | None = None) -> tuple[dict, CallMetrics]:
        body: dict = {
            "model": self.model,
            "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": 0, "num_predict": max_tokens or DEFAULT_NUM_PREDICT},
            "format": schema if schema is not None else "json",
        }
        if self.model.startswith("qwen3"):
            body["think"] = False  # 사고(thinking) 출력이 JSON 을 깨뜨리지 않게

        latency = 0.0
        prompt_tokens = completion_tokens = 0
        for attempt in range(2):
            resp = self._post(body)
            latency += (resp.get("total_duration") or 0) / 1e9
            prompt_tokens += resp.get("prompt_eval_count") or 0
            completion_tokens += resp.get("eval_count") or 0
            try:
                data = parse_json_object((resp.get("message") or {}).get("content", ""))
            except LLMFormatError:
                if attempt == 1:
                    raise
                continue
            return data, CallMetrics(model=self.model, latency_s=latency, prompt_tokens=prompt_tokens,
                                     completion_tokens=completion_tokens, retries=attempt)
        raise LLMFormatError("unreachable")  # pragma: no cover
