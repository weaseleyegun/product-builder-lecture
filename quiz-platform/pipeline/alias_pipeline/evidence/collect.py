"""곡 하나의 근거를 모든 소스에서 모은다. 어떤 소스가 막혀도 예외를 던지지 않고 '못 쓴 소스' 목록으로 알린다."""
import logging
from typing import Callable

from ..models import EvidenceItem, Song
from .http import Http, SourceUnavailable
from .itunes import fetch_itunes
from .musicbrainz import fetch_musicbrainz
from .wikipedia import fetch_wikipedia
from .youtube import fetch_youtube

log = logging.getLogger(__name__)

Fetcher = Callable[[Song, Http], list[EvidenceItem]]
FETCHERS: list[tuple[str, Fetcher]] = [
    ("ko_wikipedia", fetch_wikipedia),
    ("musicbrainz", fetch_musicbrainz),
    ("itunes_kr", fetch_itunes),
    ("youtube_ko", fetch_youtube),
]


def collect_evidence(song: Song, http: Http, fetchers: list[tuple[str, Fetcher]] | None = None) -> tuple[list[EvidenceItem], list[str]]:
    """(근거 목록, 못 쓴 소스 이름 목록). 응답 형식이 예상과 달라 파서가 터져도(밤새 도는 배치가 멈추지 않게) 그 소스만 못 쓴 것으로 센다."""
    items: list[EvidenceItem] = []
    unavailable: list[str] = []
    for name, fetch in (fetchers or FETCHERS):
        try:
            items.extend(fetch(song, http))
        except SourceUnavailable as e:
            log.warning("%s", e)
            unavailable.append(name)
        except Exception:  # noqa: BLE001 - 파서 오류도 소스 단위로 격리
            log.exception("evidence source %s failed unexpectedly", name)
            unavailable.append(name)
    return items, unavailable
