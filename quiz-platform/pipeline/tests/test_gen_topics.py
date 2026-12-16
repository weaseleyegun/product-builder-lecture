import json
from datetime import date

from alias_pipeline.evidence.http import SourceUnavailable
from alias_pipeline.generate.templates import (
    ExistingIndex, agency_of_channel, build_templates, generation_of, load_existing, overlaps, pick_topics,
)
from alias_pipeline.generate.trends import fetch_trends, match_trends
from alias_pipeline.text import norm

TODAY = date(2026, 12, 16)
EMPTY = ExistingIndex(titles=set(), quiz_songs={})


def test_generation_boundaries():
    assert [generation_of(y) for y in (2002, 2003, 2011, 2012, 2017, 2018)] == ["1", "2", "2", "3", "3", "4"]


def test_topics_with_a_fact_rank_above_mood():
    topics = pick_topics(EMPTY, [], {}, TODAY, n=200)
    seen_mood = False
    for t in topics:
        if t.fact is None:
            seen_mood = True
        else:
            assert not seen_mood
    assert topics[0].fact is not None and topics[0].verify_score == 1.0
    assert any(t.fact is None and t.verify_score == 0.2 for t in topics)


def test_year_values_run_2000_to_last_year():
    ys = [t for t in build_templates(TODAY) if t.key == "year_hits"][0].values
    assert ys[0] == "2000" and ys[-1] == "2025" and len(ys) == 26


def _by_template(topics):
    return {t.template: t for t in topics}


def test_trend_match_raises_share_score():
    idx = {norm("BTS"): "BTS"}
    base = _by_template(pick_topics(EMPTY, [], idx, TODAY, n=10))
    with_trend = _by_template(pick_topics(EMPTY, ["BTS"], idx, TODAY, n=10))
    g = with_trend["generation_idols"]
    assert (g.value, g.trend) == ("3", "BTS")
    assert g.share_score == base["generation_idols"].share_score + 1.0
    y = with_trend["year_hits"]
    assert (y.value, y.trend) == ("2013", "BTS") and y.share_score == 1.0


def test_trend_debut_year_found_through_any_alias():
    idx = {"bts": "BTS", "방탄소년단특별판": "BTS"}
    g = _by_template(pick_topics(EMPTY, ["BTS"], idx, TODAY, n=10))["generation_idols"]
    assert g.trend == "BTS" and g.value == "3"
    idx = {"방탄소년단": "방탄", "방탄소년단특별판": "방탄"}   # display name itself is unknown; alias key has the year
    g = _by_template(pick_topics(EMPTY, ["방탄소년단"], idx, TODAY, n=10))["generation_idols"]
    assert g.trend == "방탄"


def test_trend_fetch_failure_still_returns_topics():
    class Down:
        def get_text(self, *a, **k):
            raise SourceUnavailable("trends", "HTTP 500")
    assert fetch_trends(Down(), TODAY) == []
    assert len(pick_topics(EMPTY, fetch_trends(Down(), TODAY), {}, TODAY)) == 3


def test_fetch_trends_parses_titles():
    class Ok:
        def get_text(self, source, url, params, headers=None, extract=None):
            return "<rss><channel><title>Daily Search Trends</title><item><title>BTS</title></item><item><title>날씨</title></item></channel></rss>"
    assert fetch_trends(Ok(), TODAY) == ["BTS", "날씨"]


def test_fetch_trends_puts_the_date_in_the_request():
    seen = []

    class Rec:
        def get_text(self, source, url, params, headers=None, extract=None):
            seen.append(dict(params))
            return "<rss><channel/></rss>"
    fetch_trends(Rec(), date(2026, 12, 16))
    fetch_trends(Rec(), date(2026, 12, 17))
    assert seen == [{"geo": "KR", "d": "2026-12-16"}, {"geo": "KR", "d": "2026-12-17"}]


def test_agency_of_channel():
    assert agency_of_channel("STARSHIP 및 IVE") == "STARSHIP"
    assert agency_of_channel("HYBE LABELS 및 LE SSERAFIM") == "HYBE"
    assert agency_of_channel("BIGHIT MUSIC") == "HYBE"
    assert agency_of_channel("pledis entertainment") == "PLEDIS"
    assert agency_of_channel("KQ Entertainment & ATEEZ") == "KQ"
    assert agency_of_channel("JYP Entertainment x Someone") == "JYP"
    assert agency_of_channel("smtown AND someone") == "SM"
    assert agency_of_channel("Stone Music Entertainment") is None
    assert agency_of_channel("Some Random Channel") is None
    assert agency_of_channel(None) is None


def test_match_trends_exact_normalized():
    idx = {norm("방탄소년단"): "방탄소년단", norm("IVE"): "IVE"}
    assert match_trends(["방탄 소년단", "ive!", "아이브 컴백"], idx) == ["방탄소년단", "IVE"]


def test_existing_title_is_never_picked():
    first = pick_topics(EMPTY, [], {}, TODAY, n=1)[0]
    ex = ExistingIndex(titles={first.title.upper().replace(" ", "")}, quiz_songs={})   # compared by norm
    assert first.title not in {t.title for t in pick_topics(ex, [], {}, TODAY, n=10)}


def test_overlap_over_half_is_detected():
    quiz = {f"s{i}" for i in range(30)}
    idx = ExistingIndex(titles=set(), quiz_songs={"q1": quiz})
    mix = {f"s{i}" for i in range(16)} | {f"n{i}" for i in range(14)}            # 16/30
    assert overlaps(idx, mix) is True
    mix = {f"s{i}" for i in range(15)} | {f"n{i}" for i in range(15)}            # 15/30
    assert overlaps(idx, mix) is False
    assert overlaps(idx, set()) is False


def test_pick_is_deterministic_for_the_same_day():
    a = pick_topics(EMPTY, ["BTS"], {norm("BTS"): "BTS"}, TODAY)
    b = pick_topics(EMPTY, ["BTS"], {norm("BTS"): "BTS"}, TODAY)
    assert a == b


def test_no_trends_picks_three_different_templates():
    topics = pick_topics(EMPTY, [], {}, TODAY, n=3)
    assert len({t.template for t in topics}) == 3


def test_consecutive_days_rotate_values():
    a = _by_template(pick_topics(EMPTY, [], {}, date(2026, 12, 16), n=10))
    b = _by_template(pick_topics(EMPTY, [], {}, date(2026, 12, 17), n=10))
    assert all(a[k].value != b[k].value for k in ("year_hits", "agency_hits", "generation_idols"))


def test_season_raises_mood_share_score():
    summer = _by_template(pick_topics(EMPTY, [], {}, date(2026, 7, 10), n=10))["mood"]
    assert summer.share_score == 0.5 and summer.value in {"여름", "비 오는 날"}
    winter = _by_template(pick_topics(EMPTY, [], {}, date(2026, 1, 10), n=10))["mood"]
    assert (winter.value, winter.share_score) == ("겨울", 0.5)


def test_load_existing_merges(tmp_path):
    p = tmp_path / "alias_targets.json"
    p.write_text(json.dumps({"songs": [
        {"key": "a|x", "artist": "a", "title": "x", "priority": 0, "questions": [{"id": "1", "quiz_id": "q1"}, {"id": "2", "quiz_id": "q2"}]},
        {"key": "b|y", "artist": "b", "title": "y", "priority": 0, "questions": [{"id": "3", "quiz_id": "q1"}]},
    ]}), encoding="utf-8")
    idx = load_existing(p, {"T"}, {"q1": {"c|z"}, "q9": {"d|w"}})
    assert idx.titles == {"T"}
    assert idx.quiz_songs == {"q1": {"a|x", "b|y", "c|z"}, "q2": {"a|x"}, "q9": {"d|w"}}
