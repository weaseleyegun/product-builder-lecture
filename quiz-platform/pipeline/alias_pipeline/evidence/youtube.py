"""유튜브 한국어 검색 제목: 한국 이용자가 그 곡을 실제로 어떻게 부르는지(제목 빈도)를 근거로 쓴다.

주의: 비공식 HTML 스크레이핑(`ytInitialData` 파싱)이라 약관상 회색지대이고 구조가 바뀌면 깨진다. 소량·저속·캐시로만 쓰고,
브라우저 UA 위장 같은 우회는 하지 않는다 — 막히거나 형식이 바뀌면 `SourceUnavailable` 로 강등된다.
(`scripts/lib/yt_resolve.mjs` 의 `searchYouTube` 를 포팅.)"""
import json
import re

from ..config import OFFICIAL_YT_CHANNELS
from ..models import EvidenceItem, Song
from ..text import has_hangul, norm
from . import clip, query_for
from .http import Http

SOURCE = "youtube_ko"
URL = "https://www.youtube.com/results"
MAX_RESULTS = 10   # 검색 결과 상위 몇 개를 볼지(그중 한글 제목만 근거로 쓴다)
_INITIAL_DATA = re.compile(r"var ytInitialData = (\{.*?\});</script>", re.DOTALL)


def _walk(node, out: list) -> None:
    if isinstance(node, dict):
        v = node.get("videoRenderer")
        if isinstance(v, dict) and v.get("videoId"):
            out.append(v)
        for child in node.values():
            _walk(child, out)
    elif isinstance(node, list):
        for child in node:
            _walk(child, out)


def _badges(renderer: dict) -> list[str]:
    return [b["metadataBadgeRenderer"].get("style", "") for b in renderer.get("ownerBadges") or [] if "metadataBadgeRenderer" in b]


def _is_official(row: dict) -> bool:
    """공식 아티스트 배지가 있거나, 인증 배지가 있는 알려진 소속사·유통사 채널."""
    badges = row.get("badges") or []
    return ("BADGE_STYLE_TYPE_VERIFIED_ARTIST" in badges
            or ("BADGE_STYLE_TYPE_VERIFIED" in badges and norm(row.get("channel", "")) in OFFICIAL_YT_CHANNELS))


def _extract_results(html: str) -> str:
    """HTML 에서 상위 결과의 (id, 제목, 채널, 배지)만 추려 작은 JSON 문자열로 돌려준다(원문 ~1MB 대신 캐시)."""
    m = _INITIAL_DATA.search(html)
    if not m:
        raise ValueError("no ytInitialData")
    renderers: list = []
    _walk(json.loads(m.group(1)), renderers)
    rows = []
    for v in renderers[:MAX_RESULTS]:
        title = "".join(r.get("text", "") for r in (v.get("title") or {}).get("runs", []))
        channel = (((v.get("ownerText") or {}).get("runs") or [{}])[0]).get("text", "")
        rows.append({"id": v["videoId"], "title": title, "channel": channel, "badges": _badges(v)})
    return json.dumps(rows, ensure_ascii=False)


def fetch_youtube(song: Song, http: Http) -> list[EvidenceItem]:
    rows = http.get_json(SOURCE, URL, {"search_query": query_for(song), "hl": "ko", "gl": "KR"},
                         headers={"Accept-Language": "ko-KR,ko;q=0.9"}, extract=_extract_results, cache_tag="badges")
    items: list[EvidenceItem] = []
    for r in rows:
        if not has_hangul(r.get("title", "")):
            continue
        items.append(EvidenceItem(id=f"yt:{len(items) + 1}", source=SOURCE, url=f"https://www.youtube.com/watch?v={r['id']}",
                                  text=clip(f"{r['title']} | {r.get('channel', '')}".rstrip(" |")),
                                  names=[r["title"]], group=r.get("channel") or None, official=_is_official(r)))   # 채널 이름은 별칭 근거가 아니다
    return items
