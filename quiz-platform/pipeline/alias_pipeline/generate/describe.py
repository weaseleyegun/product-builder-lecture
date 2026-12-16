"""퀴즈 소개 문단: LLM 이 쓰고, 근거 없는 숫자·단정어는 기계가 걸러 낸다. 걸리면 틀 문구를 쓴다."""
import re

from ..llm.base import LLMClient, LLMFormatError, LLMUnavailable
from .templates import Topic

# Worker 검사(src/quality/constants.js LIMITS.description)와 같은 범위. 벗어나면 assemble 이 valid:false 를 낸다.
MIN_LEN, MAX_LEN = 300, 1200
SUPERLATIVES = ["1위", "최초", "역대", "밀리언", "수상", "차트", "최고", "최다", "신기록", "대상"]
_DIGITS = re.compile(r"\d+")
_URL = re.compile(r"https?:|www\.", re.IGNORECASE)

_SYSTEM = (
    "너는 노래 맞히기 퀴즈의 소개 문단을 쓰는 작가다. 한국어 해요체로 350~600자의 한 문단을 쓴다. "
    "주어진 정보에 없는 사실(순위, 기록, 수상, 연도, 숫자)은 절대 지어내지 않는다. "
    "1위, 최초, 역대, 밀리언, 수상, 차트, 최고, 최다, 신기록, 대상 같은 단정적인 표현과 URL 은 쓰지 않는다. "
    '{"description": "..."} 형식의 JSON 만 답한다.'
)
_SCHEMA = {"type": "object", "properties": {"description": {"type": "string"}}, "required": ["description"]}


def check_description(text: str, allowed: set[str]) -> list[str]:
    """문제 목록(비면 통과). 허용 목록 밖 숫자, 단정어, URL, 길이(MIN_LEN~MAX_LEN자)를 본다."""
    text = (text or "").strip()
    problems = []
    if not MIN_LEN <= len(text) <= MAX_LEN:
        problems.append(f"길이 {len(text)}자 (허용 {MIN_LEN}~{MAX_LEN})")
    for n in dict.fromkeys(_DIGITS.findall(text)):
        if n not in allowed:
            problems.append(f"근거 없는 숫자: {n}")
    for w in SUPERLATIVES:
        if w in text:
            problems.append(f"단정어: {w}")
    if _URL.search(text):
        problems.append("URL 포함")
    return problems


def _template(topic: Topic, n: int, artists: list[str]) -> str:
    uniq = list(dict.fromkeys(a for a in artists if a))[:3]
    tail = f" {', '.join(uniq)} 등의 노래를" if uniq else " 노래를"
    return f"{topic.blurb} 이 퀴즈에는 {n}곡이 나와요.{tail} 짧게 듣고 제목을 맞혀 보세요."


def write_description_ex(llm: LLMClient | None, topic: Topic, songs: list[str], artists: list[str]) -> tuple[str, bool]:
    """(문단, LLM 문단을 썼는가). LLM 이 없거나 실패하거나 검사에 걸리면 틀 문구와 False.
    False 일 때 틀 문구는 기록·로그용이다: run.py 는 assemble 에 설명을 보내지 않아 buildSongDraft 의 300자 이상 문구가 쓰인다."""
    fallback = _template(topic, len(songs), artists), False
    if llm is None:
        return fallback
    allowed = set(_DIGITS.findall(f"{topic.value} {topic.title}"))
    allowed.add(str(len(songs)))
    for s in [*songs, *artists]:
        allowed.update(_DIGITS.findall(s))
    sample = ", ".join(dict.fromkeys(artists[:10]))
    user = (f"퀴즈 제목: {topic.title}\n한 줄 소개: {topic.blurb}\n곡 수: {len(songs)}\n"
            f"가수 예시: {sample}\n이 정보만으로 소개 문단을 써라.")
    try:
        data, _ = llm.chat_json(_SYSTEM, user, _SCHEMA)
    except (LLMFormatError, LLMUnavailable):
        return fallback
    text = data.get("description") if isinstance(data, dict) else None
    if not isinstance(text, str):
        return fallback
    text = text.strip()
    return fallback if check_description(text, allowed) else (text, True)


def write_description(llm: LLMClient | None, topic: Topic, songs: list[str], artists: list[str]) -> str:
    return write_description_ex(llm, topic, songs, artists)[0]
