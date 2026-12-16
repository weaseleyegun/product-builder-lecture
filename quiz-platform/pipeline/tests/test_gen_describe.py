import pytest

from alias_pipeline.generate.describe import check_description, write_description, write_description_ex
from alias_pipeline.generate.templates import Topic
from alias_pipeline.llm.base import LLMFormatError, LLMUnavailable
from alias_pipeline.models import CallMetrics

M = CallMetrics(model="fake", latency_s=0.0)
SONGS = ["Hype Boy", "Ditto", "Love Dive"]
ARTISTS = ["NewJeans", "NewJeans", "IVE", "aespa", "BTS"]


def topic(value="2015", title="2015년 K-POP 히트곡 노래 맞히기", blurb="2015년에 발매된 K-POP 히트곡을 얼마나 기억하나요?"):
    return Topic(template="year_hits", value=value, title=title, blurb=blurb, fact="release_year",
                 share_score=1.0, verify_score=1.0, trend=None)


class FakeLLM:
    name = "fake"

    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, 0

    def chat_json(self, system, user, schema=None):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.result, M


def good_text(extra=""):
    return ("이 퀴즈는 짧은 구간만 듣고 노래 제목을 맞히는 게임이에요. 익숙한 멜로디가 나오면 바로 떠올려 보고, "
            "헷갈리는 곡은 힌트를 곰곰이 되짚어 보세요. 친구들과 함께 풀면서 누가 더 많이 기억하는지 겨뤄 보는 것도 좋아요. "
            "가볍게 시작해서 끝까지 도전해 보세요. 좋아하는 노래가 나오면 더 반갑고, 처음 듣는 노래도 새롭게 알게 될 거예요. 얼마나 맞힐 수 있을지 궁금하지 않나요? "
            "문제마다 몇 초만 재생되니 집중해서 들어 보세요. 다 풀고 나면 틀린 문제의 정답도 확인할 수 있어요. "
            "친구에게 결과를 보여 주고 같은 라운드에 도전해 보라고 권해 보는 것도 재미있을 거예요." + extra)


def test_unknown_number_is_rejected():
    assert any("99" in p for p in check_description(good_text(" 99곡이에요."), {"2015", "3"}))


def test_superlative_is_rejected():
    for w in ["1위", "최초", "역대", "밀리언", "수상", "차트", "최고", "최다", "신기록", "대상"]:
        assert check_description(good_text(f" {w}"), set()), w


def test_url_and_length_are_rejected():
    assert check_description(good_text(" www.example.com"), set())
    assert check_description(good_text(" http://a.b"), set())
    assert check_description("짧아요.", set())
    assert check_description("가" * 299, set())        # Worker 하한(300자) 미만은 assemble 에서 떨어진다
    assert check_description("가" * 1201, set())
    assert check_description("가" * 300, set()) == []
    assert check_description("가" * 1200, set()) == []


def test_length_limits_match_the_worker_validator():
    import re
    from pathlib import Path
    from alias_pipeline.generate import describe
    js = (Path(__file__).resolve().parents[2] / "src" / "quality" / "constants.js").read_text(encoding="utf-8")
    lo, hi = map(int, re.search(r"description:\s*\[(\d+),\s*(\d+)\]", js).groups())
    assert (describe.MIN_LEN, describe.MAX_LEN) == (lo, hi) == (300, 1200)


def test_topic_value_and_song_count_are_allowed():
    text = good_text(" 2015년 노래 3곡이 나와요.")
    llm = FakeLLM({"description": text})
    assert write_description(llm, topic(), SONGS, ARTISTS) == text.strip()


def test_numbers_in_song_and_artist_names_are_allowed():
    text = good_text(" 2NE1 그리고 24/7 같은 곡도 있어요.")
    llm = FakeLLM({"description": text})
    assert write_description(llm, topic(), ["24/7"], ["2NE1"]) == text.strip()


def test_bad_llm_text_falls_back_to_template():
    llm = FakeLLM({"description": good_text(" 역대 1위 곡이에요.")})
    out = write_description(llm, topic(), SONGS, ARTISTS)
    assert out.startswith("2015년에 발매된") and "3곡" in out


@pytest.mark.parametrize("llm", [
    None,
    FakeLLM(exc=LLMFormatError("x")),
    FakeLLM(exc=LLMUnavailable("x")),
    FakeLLM({"other": "x"}),
    FakeLLM({"description": 5}),
])
def test_llm_failure_falls_back_to_template(llm):
    out = write_description(llm, topic(), SONGS, ARTISTS)
    assert out.startswith(topic().blurb)


def test_fallback_mentions_song_count():
    out = write_description(None, topic(), SONGS, ARTISTS)
    assert "3곡" in out
    assert "NewJeans, IVE, aespa 등" in out and "BTS" not in out


def test_template_passes_the_checker_for_numbers_and_superlatives():
    t = topic()
    out = write_description(None, t, SONGS, ARTISTS)
    allowed = {"2015", "3"}
    problems = [p for p in check_description(out, allowed) if "길이" not in p]
    assert problems == []


def test_write_description_ex_reports_whether_llm_text_was_used():
    text = good_text()
    assert write_description_ex(FakeLLM({"description": text}), topic(), SONGS, ARTISTS) == (text.strip(), True)
    out, used = write_description_ex(FakeLLM({"description": good_text(" 역대 1위 곡이에요.")}), topic(), SONGS, ARTISTS)
    assert used is False and out.startswith(topic().blurb)
    assert write_description_ex(None, topic(), SONGS, ARTISTS)[1] is False
    assert write_description_ex(FakeLLM(exc=LLMUnavailable("x")), topic(), SONGS, ARTISTS)[1] is False
