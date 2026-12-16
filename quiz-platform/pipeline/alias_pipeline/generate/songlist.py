"""주제에 맞는 후보 곡 목록을 LLM 으로 제안받는다. 영상·링크는 요청하지 않는다(영상은 뒤 단계에서 따로 찾는다)."""
from pydantic import BaseModel

from ..llm.base import LLMClient
from ..text import norm
from .templates import Topic


class Candidate(BaseModel):
    artist: str
    title: str
    key: str
    claim: dict


_SYSTEM = (
    "너는 음악 퀴즈용 곡 목록을 만든다. 주어진 주제에 맞는 실제로 발매된 곡만 고른다. 모르거나 불확실한 곡, 지어낸 곡은 넣지 마라. "
    "영상, 링크, URL 은 요청하지도 쓰지도 말고 금지한다. 한 가수의 곡이 목록의 3분의 1을 넘지 않게 다양하게 고른다. "
    "영어 제목은 영어 그대로, 영어가 아닌 외국어 제목은 한국어 표기로 쓴다. "
    'JSON 으로만 답한다: {"songs": [{"artist": "가수", "title": "곡명", "claim": {...}}]}. '
    "claim 은 주제가 요구하는 사실(예: 발매 연도, 소속사, 세대)을 담는 객체이고, 요구가 없으면 {} 로 둔다."
)
_SCHEMA = {
    "type": "object",
    "properties": {"songs": {"type": "array", "items": {
        "type": "object",
        "properties": {"artist": {"type": "string"}, "title": {"type": "string"}, "claim": {"type": "object"}},
        "required": ["artist", "title", "claim"],
    }}},
    "required": ["songs"],
}


def _claim(topic: Topic) -> dict:
    if not topic.fact:
        return {}
    if topic.fact == "release_year":
        try:
            return {"release_year": int(topic.value)}
        except ValueError:
            pass
    return {topic.fact: topic.value}


def propose_songs(llm: LLMClient, topic: Topic, avoid: set[str], n: int = 45) -> list[Candidate]:
    claim = _claim(topic)
    want = f" 각 곡의 claim 은 {claim} 이어야 한다." if claim else ""
    user = f"주제: {topic.title}\n설명: {topic.blurb}\n곡 {n}개를 제안하라.{want}"
    data, _ = llm.chat_json(_SYSTEM, user, _SCHEMA)  # LLMFormatError·LLMUnavailable 은 그대로 올린다
    raw = data.get("songs") if isinstance(data, dict) else None
    seen: set[str] = set()
    kept: list[Candidate] = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            continue
        artist, title = str(s.get("artist") or "").strip(), str(s.get("title") or "").strip()
        if not norm(artist) or not norm(title):
            continue
        key = norm(artist) + "|" + norm(title)
        if key in seen or key in avoid:
            continue
        seen.add(key)
        c = s.get("claim")
        kept.append(Candidate(artist=artist, title=title, key=key, claim=dict(c) if isinstance(c, dict) and c else dict(claim)))
    out = kept[:n]
    while True:  # 가수 1명이 결과의 1/3 을 넘지 않을 때까지, 가장 넘친 가수의 마지막 곡부터 뺀다
        limit = max(1, len(out) // 3)
        counts: dict[str, int] = {}
        for c in out:
            counts[norm(c.artist)] = counts.get(norm(c.artist), 0) + 1
        worst = max(counts, key=lambda a: counts[a], default=None)
        if worst is None or counts[worst] <= limit:
            return out
        idx = max(i for i, c in enumerate(out) if norm(c.artist) == worst)
        del out[idx]
