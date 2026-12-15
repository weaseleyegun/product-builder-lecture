import json

from alias_pipeline.auto.review import (LowRow, dryrun_added, low_candidates, other_titles_from, prefilter_reason,
                                        write_review)
from alias_pipeline.models import EnrichResult, QuestionRef, Song, ValidatedAlias


def row(text, artist="아이브", title="Either Way", key="아이브|eitherway", warnings=()):
    return LowRow(key=key, artist=artist, title=title, text=text, warnings=list(warnings), yt_hits=2, questions=1)


def res(artist, title, *aliases, qid="q1"):
    key = f"{artist}|{title}".lower().replace(" ", "")
    return EnrichResult(song=Song(key=key, artist=artist, title=title, priority=2, questions=[QuestionRef(id=qid, quiz_id="z")]),
                        model="m", aliases=[ValidatedAlias(text=t, grade=g, sources=["youtube_ko"], yt_hits=2) for t, g in aliases])


# 2026-12-15 수작업 검토에서 나온 실제 사례
def test_prefilter_matches_manual_review_cases():
    others = {"스트레이키즈": {"소리꾼": "스트레이키즈|thunderous"}}
    assert prefilter_reason(row("IVE 아이브 'Payback' MV", artist="IVE", title="Payback"), {}) == "fragment"
    assert prefilter_reason(row("레드벨벳 'Feel My Rhythm' MV", artist="레드벨벳", title="Feel My Rhythm", warnings=["meta_text"]), {}) == "meta"
    assert prefilter_reason(row("소리꾼", artist="스트레이키즈", title="Hellevator", key="스트레이키즈|hellevator"), others) == "other_song"
    assert prefilter_reason(row("에픽하이 – Fan", artist="에픽하이", title="Fan"), {}) == "fragment"
    assert prefilter_reason(row("아이브 Either Way"), {}) == "has_artist"
    assert prefilter_reason(row("Either Way 이더웨이", artist="X"), {}) == "has_title"
    assert prefilter_reason(row("가나다라마바사아자차카타파하가나"), {}) == "too_long"
    assert prefilter_reason(row("봄날", artist="방탄소년단", title="Spring Day"), {}) is None
    assert prefilter_reason(row("퀸카", artist="(여자)아이들", title="Queencard"), {}) is None


def test_other_song_ignores_same_song():
    others = {"스트레이키즈": {"소리꾼": "스트레이키즈|thunderous"}}
    assert prefilter_reason(row("소리꾼", artist="스트레이키즈", title="Thunderous", key="스트레이키즈|thunderous"), others) is None


def test_low_candidates_keeps_only_clean_low_aliases():
    results = [res("방탄소년단", "Spring Day", ("봄날", "LOW"), ("방탄소년단 Spring Day", "LOW"), ("스프링데이", "HIGH"))]
    rows = low_candidates(results, other_titles_from(results))
    assert [r.text for r in rows] == ["봄날"]


def test_other_titles_include_titles_and_high_aliases():
    t = other_titles_from([res("스트레이키즈", "Thunderous", ("소리꾼", "HIGH"), ("천둥", "LOW"))])
    assert t == {"스트레이키즈": {"thunderous": "스트레이키즈|thunderous", "소리꾼": "스트레이키즈|thunderous"}}


def test_dryrun_added_maps_questions_back_to_songs():
    results = [res("방탄소년단", "Spring Day", ("봄날", "LOW"), qid="q7")]
    report = {"items": [{"question_id": "q7", "kind": "aliases", "status": "dry_run_ok", "added": ["봄날"]},
                        {"question_id": "q8", "kind": "aliases", "status": "dry_run_ok", "added": ["다른곡"]}]}
    assert dryrun_added(report, results) == {("방탄소년단|springday", "봄날")}


def test_write_review_writes_only_dryrun_new(tmp_path):
    rows = [row("봄날", artist="방탄소년단", title="Spring Day", key="방탄소년단|springday"),
            row("스프링", artist="방탄소년단", title="Spring Day", key="방탄소년단|springday")]
    n = write_review(rows, {("방탄소년단|springday", "봄날")}, tmp_path)
    assert n == 1
    assert "봄날" in (tmp_path / "review.md").read_text(encoding="utf-8")
    assert "스프링" not in (tmp_path / "review.md").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "approve.template.json").read_text(encoding="utf-8")) == [
        {"song_key": "방탄소년단|springday", "alias": "봄날", "approve": False}]


def test_other_titles_include_catalog_songs_outside_the_batch():
    catalog = [Song(key="스트레이키즈|천둥", artist="스트레이키즈", title="천둥", priority=2, questions=[])]
    t = other_titles_from([res("스트레이키즈", "Thunderous", ("천둥", "LOW"))], catalog)
    assert t["스트레이키즈"]["천둥"] == "스트레이키즈|천둥"
    assert low_candidates([res("스트레이키즈", "Thunderous", ("천둥", "LOW"))], t) == []
