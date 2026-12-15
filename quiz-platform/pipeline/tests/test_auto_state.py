import json

from alias_pipeline.auto.state import load_state, mark_done, save_state, seed_from_runs, select_new
from alias_pipeline.models import EnrichResult, QuestionRef, Song


def s(key, *qids):
    return Song(key=key, artist="A", title=key, priority=1, questions=[QuestionRef(id=q, quiz_id="z") for q in qids])


def test_select_new_picks_unknown_and_grown_songs():
    state = {"same": ["q1"], "grown": ["q2"], "shrunk": ["q3", "q4"]}
    targets = [s("same", "q1"), s("new", "q9"), s("grown", "q2", "q5"), s("shrunk", "q3")]
    assert [x.key for x in select_new(targets, state, 300)] == ["new", "grown"]


def test_select_new_respects_max_songs():
    targets = [s(f"k{i}", f"q{i}") for i in range(5)]
    assert [x.key for x in select_new(targets, {}, 2)] == ["k0", "k1"]


def test_mark_done_skips_errored_results():
    ok = EnrichResult(song=s("a", "q1", "q2"), model="m")
    bad = EnrichResult(song=s("b", "q3"), model="m", error="boom")
    state = mark_done({"a": ["q0"]}, [ok, bad])
    assert state == {"a": ["q0", "q1", "q2"]}


def test_seed_from_runs_reads_results(tmp_path):
    run = tmp_path / "kall"
    run.mkdir()
    lines = [EnrichResult(song=s("a", "q1"), model="m"), EnrichResult(song=s("b", "q2"), model="m", error="x")]
    (run / "results.jsonl").write_text("\n".join(r.model_dump_json() for r in lines) + "\n", encoding="utf-8")
    assert seed_from_runs([run, tmp_path / "missing"]) == {"a": ["q1"]}


def test_save_then_load_roundtrip(tmp_path):
    p = tmp_path / "auto" / "state.json"
    assert load_state(p) == {}
    save_state(p, {"k": ["q2", "q1"]})
    assert load_state(p) == {"k": ["q1", "q2"]}
    assert json.loads(p.read_text(encoding="utf-8")) == {"k": ["q1", "q2"]}


def test_select_new_skips_songs_that_failed_too_often():
    from alias_pipeline.auto.state import MAX_FAILS
    targets = [Song(key=k, artist="a", title=k, priority=1, questions=[QuestionRef(id="q", quiz_id="z")]) for k in ("bad", "ok")]
    assert [x.key for x in select_new(targets, {}, 300, {"bad": MAX_FAILS})] == ["ok"]
    assert [x.key for x in select_new(targets, {}, 300, {"bad": MAX_FAILS - 1})] == ["bad", "ok"]


def test_bump_fails_counts_errors_and_clears_successes():
    from alias_pipeline.auto.state import bump_fails
    q = [QuestionRef(id="q", quiz_id="z")]
    bad = EnrichResult(song=Song(key="bad", artist="a", title="b", priority=1, questions=q), model="m", error="json")
    ok = EnrichResult(song=Song(key="ok", artist="a", title="o", priority=1, questions=q), model="m")
    assert bump_fails({"bad": 1, "ok": 2, "other": 1}, [bad, ok]) == {"bad": 2, "other": 1}
