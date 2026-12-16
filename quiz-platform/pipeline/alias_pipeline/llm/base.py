import json
import re
from typing import Protocol

from ..models import CallMetrics


class LLMFormatError(Exception):
    """응답이 (재시도 후에도) 올바른 JSON 객체가 아니다."""


class LLMUnavailable(Exception):
    """연결 거부·타임아웃·HTTP 오류 등으로 모델을 쓸 수 없다."""


class LLMClient(Protocol):
    name: str

    def chat_json(self, system: str, user: str, schema: dict | None = None,
                  max_tokens: int | None = None) -> tuple[dict, CallMetrics]:
        """max_tokens: 답 길이 상한(토큰). None 이면 클라이언트 기본값."""
        ...


_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def parse_json_object(text: str) -> dict:
    """모델 응답에서 JSON 객체를 꺼낸다. 코드펜스(```json)는 벗겨 주고, 객체가 아니면 LLMFormatError."""
    s = (text or "").strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1)
    try:
        data = json.loads(s)
    except json.JSONDecodeError as e:
        raise LLMFormatError(f"invalid JSON: {e.msg}") from e
    if not isinstance(data, dict):
        raise LLMFormatError("JSON root must be an object")
    return data
