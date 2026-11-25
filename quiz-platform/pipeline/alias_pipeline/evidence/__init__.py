"""근거 수집기: 곡 하나에 대해 외부 자료를 모아 `EvidenceItem` 목록으로 돌려준다. 모두 캐시·속도 제한 `Http`를 쓴다."""
import unicodedata

from ..models import Song

MAX_TEXT = 500  # 근거 한 건의 최대 글자 수(프롬프트 길이를 통제)


def query_for(song: Song) -> str:
    """검색어 "곡명 가수". 위키 API 는 NFC 가 아닌 텍스트를 거절하므로 NFC 로 정규화한다."""
    return unicodedata.normalize("NFC", f"{song.title} {song.artist}").strip()


def clip(text: str, n: int = MAX_TEXT) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"
