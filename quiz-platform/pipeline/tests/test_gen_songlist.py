import pytest

from alias_pipeline.generate.songlist import Candidate, propose_songs
from alias_pipeline.generate.templates import Topic
from alias_pipeline.llm.base import LLMFormatError, LLMUnavailable
from alias_pipeline.models import CallMetrics
from alias_pipeline.text import norm


class FakeLLM:
    name = "fake"

    def __init__(self, data=None, exc=None):
        self.data, self.exc, self.calls = data, exc, []

    def chat_json(self, system, user, schema=None):
        self.calls.append((system, user, schema))
        if self.exc:
            raise self.exc
        return self.data, CallMetrics(model="fake", latency_s=0.0)


def topic(fact="release_year", value="2015", title="2015년 히트곡 퀴즈"):
    return Topic(template="year_hits", value=value, title=title, blurb="b", fact=fact,
                 share_score=1.0, verify_score=1.0, trend=None)


def songs(*pairs):
    return {"songs": [{"artist": a, "title": t, "claim": {}} for a, t in pairs]}


def test_duplicate_spellings_collapse_to_one():
    llm = FakeLLM(songs(("BTS", "Spring Day"), ("bts", "spring day"), ("IU", "Palette")))
    out = propose_songs(llm, topic(), set())
    assert [c.key for c in out] == [norm("BTS") + "|" + norm("Spring Day"), norm("IU") + "|" + norm("Palette")]
    assert out[0].artist == "BTS"


def test_avoid_keys_are_removed():
    llm = FakeLLM(songs(("BTS", "Spring Day"), ("IU", "Palette")))
    out = propose_songs(llm, topic(), {norm("BTS") + "|" + norm("Spring Day")})
    assert [c.title for c in out] == ["Palette"]


def assert_cap(out):
    from collections import Counter
    limit = max(1, len(out) // 3)
    assert all(v <= limit for v in Counter(norm(c.artist) for c in out).values())


def test_one_artist_is_capped_at_a_third():
    pairs = [("A", f"s{i}") for i in range(6)] + [(f"X{i}", "t") for i in range(3)]
    out = propose_songs(FakeLLM(songs(*pairs)), topic(), set())
    assert_cap(out)
    assert sum(c.artist == "A" for c in out) <= len(out) // 3
    kept_a = [c.title for c in out if c.artist == "A"]
    assert kept_a == [f"s{i}" for i in range(len(kept_a))]  # earliest songs stay


def test_cap_holds_after_n_truncation():
    pairs = [("A", f"s{i}") for i in range(8)] + [(f"X{i}", "t") for i in range(20)]
    out = propose_songs(FakeLLM(songs(*pairs)), topic(), set(), n=9)
    assert len(out) <= 9
    assert_cap(out)


def test_same_artist_pair_returns_one():
    out = propose_songs(FakeLLM(songs(("A", "s1"), ("A", "s2"))), topic(), set())
    assert [c.title for c in out] == ["s1"]


def test_punctuation_only_names_dropped_and_claims_not_shared():
    out = propose_songs(FakeLLM(songs(("!!", "x"), ("A", "..."), ("A", "s"), ("B", "t"))), topic(), set())
    assert [c.artist for c in out] == ["A", "B"]
    out[0].claim["z"] = 1
    assert "z" not in out[1].claim


def test_format_error_propagates():
    with pytest.raises(LLMFormatError):
        propose_songs(FakeLLM(exc=LLMFormatError("x")), topic(), set())
    with pytest.raises(LLMUnavailable):
        propose_songs(FakeLLM(exc=LLMUnavailable("x")), topic(), set())


def test_prompt_contains_topic_title_and_no_video_request():
    llm = FakeLLM(songs(("IU", "Palette")))
    propose_songs(llm, topic(), set(), n=45)
    system, user, schema = llm.calls[0]
    assert "2015년 히트곡 퀴즈" in user and "45" in user
    assert "영상" in system and "링크" in system and "금지" in system
    assert "youtube" not in (system + user).lower()
    assert schema["required"] == ["songs"]


def test_claim_names_topic_fact_and_junk_dropped():
    data = {"songs": [{"artist": " ", "title": "x"}, {"artist": "IU", "title": ""}, "bad",
                      {"artist": "IU", "title": "Palette"}]}
    out = propose_songs(FakeLLM(data), topic(), set())
    assert out == [Candidate(artist="IU", title="Palette", key=norm("IU") + "|" + norm("Palette"),
                             claim={"release_year": 2015})]
    out = propose_songs(FakeLLM(songs(("IU", "Palette"))), topic("agency", "SM"), set())
    assert out[0].claim == {"agency": "SM"}
    out = propose_songs(FakeLLM(songs(("IU", "Palette"))), topic(None, "여름"), set())
    assert out[0].claim == {}


def test_n_limits_result():
    out = propose_songs(FakeLLM(songs(*[(f"A{i}", "t") for i in range(10)])), topic(), set(), n=4)
    assert len(out) == 4
