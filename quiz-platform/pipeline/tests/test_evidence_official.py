import json
from pathlib import Path

import httpx
import pytest

from alias_pipeline.config import UA
from alias_pipeline.evidence.http import Http, SourceUnavailable
from alias_pipeline.evidence.itunes import fetch_itunes
from alias_pipeline.evidence.musicbrainz import fetch_musicbrainz
from alias_pipeline.evidence.wikipedia import fetch_wikipedia
from alias_pipeline.models import Song

FIX = Path(__file__).parent / "fixtures"
SONG = Song(key="beethoven|fürelise", artist="Beethoven", title="Für Elise", priority=1)


def fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def http_with(handler, **kw):
    return Http(transport=httpx.MockTransport(handler), **kw)


def json_ok(payload):
    return httpx.Response(200, json=payload)


# ── Http ────────────────────────────────────────────────────
def test_http_caches_responses_and_does_not_cache_errors(tmp_path):
    calls = []
    replies = iter([httpx.Response(500, text="boom"), json_ok({"a": 1})])

    def handler(req):
        calls.append(req)
        return next(replies)

    http = http_with(handler, cache_dir=tmp_path, min_interval={})   # 속도 제한은 별도 테스트에서 검증
    with pytest.raises(SourceUnavailable):
        http.get_json("itunes_kr", "https://x.test/a", {"q": 1})
    assert list(tmp_path.rglob("*.txt")) == []          # 오류는 캐시하지 않는다
    assert http.get_json("itunes_kr", "https://x.test/a", {"q": 1}) == {"a": 1}
    assert http.get_json("itunes_kr", "https://x.test/a", {"q": 1}) == {"a": 1}
    assert len(calls) == 2                               # 세 번째 호출은 캐시에서


def test_http_non_json_body_is_unavailable_and_not_cached(tmp_path):
    http = http_with(lambda req: httpx.Response(200, text="<html>blocked</html>"), cache_dir=tmp_path)
    with pytest.raises(SourceUnavailable):
        http.get_json("musicbrainz", "https://x.test/a", {})
    assert list(tmp_path.rglob("*.txt")) == []


def test_http_rate_limits_per_source():
    now = [0.0]
    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        now[0] += s

    http = http_with(lambda req: json_ok({}), min_interval={"musicbrainz": 1.1}, sleep=fake_sleep, clock=lambda: now[0])
    http.get_json("musicbrainz", "https://x.test/a", {"n": 1})
    assert sleeps == []                                  # 첫 호출은 기다리지 않는다
    http.get_json("musicbrainz", "https://x.test/a", {"n": 2})
    assert len(sleeps) == 1 and abs(sleeps[0] - 1.1) < 1e-9
    http.get_json("itunes_kr", "https://x.test/a", {"n": 3})   # 다른 소스는 영향 없음
    assert len(sleeps) == 1


def test_http_sends_user_agent():
    seen = []
    http = http_with(lambda req: (seen.append(req.headers["user-agent"]), json_ok({}))[1])
    http.get_json("itunes_kr", "https://x.test/a", {})
    assert seen == [UA]


def test_user_agent_has_no_email():
    assert "@" not in UA


# ── Wikipedia ───────────────────────────────────────────────
def test_wikipedia_items_have_title_redirects_and_extract():
    seen = []

    def handler(req):
        seen.append(req)
        return json_ok(fixture("wiki_search.json"))

    items = fetch_wikipedia(SONG, http_with(handler))
    assert [i.id for i in items] == ["wiki:1", "wiki:2", "wiki:3"]
    assert {i.source for i in items} == {"ko_wikipedia"}
    assert "엘리제를 위하여" in items[0].text and "포 엘리제" in items[0].text and "피아노 독주곡" in items[0].text
    assert seen[0].url.host == "ko.wikipedia.org"
    q = seen[0].url.params["gsrsearch"]
    assert "Für Elise" in q and "Beethoven" in q


def test_wikipedia_robot_policy_403_is_unavailable():
    http = http_with(lambda req: httpx.Response(403, text="Please respect our robot policy"))
    with pytest.raises(SourceUnavailable) as e:
        fetch_wikipedia(SONG, http)
    assert e.value.source == "ko_wikipedia"


def test_evidence_text_is_clipped():
    payload = {"query": {"pages": {"1": {"pageid": 1, "title": "t", "index": 1, "extract": "가" * 5000}}}}
    items = fetch_wikipedia(SONG, http_with(lambda req: json_ok(payload)))
    assert len(items[0].text) <= 500


# ── MusicBrainz ─────────────────────────────────────────────
def test_musicbrainz_items_list_all_aliases_of_high_score_works():
    items = fetch_musicbrainz(SONG, http_with(lambda req: json_ok(fixture("mb_work.json"))))
    assert len(items) == 1                               # score 55 인 두 번째 작품은 제외
    assert items[0].id == "mb:1" and items[0].source == "musicbrainz"
    assert "엘리제를 위하여" in items[0].text and "Bagatelle No. 25 in A minor" in items[0].text


# ── iTunes KR ───────────────────────────────────────────────
def test_itunes_uses_kr_store_and_formats_text():
    seen = []

    def handler(req):
        seen.append(req)
        return json_ok(fixture("itunes_search.json"))

    items = fetch_itunes(SONG, http_with(handler))
    p = seen[0].url.params
    assert p["country"] == "kr" and p["media"] == "music"      # 대문자 KR·entity=song 은 결과가 0건이었다
    assert items[0].id == "itunes:1" and items[0].source == "itunes_kr"
    assert items[0].text == "Dynamite — 방탄소년단"


def test_itunes_text_includes_collection_when_present():
    payload = {"resultCount": 1, "results": [{"trackName": "엘리제를 위하여", "artistName": "베토벤", "collectionName": "클래식 베스트"}]}
    items = fetch_itunes(SONG, http_with(lambda req: json_ok(payload)))
    assert items[0].text == "엘리제를 위하여 — 베토벤 (클래식 베스트)"


# ── 근거 항목의 'names' (C1: 가수·채널·앨범 이름이 별칭 근거로 세어지지 않게) ──────────
def test_itunes_names_are_the_track_only_and_the_artist_is_carried_separately():
    payload = {"resultCount": 1, "results": [{"trackName": "엘리제를 위하여", "artistName": "베토벤", "collectionName": "클래식 베스트"}]}
    item = fetch_itunes(SONG, http_with(lambda req: json_ok(payload)))[0]
    assert item.names == ["엘리제를 위하여"] and item.artist == "베토벤"


def test_wikipedia_names_are_titles_and_redirects_of_pages_that_mention_the_song():
    items = fetch_wikipedia(SONG, http_with(lambda req: json_ok(fixture("wiki_search.json"))))
    assert items[0].names == ["엘리제를 위하여", "포 엘리제", "Für Elise"]
    assert items[1].names == [] and items[2].names == []        # 곡을 언급하지 않는 문서(작곡가·장르 문서)는 별칭 근거가 아니다


def test_musicbrainz_names_are_the_work_title_and_its_aliases():
    items = fetch_musicbrainz(SONG, http_with(lambda req: json_ok(fixture("mb_work.json"))))
    assert items[0].names == ["Für Elise", "엘리제를 위하여", "Bagatelle No. 25 in A minor"]


def test_user_agent_names_site_for_wikimedia_policy():
    # Wikimedia 는 연락처 없는 UA 를 403 으로 막는다(2026-12 확인). 이메일 대신 사이트 주소로 밝힌다.
    assert "https://quiz-rank.com" in UA
