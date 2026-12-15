from datetime import datetime, timedelta
from pathlib import Path

import pytest

from alias_pipeline.auto.audit import (
    AuditOutcome, VideoQ, apply_audit, judge, load_audit_state, load_videos,
    save_audit_state, select_audit, write_audit_files,
)
from alias_pipeline.llm.base import LLMFormatError, LLMUnavailable
from alias_pipeline.models import CallMetrics

NOW = datetime(2026, 12, 15, 4, 0, 0)


class FakeLLM:
    name = "fake"

    def __init__(self, reply=None, exc=None):
        self.reply, self.exc, self.calls = reply, exc, 0

    def chat_json(self, system, user, schema=None):
        self.calls += 1
        if self.exc:
            raise self.exc
        return {"same_song": self.reply, "reason": "r"}, CallMetrics(model="fake", latency_s=0.0)


def vq(i, answer="정답", video="v"):
    return VideoQ(question_id=f"q{i}", quiz_id="z", quiz_title="퀴즈", video_id=f"{video}{i}", answer=answer)


def rec(q, days_ago=1, verdict="ok", **kw):
    d = {"video_id": q.video_id, "answer": q.answer, "checked_at": (NOW - timedelta(days=days_ago)).isoformat(),
         "verdict": verdict, "why": "", "video_title": "t", "channel": "c"}
    d.update(kw)
    return d


def mrow(q, status, vt="영상", ch="채널"):
    return {"question_id": q.question_id, "status": status, "why": "w", "video_title": vt, "channel": ch}


def test_select_audit_prefers_new_and_changed_then_oldest():
    q1, q2, q3, q4 = vq(1), vq(2), vq(3), vq(4)
    state = {"q1": rec(q1, 40), "q2": rec(q2, 1), "q3": rec(q3, 1, answer="옛 정답")}
    assert [q.question_id for q in select_audit([q1, q2, q3, q4], state, NOW, max_audit=3)] == ["q3", "q4", "q1"]


def test_judge_maps_llm_answers():
    q = vq(1)
    assert judge(FakeLLM("yes"), q, "t", "c")[0] == "llm_cleared"
    assert judge(FakeLLM("no"), q, "t", "c")[0] == "different"
    assert judge(FakeLLM("unsure"), q, "t", "c")[0] == "unsure"
    assert judge(FakeLLM(exc=LLMFormatError("x")), q, "t", "c")[0] == "unsure"
    with pytest.raises(LLMUnavailable):
        judge(FakeLLM(exc=LLMUnavailable("x")), q, "t", "c")


def test_apply_audit_holds_mismatches_when_ollama_is_down():
    a, b, c = vq(1), vq(2), vq(3)
    mech = [mrow(a, "mismatch"), mrow(b, "ok"), mrow(c, "mismatch")]
    state, out = apply_audit([a, b, c], mech, {}, FakeLLM(exc=LLMUnavailable("x")), NOW)
    assert out.held == 2 and out.audited == 1 and list(state) == ["q2"]


def test_apply_audit_skip_is_not_recorded():
    a = vq(1)
    state, out = apply_audit([a], [mrow(a, "skip", "", "")], {}, FakeLLM("yes"), NOW)
    assert state == {} and out.audited == 0


def test_known_suspect_is_not_new_again():
    a = vq(1)
    prev = {"q1": rec(a, 1, verdict="different")}
    state, out = apply_audit([a], [mrow(a, "mismatch")], prev, FakeLLM("no"), NOW)
    assert state["q1"]["verdict"] == "different" and out.new_suspects == []


def test_new_suspect_dead_and_cleared_counts():
    a, b, c = vq(1), vq(2), vq(3)
    llm = FakeLLM("yes")
    state, out = apply_audit([a, b, c], [mrow(a, "dead", "", ""), mrow(b, "mismatch"), mrow(c, "ok")], {}, llm, NOW)
    assert out.dead == 1 and out.llm_cleared == 1 and out.llm_calls == 1 and out.audited == 3
    assert [r["question_id"] for r in out.new_suspects] == ["q1"]
    assert state["q1"]["checked_at"] == NOW.isoformat()


def test_fixed_answer_leaves_open_list(tmp_path):
    a = vq(1, answer="고친정답")
    b = vq(2, answer="아직의심")
    prev = {"q1": rec(a, 1, verdict="different", answer="옛오답"), "q2": rec(b, 1, verdict="different")}
    state, out = apply_audit([a, b], [mrow(a, "ok")], prev, FakeLLM("yes"), NOW)
    assert state["q1"]["verdict"] == "ok"
    write_audit_files(tmp_path / "o", tmp_path / "auto", state, out, [a, b])
    opened = (tmp_path / "auto" / "audit-open.md").read_text(encoding="utf-8")
    assert "아직의심" in opened and "watch?v=v2" in opened  # 여전히 열린 의심은 보인다
    assert "고친정답" not in opened and "옛오답" not in opened and "watch?v=v1" not in opened


def test_write_audit_files_lists_new_and_open(tmp_path):
    a, b = vq(1, answer="유일한정답"), vq(2, answer="묵은의심")
    prev = {"q2": rec(b, 5, verdict="unsure")}
    state, out = apply_audit([a, b], [mrow(a, "mismatch"), mrow(b, "mismatch")], prev, FakeLLM("no"), NOW)
    write_audit_files(tmp_path / "o", tmp_path / "auto", state, out, [a, b])
    assert (tmp_path / "o" / "audit.json").exists()
    assert "유일한정답" in (tmp_path / "o" / "audit.md").read_text(encoding="utf-8")
    assert "묵은의심" not in (tmp_path / "o" / "audit.md").read_text(encoding="utf-8")
    opened = (tmp_path / "auto" / "audit-open.md").read_text(encoding="utf-8")
    assert "유일한정답" in opened and "묵은의심" in opened and "watch?v=v1" in opened


def test_load_videos_and_state_roundtrip(tmp_path):
    p = tmp_path / "t.json"
    p.write_text("{}", encoding="utf-8")
    assert load_videos(p) == []
    p.write_text('{"videos":[{"question_id":"q","quiz_id":"z","quiz_title":"t","video_id":"v","answer":"a"}]}', encoding="utf-8")
    assert load_videos(p)[0].video_id == "v"
    assert load_audit_state(tmp_path / "none.json") == {}
    save_audit_state(tmp_path / "s.json", {"q": {"verdict": "ok"}})
    assert load_audit_state(tmp_path / "s.json") == {"q": {"verdict": "ok"}}


class SweepDeps:
    def __init__(self, tmp, n):
        self.tmp, self.n = tmp, n

    def now(self):
        return NOW

    def export_targets(self):
        import json
        p = self.tmp / "targets.json"
        p.write_text(json.dumps({"songs": [], "known_titles": {}, "videos": [vq(i).model_dump() for i in range(self.n)]}),
                     encoding="utf-8")
        return p

    def audit_videos(self, items, out_dir):
        return [mrow(q, "match") for q in items]

    def audit_llm(self):
        return FakeLLM("yes")


def test_sweep_refuses_while_a_run_is_active(tmp_path):
    from alias_pipeline.auto.audit_cli import sweep
    (tmp_path / "runs" / "auto").mkdir(parents=True)
    (tmp_path / "runs" / "auto" / "current.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError):
        sweep(SweepDeps(tmp_path, 3), tmp_path / "runs", "audit-sweep-x", max_audit=None)


def test_sweep_all_ignores_the_daily_cap(tmp_path):
    from alias_pipeline.auto.audit_cli import sweep
    assert sweep(SweepDeps(tmp_path, 5), tmp_path / "r1", "s", max_audit=None).audited == 5
    assert sweep(SweepDeps(tmp_path, 5), tmp_path / "r2", "s", max_audit=2).audited == 2
    assert (tmp_path / "r1" / "auto" / "s" / "audit.json").exists()
    assert (tmp_path / "r1" / "auto" / "audit_state.json").exists()


def test_open_list_skips_questions_no_longer_in_videos(tmp_path):
    a, gone = vq(1, answer="살아있는의심"), vq(2, answer="삭제된문제")
    state = {"q1": rec(a, 1, verdict="different"), "q2": rec(gone, 1, verdict="different")}
    write_audit_files(tmp_path / "o", tmp_path / "auto", state, AuditOutcome(), [a])
    opened = (tmp_path / "auto" / "audit-open.md").read_text(encoding="utf-8")
    assert "살아있는의심" in opened and "삭제된문제" not in opened and "열린 의심 1건" in opened
    assert "q2" in state  # 상태 자체는 건드리지 않는다


def test_select_audit_never_picks_non_youtube_rows():
    img = VideoQ(question_id="qi", quiz_id="z", quiz_title="t", video_id="https://img.example/a.png", answer="a")
    assert select_audit([img, vq(1)], {}, NOW) == [vq(1)]



def test_state_is_saved_only_after_result_files_are_written(tmp_path, monkeypatch):
    import alias_pipeline.auto.audit as audit_mod
    deps = SweepDeps(tmp_path, 2)
    videos = load_videos(deps.export_targets())

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(audit_mod, "write_audit_files", boom)
    with pytest.raises(OSError):
        audit_mod.run_audit_pass(deps, videos, tmp_path / "auto", tmp_path / "out", 10)
    assert not (tmp_path / "auto" / "audit_state.json").exists()  # 파일 쓰기 실패 -> 상태는 그대로(다음에 다시 점검)


def test_human_ok_entry_is_never_selected_while_answer_and_video_match():
    from alias_pipeline.auto.audit import select_audit
    a, b = vq(1), vq(2)
    ok = {"q1": {"answer": a.answer, "video_id": a.video_id}, "q2": {"answer": "옛 정답", "video_id": b.video_id}}
    chosen = select_audit([a, b], {}, NOW, ok=ok)
    assert [q.question_id for q in chosen] == ["q2"]  # 정답이 바뀐 q2 는 다시 점검한다


def test_human_ok_entry_leaves_the_open_list(tmp_path):
    import json
    from alias_pipeline.auto.audit import run_audit_pass
    a, b = vq(1), vq(2)
    auto = tmp_path / "auto"
    auto.mkdir()
    save_audit_state(auto / "audit_state.json", {"q1": rec(a, verdict="different"), "q2": rec(b, verdict="different")})
    (auto / "audit-ok.json").write_text(json.dumps({"q1": {"answer": a.answer, "video_id": a.video_id, "note": "멤버 솔로곡"}}),
                                        encoding="utf-8")

    class D:
        def now(self):
            return NOW

        def audit_videos(self, items, out_dir):
            return [mrow(q, "ok") for q in items]

        def audit_llm(self):
            return FakeLLM("yes")

    c = vq(3)
    run_audit_pass(D(), [a, b, c], auto, tmp_path / "out", 10)
    state = load_audit_state(auto / "audit_state.json")
    assert state["q1"]["verdict"] == "human_ok"
    assert state["q2"]["verdict"] == "different"
    md = (auto / "audit-open.md").read_text(encoding="utf-8")
    assert "# 열린 의심 1건" in md
