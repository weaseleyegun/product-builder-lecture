"""MusicBrainz 작품(work) 검색: 별칭(모든 로케일)을 근거로 쓴다. 한국어 별칭이 없는 작품이 많아 보조 근거다."""
from ..models import EvidenceItem, Song
from . import clip
from .http import Http

SOURCE = "musicbrainz"
API = "https://musicbrainz.org/ws/2/work"
MIN_SCORE = 90   # 검색 점수가 낮은 작품(이름만 비슷한 다른 곡)은 근거로 쓰지 않는다
MAX_ITEMS = 3


def fetch_musicbrainz(song: Song, http: Http) -> list[EvidenceItem]:
    data = http.get_json(SOURCE, API, {"query": f'work:"{song.title}"', "fmt": "json", "limit": 5})
    items: list[EvidenceItem] = []
    for work in data.get("works", []):
        if (work.get("score") or 0) < MIN_SCORE or not work.get("title"):
            continue
        text = f"MusicBrainz 작품: {work['title']}"
        names = [a["name"] + (f" [{a['locale']}]" if a.get("locale") else "") for a in work.get("aliases", []) if a.get("name")]
        if names:
            text += f"; 별칭: {', '.join(names)}"
        items.append(EvidenceItem(id=f"mb:{len(items) + 1}", source=SOURCE,
                                  url=f"https://musicbrainz.org/work/{work['id']}" if work.get("id") else None,
                                  text=clip(text), names=[work["title"], *[a["name"] for a in work.get("aliases", []) if a.get("name")]]))
        if len(items) >= MAX_ITEMS:
            break
    return items
