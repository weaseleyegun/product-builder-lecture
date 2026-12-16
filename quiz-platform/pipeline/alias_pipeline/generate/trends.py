"""구글 트렌드 일간 RSS → 오늘 뜨는 검색어, 그중 우리가 아는 가수 이름과 일치하는 것."""
from xml.etree import ElementTree

from ..evidence.http import Http, SourceUnavailable
from ..text import norm

TRENDS_URL = "https://trends.google.com/trending/rss"


def fetch_trends(http: Http) -> list[str]:
    """일간 트렌드의 `<item><title>` 목록. 어떤 이유로든 실패하면 `[]` (트렌드는 가산점일 뿐이다)."""
    try:
        text = http.get_text("google_trends", TRENDS_URL, {"geo": "KR"})
        root = ElementTree.fromstring(text)
    except (SourceUnavailable, ElementTree.ParseError, ValueError):
        return []
    titles = []
    for item in root.iter("item"):
        t = item.find("title")
        if t is not None and (t.text or "").strip():
            titles.append(t.text.strip())
    return titles


def match_trends(trends: list[str], artist_index: dict[str, str]) -> list[str]:
    """정규화한 검색어가 가수 이름(별칭 포함)과 완전히 같을 때만 그 가수의 표시 이름을 돌려준다."""
    out: list[str] = []
    for t in trends:
        name = artist_index.get(norm(t))
        if name and name not in out:
            out.append(name)
    return out
