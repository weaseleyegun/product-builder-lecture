import json
from datetime import date

from alias_pipeline.evidence.http import SourceUnavailable
from alias_pipeline.generate.templates import (
    ExistingIndex, generation_of, load_existing, overlaps, pick_topics,
)
from alias_pipeline.generate.trends import fetch_trends, match_trends
from alias_pipeline.text import norm

TODAY = date(2026, 12, 16)
EMPTY = ExistingIndex(titles=set(), quiz_songs={})


def test_generation_boundaries():
    assert [generation_of(y) for y in (2004, 2005, 2011, 2012, 2017, 2018)] == ["1", "2", "2", "3", "3", "4"]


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
    topics = pick_topics(EMPTY, [], {}, TODAY, n=500)
    ys = sorted(int(t.value) for t in topics if t.template == "year_hits")
    assert ys[0] == 2000 and ys[-1] == 2025


def test_trend_match_raises_share_score():
    idx = {norm("BTS"): "BTS"}
    base = {(t.template, t.value): t for t in pick_topics(EMPTY, [], idx, TODAY, n=500)}
    with_trend = {(t.template, t.value): t for t in pick_topics(EMPTY, ["BTS"], idx, TODAY, n=500)}
    t = with_trend[("generation_idols", "3")]
    assert t.trend == "BTS"
    assert t.share_score == base[("generation_idols", "3")].share_score + 1.0
    assert with_trend[("year_hits", "2013")].share_score == base[("year_hits", "2013")].share_score + 1.0


def test_trend_fetch_failure_still_returns_topics():
    class Down:
        def get_text(self, *a, **k):
            raise SourceUnavailable("trends", "HTTP 500")
    assert fetch_trends(Down()) == []
    assert len(pick_topics(EMPTY, fetch_trends(Down()), {}, TODAY)) == 3


def test_fetch_trends_parses_titles():
    class Ok:
        def get_text(self, source, url, params, headers=None, extract=None):
            return "<rss><channel><title>Daily Search Trends</title><item><title>BTS</title></item><item><title>날씨</title></item></channel></rss>"
    assert fetch_trends(Ok()) == ["BTS", "날씨"]


def test_match_trends_exact_normalized():
    idx = {norm("방탄소년단"): "방탄소년단", norm("IVE"): "IVE"}
    assert match_trends(["방탄 소년단", "ive!", "아이브 컴백"], idx) == ["방탄소년단", "IVE"]


def test_existing_title_is_never_picked():
    first = pick_topics(EMPTY, [], {}, TODAY, n=1)[0]
    ex = ExistingIndex(titles={first.title}, quiz_songs={})
    again = pick_topics(ex, [], {}, TODAY, n=500)
    assert first.title not in {t.title for t in again}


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


def test_season_raises_mood_share_score():
    summer = {t.value: t for t in pick_topics(EMPTY, [], {}, date(2026, 7, 10), n=500) if t.template == "mood"}
    assert summer["여름"].share_score == 0.5
    assert summer["겨울"].share_score == 0.0


def test_load_existing_merges(tmp_path):
    p = tmp_path / "alias_targets.json"
    p.write_text(json.dumps({"songs": [
        {"key": "a|x", "artist": "a", "title": "x", "priority": 0, "questions": [{"id": "1", "quiz_id": "q1"}, {"id": "2", "quiz_id": "q2"}]},
        {"key": "b|y", "artist": "b", "title": "y", "priority": 0, "questions": [{"id": "3", "quiz_id": "q1"}]},
    ]}), encoding="utf-8")
    idx = load_existing(p, {"T"}, {"q1": {"c|z"}, "q9": {"d|w"}})
    assert idx.titles == {"T"}
    assert idx.quiz_songs == {"q1": {"a|x", "b|y", "c|z"}, "q2": {"a|x"}, "q9": {"d|w"}}
