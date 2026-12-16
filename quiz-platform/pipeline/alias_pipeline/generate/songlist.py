"""주제에 맞는 후보 곡 목록을 LLM 으로 제안받는다. 영상·링크는 요청하지 않는다(영상은 뒤 단계에서 따로 찾는다).

한 번에 45곡을 받으면 답이 토큰 상한에서 잘리므로, 15곡씩 여러 번(BATCHES) 받는다. 두 번째 묶음부터는 이미 받은 곡을
프롬프트에 적어 다시 내지 않게 하고, 코드에서도 키로 거른다. 한 묶음이 형식 오류면 앞 묶음까지 받은 곡을 쓰고 멈춘다."""
from pydantic import BaseModel

from ..llm.base import LLMClient, LLMFormatError
from ..text import norm
from .templates import Topic

BATCHES = 3
MAX_TOKENS = 1024          # 15곡({artist,title})은 대략 400~600 토큰. 넉넉히 두 배
PROMPT_AVOID_MAX = 50      # 프롬프트에 적는 '이미 받은 곡' 수 상한(거르기는 코드에서 키로 전부 한다)


class Candidate(BaseModel):
    artist: str
    title: str
    key: str
    claim: dict


_SYSTEM = (
    "너는 노래 맞히기 퀴즈에 쓸 곡 목록을 만든다. 주제에 맞고 많은 사람이 아는 실제 발매곡을 고른다. "
    "확실하지 않은 곡은 빼고, 지어내지 마라. 영상, 링크, URL 은 쓰지 말 것(금지). "
    "한 가수의 곡이 3분의 1을 넘지 않게 여러 가수로 고른다. "
    "영어 제목은 영어 그대로, 영어가 아닌 외국어 제목은 한국어 표기로 쓴다. "
    'JSON 으로만 답한다. 예: {"songs": [{"artist": "아이유", "title": "좋은 날"}]}'
)
_SCHEMA = {
    "type": "object",
    "properties": {"songs": {"type": "array", "minItems": 1, "items": {
        "type": "object",
        "properties": {"artist": {"type": "string"}, "title": {"type": "string"}},
        "required": ["artist", "title"],
    }}},
    "required": ["songs"],
}
_FACT_RULE = {
    "release_year": "모든 곡은 {v}년에 발매된 곡이어야 한다.",
    "agency": "모든 곡은 {v} 소속 가수의 곡이어야 한다.",
    "generation": "모든 곡은 {v}세대 아이돌의 곡이어야 한다.",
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


def _prompt(topic: Topic, k: int, got: list[Candidate]) -> str:
    lines = [f"주제: {topic.title}", f"설명: {topic.blurb}", f"이 주제에 맞는 잘 알려진 곡 {k}개를 골라라."]
    if topic.fact in _FACT_RULE:
        lines.append(_FACT_RULE[topic.fact].format(v=topic.value))
    if got:
        lines.append("이미 받은 곡(다시 쓰지 마라):")
        lines += [f"- {c.artist} - {c.title}" for c in got[-PROMPT_AVOID_MAX:]]
    return "\n".join(lines)


def propose_songs(llm: LLMClient, topic: Topic, avoid: set[str], n: int = 45,
                  stats: dict | None = None) -> list[Candidate]:
    """n곡까지 제안받는다. 가수 한 명은 n // 3 곡까지(고정 상한, 먼저 나온 곡을 남긴다).
    stats 를 주면 raw(LLM 이 준 항목 수, 거르기 전)·after_dedupe(빈 이름·중복·avoid 를 거른 뒤)·responses(받은 JSON)·
    format_error(뒤 묶음이 형식 오류로 멈췄으면 그 내용)를 채운다.
    LLMUnavailable 은 그대로 올린다. LLMFormatError 는 첫 묶음에서 나면 올리고, 뒤 묶음이면 앞 묶음 결과를 쓴다."""
    stats = stats if stats is not None else {}
    stats.update(raw=0, after_dedupe=0, responses=[], format_error=None)
    claim = _claim(topic)
    per_batch = -(-n // BATCHES)
    seen = set(avoid)
    kept: list[Candidate] = []
    for b in range(BATCHES):
        if len(kept) >= n:
            break
        k = min(per_batch, n - len(kept))
        try:
            data, _ = llm.chat_json(_SYSTEM, _prompt(topic, k, kept), _SCHEMA, max_tokens=MAX_TOKENS)
        except LLMFormatError as e:
            if b == 0:
                raise
            stats["format_error"] = str(e)[:200]
            break
        stats["responses"].append(data)
        raw = data.get("songs") if isinstance(data, dict) else None
        raw = raw if isinstance(raw, list) else []
        stats["raw"] += len(raw)
        before = len(kept)
        for s in raw:
            if not isinstance(s, dict):
                continue
            artist, title = str(s.get("artist") or "").strip(), str(s.get("title") or "").strip()
            if not norm(artist) or not norm(title):
                continue
            key = norm(artist) + "|" + norm(title)
            if key in seen:
                continue
            seen.add(key)
            kept.append(Candidate(artist=artist, title=title, key=key, claim=dict(claim)))
        if len(kept) == before:   # 새 곡이 없으면 같은 프롬프트(temperature 0)를 또 보내도 같은 답이다
            break
    stats["after_dedupe"] = len(kept)

    limit = max(1, n // 3)
    counts: dict[str, int] = {}
    out: list[Candidate] = []
    for c in kept:
        a = norm(c.artist)
        if counts.get(a, 0) >= limit:
            continue
        counts[a] = counts.get(a, 0) + 1
        out.append(c)
    return out[:n]
