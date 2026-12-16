from collections import Counter

import pytest

from alias_pipeline.generate.songlist import BATCHES, MAX_TOKENS, Candidate, propose_songs
from alias_pipeline.generate.templates import Topic
from alias_pipeline.llm.base import LLMFormatError, LLMUnavailable
from alias_pipeline.models import CallMetrics
from alias_pipeline.text import norm


class FakeLLM:
    """data: 매 호출 같은 답. replies: 호출마다 차례로 쓰는 답(예외면 던진다)."""
    name = "fake"

    def __init__(self, data=None, exc=None, replies=None):
        self.data, self.exc, self.replies, self.calls = data, exc, list(replies or []), []

    def chat_json(self, system, user, schema=None, max_tokens=None):
        self.calls.append((system, user, schema, max_tokens))
        if self.exc:
            raise self.exc
        if self.replies:
            r = self.replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return r, CallMetrics(model="fake", latency_s=0.0)
        return self.data, CallMetrics(model="fake", latency_s=0.0)


def topic(fact="release_year", value="2015", title="2015년 히트곡 퀴즈"):
    return Topic(template="year_hits", value=value, title=title, blurb="b", fact=fact,
                 share_score=1.0, verify_score=1.0, trend=None)


def songs(*pairs):
    return {"songs": [{"artist": a, "title": t} for a, t in pairs]}


def key(a, t):
    return norm(a) + "|" + norm(t)


def test_duplicate_spellings_collapse_to_one():
    llm = FakeLLM(songs(("BTS", "Spring Day"), ("bts", "spring day"), ("IU", "Palette")))
    out = propose_songs(llm, topic(), set())
    assert [c.key for c in out] == [key("BTS", "Spring Day"), key("IU", "Palette")]
    assert out[0].artist == "BTS"


def test_avoid_keys_are_removed():
    llm = FakeLLM(songs(("BTS", "Spring Day"), ("IU", "Palette")))
    out = propose_songs(llm, topic(), {key("BTS", "Spring Day")})
    assert [c.title for c in out] == ["Palette"]


def per_artist(out):
    return Counter(norm(c.artist) for c in out)


def test_cap_is_fixed_at_a_third_of_n_and_never_recomputed():
    # 리뷰에서 잰 세 경우(n=45, 상한 15). 예전 코드는 1곡, 2곡, 15곡만 남겼다.
    ten_a = [("A", f"a{i}") for i in range(10)]
    assert len(propose_songs(FakeLLM(songs(*ten_a)), topic(), set())) == 10
    a30_b15 = [("A", f"a{i}") for i in range(30)] + [("B", f"b{i}") for i in range(15)]
    out = propose_songs(FakeLLM(songs(*a30_b15)), topic(), set())
    assert per_artist(out) == {"a": 15, "b": 15}
    a20_b20_c5 = [("A", f"a{i}") for i in range(20)] + [("B", f"b{i}") for i in range(20)] + [("C", f"c{i}") for i in range(5)]
    out = propose_songs(FakeLLM(songs(*a20_b20_c5)), topic(), set())
    assert per_artist(out) == {"a": 15, "b": 15, "c": 5}


def test_cap_keeps_the_earliest_songs_of_an_artist():
    pairs = [("A", f"s{i}") for i in range(20)] + [(f"X{i}", "t") for i in range(3)]
    out = propose_songs(FakeLLM(songs(*pairs)), topic(), set())
    assert [c.title for c in out if c.artist == "A"] == [f"s{i}" for i in range(15)]
    assert len(out) == 18


def test_cap_with_small_n_and_truncation():
    pairs = [("A", f"s{i}") for i in range(8)] + [(f"X{i}", "t") for i in range(20)]
    out = propose_songs(FakeLLM(songs(*pairs)), topic(), set(), n=9)
    assert len(out) == 9 and per_artist(out)["a"] == 3   # 9 // 3
    assert propose_songs(FakeLLM(songs(("A", "s1"), ("A", "s2"))), topic(), set(), n=3)[0].title == "s1"
    assert len(propose_songs(FakeLLM(songs(("A", "s1"), ("A", "s2"))), topic(), set())) == 2


def test_punctuation_only_names_dropped_and_claims_not_shared():
    out = propose_songs(FakeLLM(songs(("!!", "x"), ("A", "..."), ("A", "s"), ("B", "t"))), topic(), set())
    assert [c.artist for c in out] == ["A", "B"]
    out[0].claim["z"] = 1
    assert "z" not in out[1].claim


def test_format_error_propagates_when_no_batch_succeeded():
    with pytest.raises(LLMFormatError):
        propose_songs(FakeLLM(exc=LLMFormatError("x")), topic(), set())
    with pytest.raises(LLMUnavailable):
        propose_songs(FakeLLM(exc=LLMUnavailable("x")), topic(), set())


def test_prompt_asks_for_known_songs_without_claim_or_python_repr():
    llm = FakeLLM(songs(("IU", "Palette")))
    propose_songs(llm, topic(), set(), n=45)
    system, user, schema, max_tokens = llm.calls[0]
    assert "2015년 히트곡 퀴즈" in user and "15" in user
    assert "2015년에 발매된" in user           # 주제 사실을 문장으로 말한다
    assert "{'" not in user and "claim" not in (system + user)
    assert "영상" in system and "링크" in system and "금지" in system and "예:" in system
    assert "youtube" not in (system + user).lower()
    assert schema["required"] == ["songs"]
    items = schema["properties"]["songs"]
    assert items["minItems"] == 1
    assert set(items["items"]["properties"]) == {"artist", "title"} and items["items"]["required"] == ["artist", "title"]
    assert max_tokens == MAX_TOKENS and MAX_TOKENS >= 1024


def test_claim_comes_from_topic_fact_and_junk_dropped():
    data = {"songs": [{"artist": " ", "title": "x"}, {"artist": "IU", "title": ""}, "bad",
                      {"artist": "IU", "title": "Palette", "claim": {"release_year": 1999}}]}
    out = propose_songs(FakeLLM(data), topic(), set())
    assert out == [Candidate(artist="IU", title="Palette", key=key("IU", "Palette"), claim={"release_year": 2015})]
    assert propose_songs(FakeLLM(songs(("IU", "Palette"))), topic("agency", "SM"), set())[0].claim == {"agency": "SM"}
    assert propose_songs(FakeLLM(songs(("IU", "Palette"))), topic(None, "여름"), set())[0].claim == {}


def test_n_limits_result():
    out = propose_songs(FakeLLM(songs(*[(f"A{i}", "t") for i in range(10)])), topic(), set(), n=4)
    assert len(out) == 4


def batch(start, n=15):
    return songs(*[(f"가수{i:02d}", f"곡{i:02d}") for i in range(start, start + n)])


def test_three_batches_of_fifteen_with_already_received_songs_listed():
    llm = FakeLLM(replies=[batch(0), batch(15), batch(30)])
    stats = {}
    out = propose_songs(llm, topic(), {key("다른", "곡")}, n=45, stats=stats)
    assert len(llm.calls) == BATCHES == 3 and len(out) == 45
    assert "이미 받은 곡" not in llm.calls[0][1]
    second = llm.calls[1][1]
    assert "이미 받은 곡" in second and "가수00 - 곡00" in second and "가수14 - 곡14" in second
    assert "가수15" not in second
    assert all(c[3] == MAX_TOKENS for c in llm.calls)
    assert (stats["raw"], stats["after_dedupe"]) == (45, 45) and len(stats["responses"]) == 3


def test_prompt_list_is_capped_but_filtering_is_by_key():
    llm = FakeLLM(replies=[batch(0, 60), batch(0, 60)])
    out = propose_songs(llm, topic(fact=None), set(), n=200)
    second = llm.calls[1][1]
    assert second.count("\n- ") <= 50
    assert len(out) == 60          # 두 번째 묶음은 모두 이미 받은 곡 → 새 곡이 없으면 멈춘다
    assert len(llm.calls) == 2


def test_stops_when_enough_songs_or_a_batch_brings_nothing_new():
    llm = FakeLLM(replies=[batch(0, 45)])
    assert len(propose_songs(llm, topic(), set(), n=45)) == 45 and len(llm.calls) == 1
    llm = FakeLLM(replies=[batch(0), batch(0), batch(30)])
    assert len(propose_songs(llm, topic(), set(), n=45)) == 15 and len(llm.calls) == 2


def test_format_error_in_a_later_batch_keeps_earlier_songs():
    llm = FakeLLM(replies=[batch(0), LLMFormatError("cut off"), batch(30)])
    stats = {}
    out = propose_songs(llm, topic(), set(), n=45, stats=stats)
    assert [c.title for c in out] == [f"곡{i:02d}" for i in range(15)]
    assert len(llm.calls) == 2 and stats["raw"] == 15 and "cut off" in stats["format_error"]
    with pytest.raises(LLMUnavailable):
        propose_songs(FakeLLM(replies=[batch(0), LLMUnavailable("down")]), topic(), set())


def test_stats_count_raw_dedupe_and_cap_separately():
    data = songs(*[("A", f"a{i}") for i in range(20)], ("A", "a0"), ("B", "b"), ("!!", "x"))
    stats = {}
    out = propose_songs(FakeLLM(replies=[data, {"songs": []}]), topic(), set(), stats=stats)
    assert stats["raw"] == 23 + 0 and stats["after_dedupe"] == 21 and len(out) == 16
    assert stats["responses"][0] == data
