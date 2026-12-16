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


def _truthy_const(node) -> bool:
    return isinstance(node, ast.Constant) and bool(node.value)


def _has_truthy(node) -> bool:
    """값 위치의 참 상수가 있는가(딕셔너리 키 문자열은 값이 아니므로 제외)."""
    keys = {id(k) for n in ast.walk(node) if isinstance(n, ast.Dict) for k in n.keys if k is not None}
    return any(_truthy_const(n) and id(n) not in keys for n in ast.walk(node))


def _mentions(node, tainted) -> bool:
    return any(
        (isinstance(n, ast.Constant) and n.value == "auto_publish")
        or (isinstance(n, ast.Name) and (n.id == "auto_publish" or n.id in tainted))
        or (isinstance(n, ast.Attribute) and n.attr == "auto_publish")
        for n in ast.walk(node)
    ) or "auto_publish" in ast.unparse(node)


def find_switch_writes(source: str) -> list[str]:
    """auto_publish 에 참(truthy) 값을 쓸 수 있는 모든 구문을 찾아 '함수명:줄' 로 돌려준다."""
    tree = ast.parse(source)
    hits: list[str] = []

    def scope_walk(scope, name):
        body_nodes = []
        stack = list(ast.iter_child_nodes(scope))
        while stack:  # 이 스코프 안(중첩 함수 제외)의 노드
            n = stack.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scope_walk(n, n.name)
                continue
            body_nodes.append(n)
            stack.extend(ast.iter_child_nodes(n))
        tainted = set()
        for n in body_nodes:
            if isinstance(n, ast.Assign) and "auto_publish" in ast.unparse(n.value):
                tainted |= {t.id for t in n.targets if isinstance(t, ast.Name)}
        for n in body_nodes:
            flagged = False
            if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and n.value is not None and _truthy_const(n.value):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                for t in targets:
                    base = t
                    while isinstance(base, ast.Subscript):
                        if _mentions(base.value, tainted):
                            flagged = True
                        base = base.value
                    if isinstance(base, ast.Name) and base.id in tainted and isinstance(t, ast.Subscript):
                        flagged = True
                    if "auto_publish" in ast.unparse(t):
                        flagged = True
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and k.value == "auto_publish" and _has_truthy(v):
                        flagged = True
            if isinstance(n, ast.Call):
                for kw in n.keywords:
                    if kw.arg == "auto_publish" and _has_truthy(kw.value):
                        flagged = True
                if isinstance(n.func, ast.Attribute) and n.func.attr == "update" and _mentions(n.func.value, tainted):
                    flagged = True
            if flagged:
                hits.append(f"{name}:{n.lineno}")

    scope_walk(tree, "<module>")
    return hits


@pytest.mark.parametrize("src", [
    'cfg["auto_publish"]["k"] = True',
    'ap = cfg["auto_publish"]\nap[kind] = True',
    'def f(cfg, kind):\n    ap = cfg.setdefault("auto_publish", {})\n    ap[kind] = 1',
    'cfg["auto_publish"].update({"k": True})',
    'ap = cfg["auto_publish"]\nap.update(k=True)',
    'cfg = {"auto_publish": {"song_quiz": True}}',
    'cfg = dict(auto_publish={"song_quiz": True})',
    'cfg["auto_publish"]["k"] = "yes"',
    'cfg.setdefault("auto_publish", {})[kind] = True',
])
def test_checker_flags_evasion_forms(src):
    assert find_switch_writes(src), src


def test_checker_ignores_false_writes():
    assert find_switch_writes('cfg.setdefault("auto_publish", {})[kind] = False\nx = {"auto_publish": {"a": False}}') == []


def test_no_module_other_than_main_writes_true():
    root = Path(gen_main.__file__).resolve().parents[1]
    hits = []
    for py in sorted(root.rglob("*.py")):
        for h in find_switch_writes(py.read_text(encoding="utf-8")):
            hits.append(f"{py.relative_to(root).as_posix()}:{h.split(':')[0]}")
    assert len(hits) == 1, hits
    assert hits[0].startswith("generate/__main__.py:enable:") or hits[0].split(":")[0] == "generate/__main__.py"
    # 허용된 단 하나의 위치는 함수 enable 안이다.
    src = (root / "generate" / "__main__.py").read_text(encoding="utf-8")
    assert [h.split(":")[0] for h in find_switch_writes(src)] == ["enable"]


def test_disable_leaves_false_even_if_started_true(tmp_path):
    c = tmp_path / "c.json"
    c.write_text(json.dumps({"auto_publish": {"song_quiz": True}}), encoding="utf-8")
    disable(c, "song_quiz", "bad")
    assert load_config(c)["auto_publish"]["song_quiz"] is False


def test_none_and_int_mixed_values_do_not_crash():
    snap = [q(s=None, qid="1"), q(s=5, qid="2")]
    assert classify_outcome(entry(snap=snap), row(questions=[q(s=5, qid="a"), q(s=None, qid="b")])) == "as_is"
    assert classify_outcome(entry(snap=snap), row(questions=[q(s=5, qid="a"), q(s=7, qid="b")])) == "edited"
    mixed = [{"text": None, "isCorrect": True}, {"text": "x", "isCorrect": False}]
    assert classify_outcome(entry(snap=[q(opts=[])] ), row(questions=[dict(q(qid="z"), options=mixed)])) == "edited"


def test_empty_snapshot_is_pending():
    assert classify_outcome(entry(snap=[]), row()) == "pending"


def test_enable_and_status_tolerate_config_without_auto_publish(tmp_path, capsys):
    sp, cp = _setup(tmp_path, 20)
    cp.write_text("{}", encoding="utf-8")
    assert gen_main.status(sp, cp, NOW) == 0
    assert gen_main.enable("song_quiz", sp, cp, NOW) == 0
    assert load_config(cp)["auto_publish"]["song_quiz"] is True
