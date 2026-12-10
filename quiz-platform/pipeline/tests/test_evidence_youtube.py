from pathlib import Path

import httpx
import pytest

from alias_pipeline.evidence.collect import collect_evidence
from alias_pipeline.evidence.http import Http, SourceUnavailable
from alias_pipeline.evidence.youtube import fetch_youtube
from alias_pipeline.models import EvidenceItem, Song

FIX = Path(__file__).parent / "fixtures"
SONG = Song(key="beethoven|fürelise", artist="Beethoven", title="Für Elise", priority=1)
YT_HTML = (FIX / "yt_results.html").read_text(encoding="utf-8")


def http_with(handler, **kw):
    kw.setdefault("min_interval", {})
    return Http(transport=httpx.MockTransport(handler), **kw)


# ── Http.extract ────────────────────────────────────────────
def test_http_caches_only_the_extracted_part(tmp_path):
    http = http_with(lambda req: httpx.Response(200, text='<html>junk {"a": 1} junk</html>'), cache_dir=tmp_path)
    extract = lambda t: t[t.index("{"): t.rindex("}") + 1]
    assert http.get_json("youtube_ko", "https://x.test/a", {}, extract=extract) == {"a": 1}
    assert [p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.txt")] == ['{"a": 1}']
    assert http.get_json("youtube_ko", "https://x.test/a", {}, extract=extract) == {"a": 1}   # 캐시에서


# ── YouTube ─────────────────────────────────────────────────
def test_youtube_keeps_only_hangul_titles_with_channel():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, text=YT_HTML)

    items = fetch_youtube(SONG, http_with(handler))
    assert [i.id for i in items] == ["yt:1", "yt:2"]                     # 영어 제목은 빠진다
    assert {i.source for i in items} == {"youtube_ko"}
    assert items[0].text == "엘리제를 위하여 - 베토벤 (Für Elise) | 클래식 라이브러리"
    assert items[1].text == "베토벤 엘리제를 위하여 피아노 | 피아노TV"         # 제목이 여러 run 으로 쪼개져도 이어 붙인다
    assert items[0].url == "https://www.youtube.com/watch?v=bbbbbbbbbbb"
    p = seen[0].url.params
    assert p["hl"] == "ko" and p["gl"] == "KR" and "Für Elise" in p["search_query"]


def test_youtube_missing_initial_data_raises_unavailable():
    http = http_with(lambda req: httpx.Response(200, text="<html>consent page</html>"))
    with pytest.raises(SourceUnavailable) as e:
        fetch_youtube(SONG, http)
    assert e.value.source == "youtube_ko"


# ── collect_evidence ────────────────────────────────────────
def router(blocked=()):
    """호스트별로 응답을 돌려주는 가짜 서버. blocked 에 든 호스트는 403."""
    import json
    wiki = json.loads((FIX / "wiki_search.json").read_text(encoding="utf-8"))
    mb = json.loads((FIX / "mb_work.json").read_text(encoding="utf-8"))
    itunes = json.loads((FIX / "itunes_search.json").read_text(encoding="utf-8"))

    def handler(req):
        host = req.url.host
        if host in blocked:
            return httpx.Response(403, text="blocked")
        if host == "ko.wikipedia.org":
            return httpx.Response(200, json=wiki)
        if host == "musicbrainz.org":
            return httpx.Response(200, json=mb)
        if host == "itunes.apple.com":
            return httpx.Response(200, json=itunes)
        return httpx.Response(200, text=YT_HTML)

    return handler


def test_collect_gathers_all_sources_in_order_with_unique_ids():
    items, unavailable = collect_evidence(SONG, http_with(router()))
    assert unavailable == []
    assert [i.source for i in items][0] == "ko_wikipedia" and items[-1].source == "youtube_ko"
    assert {i.source for i in items} == {"ko_wikipedia", "musicbrainz", "itunes_kr", "youtube_ko"}
    ids = [i.id for i in items]
    assert len(ids) == len(set(ids))


def test_collect_degrades_when_youtube_blocked():
    items, unavailable = collect_evidence(SONG, http_with(router(blocked={"www.youtube.com"})))
    assert unavailable == ["youtube_ko"]
    assert {i.source for i in items} == {"ko_wikipedia", "musicbrainz", "itunes_kr"}


def test_collect_survives_every_source_down():
    blocked = {"ko.wikipedia.org", "musicbrainz.org", "itunes.apple.com", "www.youtube.com"}
    items, unavailable = collect_evidence(SONG, http_with(router(blocked=blocked)))
    assert items == [] and unavailable == ["ko_wikipedia", "musicbrainz", "itunes_kr", "youtube_ko"]


def test_collect_treats_an_unexpected_parser_error_as_unavailable():
    def broken(song, http):
        raise ValueError("response shape changed")

    def ok(song, http):
        return [EvidenceItem(id="x:1", source="itunes_kr", text="t")]

    items, unavailable = collect_evidence(SONG, http_with(router()), fetchers=[("ko_wikipedia", broken), ("itunes_kr", ok)])
    assert unavailable == ["ko_wikipedia"] and [i.id for i in items] == ["x:1"]


def test_youtube_names_exclude_the_channel_and_group_by_channel():
    items = fetch_youtube(SONG, http_with(lambda req: httpx.Response(200, text=YT_HTML)))
    assert items[0].names == ["엘리제를 위하여 - 베토벤 (Für Elise)"] and items[0].group == "클래식 라이브러리"
    assert items[1].names == ["베토벤 엘리제를 위하여 피아노"] and items[1].group == "피아노TV"


# ── 공식 채널 판별(배지) ────────────────────────────────────
def page(*rows):
    import json
    vids = [{"videoRenderer": {"videoId": f"v{i}", "title": {"runs": [{"text": "엘리제"}]}, "ownerText": {"runs": [{"text": ch}]},
                               "ownerBadges": [{"metadataBadgeRenderer": {"style": b}}] if b else []}} for i, (ch, b) in enumerate(rows)]
    return "<script>var ytInitialData = " + json.dumps({"contents": vids}) + ";</script>"


def test_official_needs_the_artist_badge_or_a_verified_known_label():
    ARTIST, VERIFIED = "BADGE_STYLE_TYPE_VERIFIED_ARTIST", "BADGE_STYLE_TYPE_VERIFIED"
    html = page(("2NE1", ARTIST), ("1theK (원더케이)", VERIFIED), ("1theK (원더케이)", None), ("웅키", VERIFIED), ("10CM_Official", None))
    items = fetch_youtube(SONG, http_with(lambda req: httpx.Response(200, text=html)))
    assert [i.official for i in items] == [True, True, False, False, False]


def test_a_cache_written_before_badges_existed_is_not_reused(tmp_path):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, text=page(("2NE1", "BADGE_STYLE_TYPE_VERIFIED_ARTIST")))

    from alias_pipeline.evidence import query_for, youtube as y
    http = http_with(handler, cache_dir=tmp_path)
    http.get_json(y.SOURCE, y.URL, {"search_query": query_for(SONG), "hl": "ko", "gl": "KR"},
                  headers={"Accept-Language": "ko-KR,ko;q=0.9"}, extract=lambda t: '[{"id":"old","title":"엘리제","channel":"2NE1"}]')
    assert fetch_youtube(SONG, http)[0].official is True and len(calls) == 2
    fetch_youtube(SONG, http)
    assert len(calls) == 2
