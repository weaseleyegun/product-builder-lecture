import pytest

from alias_pipeline.evidence.http import SourceUnavailable
from alias_pipeline.evidence.musicbrainz import fetch_release_year
from alias_pipeline.generate.evidence import check_song
from alias_pipeline.generate.templates import Topic


class FakeHttp:
    def __init__(self, data=None, exc=None):
        self.data, self.exc, self.calls = data, exc, []

    def get_json(self, source, url, params, headers=None, **kw):
        self.calls.append((source, url, params))
        if self.exc:
            raise self.exc
        return self.data


def topic(fact, value):
    return Topic(template="t", value=value, title="t", blurb="b", fact=fact,
                 share_score=0.0, verify_score=1.0, trend=None)


def row(**kw):
    base = {"artist": "TWICE", "title": "Cheer Up", "ok": True, "why": "", "video_id": "v", "dur": 200,
            "channel": "JYP Entertainment", "video_title": "x", "released": "2016-04-25"}
    base.update(kw)
    return base


def mb(*recs):
    return FakeHttp({"recordings": list(recs)})


NO_NET = FakeHttp(exc=AssertionError("no network expected"))


def test_release_year_confirmed_from_youtube():
    res, why = check_song(topic("release_year", "2016"), row(), NO_NET)
    assert res == "confirmed" and "youtube 2016" in why


def test_release_year_contradicted():
    assert check_song(topic("release_year", "2015"), row(), NO_NET)[0] == "contradicted"


def test_release_year_none_when_no_date_anywhere():
    assert check_song(topic("release_year", "2016"), row(released=None), mb())[0] == "none"


def test_release_year_falls_back_to_musicbrainz():
    http = mb({"score": 100, "first-release-date": "2016-04-25"})
    res, why = check_song(topic("release_year", "2016"), row(released=None), http)
    assert res == "confirmed" and "musicbrainz" in why


def test_malformed_released_falls_back_to_musicbrainz():
    http = mb({"score": 95, "first-release-date": "2014"})
    assert check_song(topic("release_year", "2014"), row(released="soon"), http)[0] == "confirmed"


def test_musicbrainz_outage_yields_none_not_confirmed():
    http = FakeHttp(exc=SourceUnavailable("musicbrainz", "HTTP 503"))
    assert check_song(topic("release_year", "2016"), row(released=None), http)[0] == "none"


def test_youtube_released_on_wins_over_musicbrainz():
    res, _ = check_song(topic("release_year", "2016"), row(released="2016-04-25"), NO_NET)
    assert res == "confirmed"
    assert check_song(topic("release_year", "2012"), row(released="2016-04-25"),
                      mb({"score": 100, "first-release-date": "2012"}))[0] == "contradicted"


def test_fetch_release_year_uses_first_high_score_recording():
    http = mb({"score": 50, "first-release-date": "1999"}, {"score": 92, "first-release-date": "2016-04-25"},
              {"score": 99, "first-release-date": "2001"})
    assert fetch_release_year("TWICE", "Cheer Up", http) == 2016
    assert http.calls[0][0] == "musicbrainz"


@pytest.mark.parametrize("data", [{}, {"recordings": [{"score": 99}]}, {"recordings": [{"score": 99, "first-release-date": "abc"}]},
                                  {"recordings": [{"score": 10, "first-release-date": "2016"}]}, []])
def test_fetch_release_year_none_for_missing_or_malformed(data):
    assert fetch_release_year("A", "b", FakeHttp(data)) is None


def test_agency_confirmed_contradicted_none():
    res, why = check_song(topic("agency", "JYP"), row(), NO_NET)
    assert res == "confirmed" and "JYP" in why
    assert check_song(topic("agency", "SM"), row(), NO_NET)[0] == "contradicted"
    assert check_song(topic("agency", "SM"), row(channel="Some Random Channel"), NO_NET)[0] == "none"
    assert check_song(topic("agency", "SM"), row(channel=None), NO_NET)[0] == "none"


def test_agency_joint_channel_name():
    assert check_song(topic("agency", "STARSHIP"), row(channel="STARSHIP 및 IVE"), NO_NET)[0] == "confirmed"


def test_generation_confirmed_contradicted_none():
    res, why = check_song(topic("generation", "3"), row(), NO_NET)
    assert res == "confirmed" and "debut 2015" in why
    assert check_song(topic("generation", "4"), row(), NO_NET)[0] == "contradicted"
    assert check_song(topic("generation", "3"), row(artist="Unknown Nobody"), NO_NET)[0] == "none"


def test_mood_topic_is_always_none():
    assert check_song(topic(None, "여름"), row(), NO_NET)[0] == "none"


def test_unknown_fact_is_none():
    assert check_song(topic("weather", "x"), row(), NO_NET)[0] == "none"
