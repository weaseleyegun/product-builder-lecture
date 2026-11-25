"""한국어 위키백과 검색: 문서 제목·리다이렉트 제목(= 다른 이름)·소개문을 근거로 쓴다.

주의: Wikimedia 는 User-Agent 에 연락처를 요구하며 일반 UA 는 403(로봇 정책)으로 막을 수 있다.
그 경우 `SourceUnavailable` 이 되어 이 소스 없이 계속한다(차단을 우회하지 않는다)."""
from ..models import EvidenceItem, Song
from ..text import norm
from . import clip, query_for
from .http import Http

SOURCE = "ko_wikipedia"
API = "https://ko.wikipedia.org/w/api.php"


def fetch_wikipedia(song: Song, http: Http) -> list[EvidenceItem]:
    data = http.get_json(SOURCE, API, {
        "action": "query", "format": "json", "generator": "search", "gsrsearch": query_for(song), "gsrlimit": 3,
        "prop": "extracts|redirects", "exintro": 1, "explaintext": 1, "exchars": 500, "rdlimit": 20,
    })
    pages = sorted(((data.get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 99))
    items: list[EvidenceItem] = []
    for page in pages[:3]:
        title = page.get("title") or ""
        if not title:
            continue
        redirects = [r["title"] for r in page.get("redirects", []) if r.get("title")]
        text = title
        if redirects:
            text += f" (다른 이름: {', '.join(redirects)})"
        if page.get("extract"):
            text += f": {page['extract']}"
        # 원제를 언급하는 문서(곡 문서)의 제목·리다이렉트만 별칭 근거다. 작곡가·장르 문서 같은 다른 검색 결과는 문맥으로만 쓴다.
        mentions = norm(song.title) in norm(" ".join([title, *redirects, page.get("extract") or ""]))
        items.append(EvidenceItem(id=f"wiki:{len(items) + 1}", source=SOURCE,
                                  url=f"https://ko.wikipedia.org/?curid={page['pageid']}" if page.get("pageid") else None,
                                  text=clip(text), names=[title, *redirects] if mentions else []))
    return items
