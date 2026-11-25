"""iTunes Search(한국 스토어): 한국에서 발매된 표기(가수·곡명)를 근거로 쓴다.

주의: `country` 는 **소문자 kr** 이고 `media=music` 이어야 한다(대문자 KR·entity=song 조합은 결과가 0건이었다)."""
from ..models import EvidenceItem, Song
from . import clip, query_for
from .http import Http

SOURCE = "itunes_kr"
API = "https://itunes.apple.com/search"


def fetch_itunes(song: Song, http: Http) -> list[EvidenceItem]:
    data = http.get_json(SOURCE, API, {"term": query_for(song), "country": "kr", "media": "music", "limit": 5})
    items: list[EvidenceItem] = []
    for r in data.get("results", []):
        if not r.get("trackName"):
            continue
        text = f"{r['trackName']} — {r.get('artistName', '')}".rstrip(" —")
        if r.get("collectionName"):
            text += f" ({r['collectionName']})"
        items.append(EvidenceItem(id=f"itunes:{len(items) + 1}", source=SOURCE, url=r.get("trackViewUrl"), text=clip(text),
                                  names=[r["trackName"]], artist=r.get("artistName") or None))   # 가수·앨범 이름은 별칭 근거가 아니다
    return items
