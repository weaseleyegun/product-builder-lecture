import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from alias_pipeline.generate import __main__ as gen_main
from alias_pipeline.generate.state import (
    GenEntry, GenState, classify_outcome, disable, load_config, load_state, pending_count, save_state, streak,
)

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def q(vid="v1", s=5, e=20, ans="곡1", opts=None, qid="q1"):
    opts = opts if opts is not None else [("곡1", True), ("곡2", False), ("곡3", False), ("곡4", False)]
    return {"id": qid, "video_id": vid, "start_time": s, "end_time": e, "answer": ans,
            "options": [{"id": "ABCD"[i], "text": t, "isCorrect": c} for i, (t, c) in enumerate(opts)]}


def entry(qid="a", ok=True, days_ago=1, outcome="pending", snap=None):
    return GenEntry(quiz_id=qid, title="t", created_at=(NOW - timedelta(days=days_ago)).isoformat(),
                    machine_ok=ok, machine_why=[], auto_published=False,
                    snapshot=snap if snap is not None else [q()], song_keys=[], outcome=outcome)


def row(status="published", found=True, questions=None):
    return {"id": "a", "found": found, "status": status, "hidden_reason": None,
            "questions": questions if questions is not None else [q(qid="zz")]}


def test_start_time_change_is_edited():
    assert classify_outcome(entry(), row(questions=[q(s=6, qid="zz")])) == "edited"


def test_alias_only_change_is_as_is():
    changed = q(qid="zz")
    changed["aliases"] = ["별칭"]
    for o in changed["options"]:
        o["aliases"] = ["x"]
    assert classify_outcome(entry(), row(questions=[changed])) == "as_is"


def test_title_only_change_is_as_is():
    r = row()
    r["title"] = "다른 제목"
    r["description"] = "새 설명"
    assert classify_outcome(entry(), r) == "as_is"


def test_question_count_and_option_changes_are_edited():
    assert classify_outcome(entry(), row(questions=[q(qid="1"), q(qid="2")])) == "edited"
    assert classify_outcome(entry(), row(questions=[])) == "edited"
    assert classify_outcome(entry(), row(questions=[q(qid="z", opts=[("곡1", True), ("곡2", False), ("곡3", False), ("새", False)])])) == "edited"
    assert classify_outcome(entry(), row(questions=[q(qid="z", opts=[("곡1", False), ("곡2", True), ("곡3", False), ("곡4", False)])])) == "edited"


def test_option_and_question_order_do_not_matter():
    snap = [q(vid="a", qid="1"), q(vid="b", qid="2", opts=[("x", True), ("y", False)])]
    cur = [q(vid="b", qid="9", opts=[("y", False), ("x", True)]), q(vid="a", qid="8", opts=[("곡4", False), ("곡1", True), ("곡3", False), ("곡2", False)])]
    assert classify_outcome(entry(snap=snap), row(questions=cur)) == "as_is"


def test_hidden_or_missing_is_rejected():
    assert classify_outcome(entry(), row(status="hidden")) == "rejected"
    assert classify_outcome(entry(), {"id": "a", "found": False}) == "rejected"
    assert classify_outcome(entry(), row(status="draft")) == "pending"


def test_streak_counts_as_is_and_resets_on_edit():
    s = GenState(entries=[entry("a", days_ago=9, outcome="as_is"), entry("b", days_ago=8, outcome="as_is"),
                          entry("c", days_ago=7, outcome="edited"), entry("d", days_ago=6, outcome="as_is"),
                          entry("e", days_ago=5, outcome="as_is"), entry("f", days_ago=4, outcome="as_is")])
    assert streak(s, "song_quiz", NOW) == 3
    s.entries.append(entry("g", days_ago=3, outcome="rejected"))
    assert streak(s, "song_quiz", NOW) == 0


def test_not_ok_entries_do_not_affect_streak():
    s = GenState(entries=[entry("a", days_ago=5, outcome="as_is"), entry("b", ok=False, days_ago=4, outcome="rejected"),
                          entry("c", ok=False, days_ago=3, outcome="edited"), entry("d", days_ago=2, outcome="as_is")])
    assert streak(s, "song_quiz", NOW) == 2


def test_pending_over_14_days_is_skipped():
    s = GenState(entries=[entry("a", days_ago=30, outcome="as_is"), entry("b", days_ago=20, outcome="pending"),
                          entry("c", days_ago=2, outcome="pending"), entry("d", days_ago=1, outcome="as_is")])
    assert streak(s, "song_quiz", NOW) == 2
    assert pending_count(s, "song_quiz") == 2


def test_streak_ignores_other_kinds_and_order_by_created_at():
    other = entry("x", outcome="edited")
    other.kind = "other"
    s = GenState(entries=[entry("b", days_ago=1, outcome="as_is"), other, entry("a", days_ago=2, outcome="as_is")])
    assert streak(s, "song_quiz", NOW) == 2


def test_state_roundtrip_and_config(tmp_path):
    p = tmp_path / "s.json"
    save_state(p, GenState(entries=[entry()]))
    assert load_state(p).entries[0].quiz_id == "a"
    assert load_state(tmp_path / "none.json").entries == []
    c = tmp_path / "c.json"
    assert load_config(c) == {"auto_publish": {"song_quiz": False}}
    disable(c, "song_quiz", "bad")
    cfg = load_config(c)
    assert cfg["auto_publish"]["song_quiz"] is False and cfg["disabled_log"][0]["reason"] == "bad"


def _setup(tmp_path, n):
    sp, cp = tmp_path / "s.json", tmp_path / "c.json"
    save_state(sp, GenState(entries=[entry(str(i), days_ago=100 - i, outcome="as_is") for i in range(n)]))
    return sp, cp


def test_enable_refuses_below_20(tmp_path, capsys):
    sp, cp = _setup(tmp_path, 19)
    assert gen_main.enable("song_quiz", sp, cp, NOW) == 1
    assert "19" in capsys.readouterr().out
    assert load_config(cp)["auto_publish"]["song_quiz"] is False


def test_enable_writes_switch_at_20(tmp_path, capsys):
    sp, cp = _setup(tmp_path, 20)
    assert gen_main.enable("song_quiz", sp, cp, NOW) == 0
    assert "20" in capsys.readouterr().out
    assert load_config(cp)["auto_publish"]["song_quiz"] is True


def _writes_true(tree):
    for node in ast.walk(tree):
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        if isinstance(value, ast.Constant) and value.value is True:
            for t in targets:
                if "auto_publish" in ast.unparse(t):
                    yield node


def test_no_module_other_than_main_writes_true():
    root = Path(gen_main.__file__).resolve().parents[1]
    hits = []
    for py in sorted(root.rglob("*.py")):
        for node in _writes_true(ast.parse(py.read_text(encoding="utf-8"))):
            hits.append(py.relative_to(root).as_posix())
    assert hits == ["generate/__main__.py"]
