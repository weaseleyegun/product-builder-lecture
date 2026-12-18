import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from alias_pipeline.auto.run import StepFailed
from alias_pipeline.evidence.http import SourceUnavailable
from alias_pipeline.generate import __main__ as gen_main
from alias_pipeline.generate import run as gen_run
from alias_pipeline.generate.deps import LocalGenDeps
from alias_pipeline.generate.run import run_generate
from alias_pipeline.generate.state import GenEntry, GenState, load_config, load_state, save_state
from alias_pipeline.generate.templates import Topic
from alias_pipeline.llm.base import LLMUnavailable
from alias_pipeline.models import CallMetrics

NOW = datetime(2026, 12, 16, 5, 0, 0)
M = CallMetrics(model="fake", latency_s=0.0)
GOOD_DESC = "SM 소속 가수들의 노래를 짧게 듣고 제목을 맞혀 보는 퀴즈예요. " * 9   # 300자 이상(Worker 설명 하한)


def sm_topic():
    return Topic(template="agency_hits", value="SM", title="SM 아티스트 노래 맞히기", blurb="SM 소속 아티스트의 노래를 맞혀 보세요.",
                 fact="agency", share_score=0.0, verify_score=1.0, trend=None)


def gen3_topic():
    return Topic(template="generation_idols", value="3", title="3세대 아이돌 노래 맞히기", blurb="3세대 아이돌의 대표곡을 맞혀 보세요.",
                 fact="generation", share_score=0.0, verify_score=1.0, trend=None)


def songs(n, start=0):
    return [{"artist": f"가수{i:02d}", "title": f"Song{i:02d}", "claim": {}} for i in range(start, start + n)]


class FakeHttp:
    def get_text(self, source, url, params, headers=None, extract=None):
        raise SourceUnavailable(source, "fake")

    def get_json(self, source, url, params, headers=None, extract=None, cache_tag=""):
        raise SourceUnavailable(source, "fake")


class FakeLLM:
    name = "fake"

    def __init__(self, song_list, desc=GOOD_DESC, down=False):
        self.song_list, self.desc, self.down = song_list, desc, down
        self.calls = 0

    def chat_json(self, system, user, schema=None, max_tokens=None):
        self.calls += 1
        self.last_user = user
        if self.down:
            raise LLMUnavailable("ollama unreachable: ConnectError")
        if "songs" in schema["properties"]:
            return {"songs": self.song_list}, M
        return {"description": self.desc}, M


def q(i, vid=None):
    return {"id": f"q{i}", "video_id": vid or f"v{i}", "start_time": 56, "end_time": 66, "answer": f"a{i}",
            "options": [{"id": "A", "text": f"a{i}", "isCorrect": True}]}


class FakeDeps:
    def __init__(self, tmp: Path, llm: FakeLLM, *, channel=lambda a, t: "SMTOWN", ok=lambda a, t: True,
                 submit=None, statuses=None, valid=True, now=NOW, unpublish_ok=True, targets=None, drop=()):
        self.tmp, self._llm, self.channel, self.ok = tmp, llm, channel, ok
        self.targets = targets or {"songs": [], "videos": []}
        self.drop = set(drop)   # assemble 이 빼는 곡 제목(buildSongDraft 의 제외어·정답 중복 흉내)
        # submit: 결과 하나(매번 같음) 또는 목록(호출마다 차례로)
        self.submit = submit or {"status": "created", "id": "quiz-new", "http": 201}
        self.unpublish_ok = unpublish_ok
        self.statuses = statuses or {}
        self.valid, self._now = valid, now
        self.calls: list[tuple[str, object]] = []
        self.last_draft = None

    def now(self):
        return self._now

    def scrub(self, text):
        return text.replace("hunter22", "***")

    def llm(self):
        return self._llm

    def http(self):
        return FakeHttp()

    def targets_file(self):
        p = self.tmp / "targets.json"
        p.write_text(json.dumps(self.targets), encoding="utf-8")
        return p

    def cmds(self, name):
        return [p for c, p in self.calls if c == name]

    def node(self, cmd, payload, out_dir):
        self.calls.append((cmd, payload))
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        if cmd == "resolve":
            return [{"artist": s["artist"], "title": s["title"], "ok": self.ok(s["artist"], s["title"]), "why": "",
                     "video_id": f"v-{s['title']}", "dur": 200, "channel": self.channel(s["artist"], s["title"]),
                     "video_title": f"{s['artist']} - {s['title']}", "released": None} for s in payload]
        if cmd == "assemble":   # buildSongDraft 처럼: 뺄 곡을 빼고 앞에서 30곡까지
            kept = [s for s in payload["songs"] if s["answer"].split(" - ", 1)[1] not in self.drop][:30]
            self.last_draft = {"title": payload["title"], "description": payload.get("description", "기본 설명 " * 40),
                               "questions": [{"answer": s["answer"], "videoId": s["id"], "startTime": 56, "endTime": 66,
                                              "options": [{"id": "A", "text": s["answer"], "isCorrect": True}]}
                                             for s in kept]}
            return {"draft": self.last_draft, "valid": self.valid, "errors": [] if self.valid else ["bad"]}
        if cmd == "submit":
            out = dict(self.submit.pop(0) if isinstance(self.submit, list) else self.submit)
            if out["status"] == "created" and payload["publish"]:
                out["published"] = True
            return out
        if cmd == "status":
            rows = []
            for i in payload:
                if i in self.statuses:
                    rows.append(self.statuses[i])
                else:
                    qs = [{"id": f"n{k}", "video_id": x["videoId"], "start_time": x["startTime"], "end_time": x["endTime"],
                           "answer": x["answer"], "options": x["options"]} for k, x in enumerate(self.last_draft["questions"])]
                    rows.append({"id": i, "found": True, "status": "draft", "hidden_reason": None, "questions": qs})
            return rows
        if cmd == "unpublish":
            return {"ok": self.unpublish_ok, "http": 200 if self.unpublish_ok else 409}
        raise AssertionError(cmd)


@pytest.fixture
def one_topic(monkeypatch):
    def use(*topics):
        monkeypatch.setattr(gen_run, "pick_topics", lambda *a, **k: list(topics))
    return use


def run(deps, tmp, **kw):
    return run_generate(deps, runs_dir=tmp / "runs", run_id="gen-20261216-050000", **kw)


def gen_lines(tmp):
    p = tmp / "runs" / "auto" / "gen_runs.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def state_of(tmp):
    return load_state(tmp / "runs" / "auto" / "generate_state.json")


def set_switch(tmp, on):
    p = tmp / "runs" / "auto" / "generate_config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"auto_publish": {"song_quiz": on}}), encoding="utf-8")


def seed_state(tmp, entries):
    save_state(tmp / "runs" / "auto" / "generate_state.json", GenState(entries=entries))


def entry(qid, *, auto=False, outcome="pending", snap=None, ok=True):
    return GenEntry(quiz_id=qid, title=f"퀴즈 {qid}", created_at="2026-12-10T05:00:00", machine_ok=ok,
                    auto_published=auto, outcome=outcome, snapshot=snap if snap is not None else [q(1)])


def mark_today_done(tmp):
    p = tmp / "runs" / "auto" / "gen_runs.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"run_id": "gen-x", "kind": "song_quiz", "status": "succeeded",
                             "started_at": "2026-12-16T01:00:00"}) + "\n", encoding="utf-8")


def test_happy_path_creates_one_draft_and_records_entry(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(35)))
    s = run(d, tmp_path)
    assert s.status == "succeeded", s
    assert (s.quiz_id, s.title, s.songs) == ("quiz-new", "SM 아티스트 노래 맞히기", 30)
    assert s.machine_ok is True and s.machine_why == []
    assert s.published is False
    assert d.cmds("submit")[0]["publish"] is False
    assert len(d.cmds("resolve")[0]) == 35
    st = state_of(tmp_path)
    assert [e.quiz_id for e in st.entries] == ["quiz-new"]
    e = st.entries[0]
    assert e.machine_ok and not e.auto_published and e.outcome == "pending"
    assert len(e.snapshot) == 30 and len(e.song_keys) == 30
    assert [r["status"] for r in gen_lines(tmp_path)] == ["succeeded"]
    run_dir = tmp_path / "runs" / "gen-20261216-050000"
    for name in ("topics.json", "candidates-1.json", "evidence-1.json", "resolve-1.json", "draft.json", "verdict.json"):
        assert (run_dir / name).exists(), name
    assert s.pending == 1


def test_already_today_skips_unless_force(tmp_path, one_topic):
    one_topic(sm_topic())
    mark_today_done(tmp_path)
    llm = FakeLLM(songs(35))
    s = run(FakeDeps(tmp_path, llm), tmp_path)
    assert (s.status, s.reason) == ("skipped", "already_today")
    assert llm.calls == 0
    s = run(FakeDeps(tmp_path, llm), tmp_path, force=True)
    assert s.status == "succeeded"


def test_yesterday_or_other_kind_success_does_not_skip(tmp_path, one_topic):
    one_topic(sm_topic())
    p = tmp_path / "runs" / "auto" / "gen_runs.jsonl"
    p.parent.mkdir(parents=True)
    p.write_text("\n".join(json.dumps(r) for r in [
        {"kind": "song_quiz", "status": "succeeded", "started_at": "2026-12-15T23:59:00"},
        {"kind": "balance", "status": "succeeded", "started_at": "2026-12-16T01:00:00"},
        {"kind": "song_quiz", "status": "failed", "started_at": "2026-12-16T01:00:00"}]) + "\n", encoding="utf-8")
    assert run(FakeDeps(tmp_path, FakeLLM(songs(35))), tmp_path).status == "succeeded"


def test_five_pending_drafts_skip_with_backlog(tmp_path, one_topic):
    one_topic(sm_topic())
    seed_state(tmp_path, [entry(f"p{i}") for i in range(5)])
    statuses = {f"p{i}": {"id": f"p{i}", "found": True, "status": "draft", "hidden_reason": None, "questions": [q(1)]}
                for i in range(5)}
    llm = FakeLLM(songs(35))
    d = FakeDeps(tmp_path, llm, statuses=statuses)
    s = run(d, tmp_path, force=True)
    assert (s.status, s.reason, s.pending) == ("skipped", "pending_backlog", 5)
    assert llm.calls == 0 and not d.cmds("submit")


def test_queue_full_is_skipped_not_failed(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(35)), submit={"status": "queue_full", "http": 429})
    s = run(d, tmp_path)
    assert (s.status, s.reason) == ("skipped", "queue_full")
    assert state_of(tmp_path).entries == []
    assert gen_lines(tmp_path)[-1]["status"] == "skipped"


def test_three_failed_topics_fail_with_reasons_and_no_draft(tmp_path):
    d = FakeDeps(tmp_path, FakeLLM(songs(10)))   # 실제 pick_topics: 주제 3개 모두 후보가 모자란다
    s = run(d, tmp_path)
    assert (s.status, s.reason) == ("failed", "topics_failed")
    assert len(s.attempts) == 3
    assert len({a["title"] for a in s.attempts}) == 3
    for a in s.attempts:
        assert a["stage_failed"] == "songlist" and "10" in a["why"]
        assert a["counts"]["proposed"] == 10
    assert not d.cmds("assemble") and not d.cmds("submit")
    assert state_of(tmp_path).entries == []
    assert json.loads((tmp_path / "runs" / "gen-20261216-050000" / "topics.json").read_text(encoding="utf-8"))


def test_contradicted_songs_never_reach_resolve(tmp_path, one_topic):
    one_topic(gen3_topic())
    bad = [{"artist": "아이브", "title": "Love Dive", "claim": {}}, {"artist": "뉴진스", "title": "Ditto", "claim": {}}]
    d = FakeDeps(tmp_path, FakeLLM(bad + songs(33)))
    s = run(d, tmp_path)
    sent = {x["title"] for x in d.cmds("resolve")[0]}
    assert "Love Dive" not in sent and "Ditto" not in sent and len(sent) == 33
    assert s.attempts[0]["counts"]["contradicted"] == 2
    assert s.status == "succeeded"


def test_second_evidence_pass_uses_resolve_row_and_prefers_confirmed(tmp_path, one_topic):
    one_topic(sm_topic())
    # 0~2: JYP 채널 → 2차에서 모순(버림), 3~5: 표에 없는 채널 → 근거 없음, 나머지 SMTOWN → 확인됨
    chan = {f"Song{i:02d}": "JYP Entertainment" for i in range(3)} | {f"Song{i:02d}": "Some Fan Channel" for i in range(3, 6)}
    d = FakeDeps(tmp_path, FakeLLM(songs(36)), channel=lambda a, t: chan.get(t, "SMTOWN"))
    s = run(d, tmp_path)
    assert len(d.cmds("resolve")[0]) == 36   # 1차(채널 없음)에서는 모순이 아니다
    c = s.attempts[0]["counts"]
    assert (c["proposed"], c["evidence_ok"], c["contradicted"], c["video_ok"]) == (36, 36, 3, 36)
    sent = [x["answer"] for x in d.cmds("assemble")[0]["songs"]]
    assert len(sent) == 33 and sent[30:] == [f"가수{i:02d} - Song{i:02d}" for i in range(3, 6)]   # 근거 없음 3곡은 예비로 뒤에
    answers = [q["answer"] for q in d.last_draft["questions"]]
    assert len(answers) == 30
    assert not any(f"Song{i:02d}" in a for a in answers for i in range(6))  # 모순 3곡은 없고, 근거 없음 3곡은 확인 곡에 밀렸다
    assert answers == sorted(answers)    # LLM 원래 순서 유지
    assert s.machine_ok is True


def test_machine_ok_false_when_any_song_has_no_evidence(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), channel=lambda a, t: "Some Fan Channel" if t == "Song05" else "SMTOWN")
    s = run(d, tmp_path)
    assert s.status == "succeeded"
    assert s.machine_ok is False
    assert any("근거" in w for w in s.machine_why)
    assert state_of(tmp_path).entries[0].machine_ok is False


def test_machine_ok_false_when_description_falls_back(tmp_path, one_topic):
    one_topic(sm_topic())
    s = run(FakeDeps(tmp_path, FakeLLM(songs(30), desc="1위 최고!")), tmp_path)
    assert s.status == "succeeded" and s.machine_ok is False
    assert any("설명" in w for w in s.machine_why)


def test_publish_only_when_switch_on_and_machine_ok(tmp_path, one_topic):
    one_topic(sm_topic())
    set_switch(tmp_path, True)
    d = FakeDeps(tmp_path, FakeLLM(songs(30)))
    s = run(d, tmp_path)
    assert d.cmds("submit")[0]["publish"] is True and s.published is True
    assert state_of(tmp_path).entries[0].auto_published is True

    tmp2 = tmp_path / "b"
    tmp2.mkdir()
    set_switch(tmp2, True)
    d = FakeDeps(tmp2, FakeLLM(songs(30)), channel=lambda a, t: "Some Fan Channel")
    s = run(d, tmp2)
    assert s.machine_ok is False and d.cmds("submit")[0]["publish"] is False and s.published is False
    assert state_of(tmp2).entries[0].auto_published is False


def _audit(tmp, data):
    p = tmp / "runs" / "auto" / "audit_state.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")


def test_audit_suspect_unpublishes_auto_published_quiz(tmp_path, one_topic):
    one_topic(sm_topic())
    set_switch(tmp_path, True)
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", auto=True, outcome="as_is", snap=[q(1, "va")]),
                          entry("B", auto=False, outcome="as_is", snap=[q(1, "vb")]),
                          entry("C", auto=True, outcome="as_is", snap=[q(1, "vc")])])
    pub = lambda i, vid, qid: {"id": i, "found": True, "status": "published", "hidden_reason": None,
                               "questions": [dict(q(1, vid), id=qid)]}
    statuses = {"A": pub("A", "va", "qa1"), "B": pub("B", "vb", "qb1"), "C": pub("C", "vc", "qc1")}
    _audit(tmp_path, {"qa1": {"verdict": "different"}, "qb1": {"verdict": "dead"}, "qc1": {"verdict": "human_ok"}})
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), statuses=statuses)
    s = run(d, tmp_path)
    assert d.cmds("unpublish") == [{"id": "A", "reason": "audit"}]
    assert s.unpublished == ["A"]
    assert s.reason == "already_today"


def test_audit_net_runs_even_when_switch_off(tmp_path):
    set_switch(tmp_path, False)
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", auto=True, outcome="as_is", snap=[q(1, "va")])])
    statuses = {"A": {"id": "A", "found": True, "status": "published", "hidden_reason": None, "questions": [dict(q(1, "va"), id="qa1")]}}
    _audit(tmp_path, {"qa1": {"verdict": "different"}})
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), statuses=statuses)
    s = run(d, tmp_path)
    assert d.cmds("unpublish") == [{"id": "A", "reason": "audit"}] and s.unpublished == ["A"]


def test_failed_unpublish_is_reported(tmp_path):
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", auto=True, outcome="as_is", snap=[q(1, "va")])])
    statuses = {"A": {"id": "A", "found": True, "status": "published", "hidden_reason": None, "questions": [dict(q(1, "va"), id="qa1")]}}
    _audit(tmp_path, {"qa1": {"verdict": "different"}})
    s = run(FakeDeps(tmp_path, FakeLLM(songs(30)), statuses=statuses, unpublish_ok=False), tmp_path)
    assert s.unpublished == [] and s.unpublish_failed == ["A"]
    assert (s.status, s.reason) == ("skipped", "already_today")
    assert gen_lines(tmp_path)[-1]["unpublish_failed"] == ["A"]


def test_throwing_unpublish_is_reported_and_run_continues(tmp_path):
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", auto=True, outcome="as_is", snap=[q(1, "va")])])
    statuses = {"A": {"id": "A", "found": True, "status": "published", "hidden_reason": None, "questions": [dict(q(1, "va"), id="qa1")]}}
    _audit(tmp_path, {"qa1": {"verdict": "dead"}})
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), statuses=statuses)
    orig = d.node

    def node(cmd, payload, out_dir):
        if cmd == "unpublish":
            raise StepFailed("unpublish", "exit 1")
        return orig(cmd, payload, out_dir)
    d.node = node
    s = run(d, tmp_path)
    assert s.unpublish_failed == ["A"] and s.reason == "already_today"


def test_human_edit_of_auto_published_quiz_disables_switch(tmp_path):
    set_switch(tmp_path, True)
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", auto=True, outcome="as_is", snap=[q(1, "va")])])
    edited = dict(q(1, "va"), start_time=99)
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), statuses={"A": {"id": "A", "found": True, "status": "published",
                                                                "hidden_reason": None, "questions": [edited]}})
    s = run(d, tmp_path)
    assert load_config(tmp_path / "runs" / "auto" / "generate_config.json")["auto_publish"]["song_quiz"] is False
    assert s.switch_disabled and "A" in s.switch_disabled
    assert state_of(tmp_path).entries[0].outcome == "edited"
    assert gen_lines(tmp_path)[-1]["switch_disabled"] == s.switch_disabled


def test_disable_only_on_first_bad_transition_and_only_when_switch_on(tmp_path):
    cfg = tmp_path / "runs" / "auto" / "generate_config.json"
    hidden = {"id": "A", "found": True, "status": "hidden", "hidden_reason": "x", "questions": []}
    # 이미 edited 였던 자동 공개 퀴즈가 rejected 로 바뀌어도 다시 끄지 않는다
    set_switch(tmp_path, True)
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", auto=True, outcome="edited")])
    s = run(FakeDeps(tmp_path, FakeLLM(songs(30)), statuses={"A": hidden}), tmp_path)
    assert s.switch_disabled is None and "disabled_log" not in load_config(cfg)
    assert state_of(tmp_path).entries[0].outcome == "rejected"
    # 스위치가 이미 꺼져 있으면 as_is → rejected 여도 기록하지 않는다
    set_switch(tmp_path, False)
    seed_state(tmp_path, [entry("A", auto=True, outcome="as_is")])
    s = run(FakeDeps(tmp_path, FakeLLM(songs(30)), statuses={"A": hidden}), tmp_path)
    assert s.switch_disabled is None and "disabled_log" not in load_config(cfg)


def test_duplicate_submit_tries_next_topic(tmp_path, one_topic):
    t2 = Topic(**{**sm_topic().model_dump(), "value": "SM", "title": "SM 노래 맞히기 2"})
    t3 = Topic(**{**sm_topic().model_dump(), "title": "SM 노래 맞히기 3"})
    one_topic(sm_topic(), t2, t3)
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), submit=[{"status": "duplicate", "http": 422},
                                                        {"status": "error", "http": 500},
                                                        {"status": "created", "id": "quiz-3", "http": 201}])
    s = run(d, tmp_path)
    assert s.status == "succeeded" and s.quiz_id == "quiz-3" and s.title == "SM 노래 맞히기 3"
    assert [(a["stage_failed"], a["why"]) for a in s.attempts] == [("submit", "duplicate"), ("submit", "error HTTP 500"), (None, None)]
    assert [e.title for e in state_of(tmp_path).entries] == ["SM 노래 맞히기 3"]


def test_all_submits_duplicate_fails_with_reasons(tmp_path, one_topic):
    one_topic(sm_topic(), Topic(**{**sm_topic().model_dump(), "title": "SM 노래 맞히기 2"}))
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), submit={"status": "duplicate", "http": 422})
    s = run(d, tmp_path)
    assert (s.status, s.reason) == ("failed", "topics_failed") and "duplicate" in s.error
    assert s.quiz_id is None and s.machine_ok is None and state_of(tmp_path).entries == []


def test_sync_fills_missing_snapshot_from_draft(tmp_path):
    mark_today_done(tmp_path)
    seed_state(tmp_path, [entry("A", snap=[])])
    d = FakeDeps(tmp_path, FakeLLM(songs(30)), statuses={"A": {"id": "A", "found": True, "status": "draft",
                                                                "hidden_reason": None, "questions": [q(1)]}})
    run(d, tmp_path)
    assert state_of(tmp_path).entries[0].snapshot == [q(1)]


def test_ollama_down_fails_without_draft(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(35), down=True))
    s = run(d, tmp_path)
    assert (s.status, s.reason) == ("failed", "llm_unavailable")
    assert not d.cmds("resolve") and not d.cmds("assemble") and not d.cmds("submit")
    assert state_of(tmp_path).entries == []


def test_step_failure_is_recorded_with_step(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(35)))
    orig = d.node

    def node(cmd, payload, out_dir):
        if cmd == "resolve":
            raise StepFailed("resolve", "exit 1: boom")
        return orig(cmd, payload, out_dir)
    d.node = node
    s = run(d, tmp_path)
    assert (s.status, s.step, s.error) == ("failed", "resolve", "exit 1: boom")
    assert gen_lines(tmp_path)[-1]["status"] == "failed"


def test_alias_runs_log_is_untouched(tmp_path, one_topic):
    one_topic(sm_topic())
    alias_log = tmp_path / "runs" / "auto" / "runs.jsonl"
    alias_log.parent.mkdir(parents=True)
    alias_log.write_bytes(b'{"run_id": "auto-1", "status": "succeeded"}\n')
    run(FakeDeps(tmp_path, FakeLLM(songs(35))), tmp_path)
    run(FakeDeps(tmp_path, FakeLLM(songs(35), down=True)), tmp_path, force=True)
    assert alias_log.read_bytes() == b'{"run_id": "auto-1", "status": "succeeded"}\n'
    assert len(gen_lines(tmp_path)) == 2


def test_local_deps_node_uses_fixed_argv_and_scrubs(tmp_path):
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        Path(argv[-1]).write_text(json.dumps({"ok": True}), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")
    deps = LocalGenDeps(tmp_path, run=fake_run, secrets=["hunter22"])
    out = deps.node("unpublish", {"id": "A", "reason": "audit"}, tmp_path / "r")
    assert out == {"ok": True}
    assert seen["argv"][:3] == ["node", "scripts/gen_song_quiz.mjs", "unpublish"]
    assert seen["kw"]["shell"] is False and seen["kw"]["timeout"]
    assert json.loads((tmp_path / "r" / "unpublish-in.json").read_text(encoding="utf-8")) == {"id": "A", "reason": "audit"}

    def bad_run(argv, **kw):
        return subprocess.CompletedProcess(argv, 1, "", "login failed hunter22")
    with pytest.raises(StepFailed) as e:
        LocalGenDeps(tmp_path, run=bad_run, secrets=["hunter22"]).node("status", ["A"], tmp_path / "r")
    assert "hunter22" not in str(e.value) and e.value.step == "status"


def test_main_run_command_passes_force(monkeypatch, tmp_path):
    got = {}

    def fake_run_generate(deps, **kw):
        got.update(kw)
        return gen_run.GenSummary(run_id=kw["run_id"], status="skipped", started_at="x", kind="song_quiz")
    monkeypatch.setattr(gen_run, "run_generate", fake_run_generate)
    monkeypatch.setattr("alias_pipeline.generate.deps.LocalGenDeps", lambda: object())
    monkeypatch.setattr(gen_main, "_runs_dir", lambda: tmp_path)
    assert gen_main.main(["run", "--force"]) == 0
    assert got["force"] is True and got["run_id"].startswith("gen-") and got["runs_dir"] == tmp_path
    assert gen_main.main(["run"]) == 0 and got["force"] is False


# ---- 최종 리뷰 수정 ----

def test_rejected_llm_description_is_not_sent_so_assemble_writes_its_own(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(30), desc="1위 최고!"))
    run(d, tmp_path)
    assert "description" not in d.cmds("assemble")[0]
    tmp2 = tmp_path / "b"
    tmp2.mkdir()
    d = FakeDeps(tmp2, FakeLLM(songs(30)))
    run(d, tmp2)
    assert d.cmds("assemble")[0]["description"] == GOOD_DESC.strip()


def test_pick_caps_each_artist_at_a_third_of_the_quiz(tmp_path, one_topic):
    one_topic(sm_topic())
    iu = [{"artist": "아이유", "title": f"IU{i:02d}"} for i in range(15)]
    d = FakeDeps(tmp_path, FakeLLM(iu + songs(20)))
    s = run(d, tmp_path)
    assert s.status == "succeeded" and s.songs == 30
    answers = [q["answer"] for q in d.last_draft["questions"]]
    assert sum(a.startswith("아이유 - ") for a in answers) == gen_run.QUIZ_SONGS // 3 == 10
    assert [a for a in answers if a.startswith("아이유")] == [f"아이유 - IU{i:02d}" for i in range(10)]


def test_pick_order_confirmed_first_cap_then_llm_order_and_spares_after():
    P = lambda a, t, v: {"artist": a, "title": t, "verdict": v}
    passing = ([P("A", f"a{i}", "confirmed") for i in range(12)] + [P("B", "n0", "none")]
               + [P(f"X{i}", "x", "confirmed") for i in range(20)] + [P("C", "c", "confirmed")])
    out = gen_run._pick(passing)
    head = out[:30]
    assert sum(p["artist"] == "A" for p in out) == 10                 # 목록 전체가 가수당 10곡 이하
    assert [p["title"] for p in head if p["artist"] == "A"] == [f"a{i}" for i in range(10)]
    assert all(p["verdict"] == "confirmed" for p in head)            # 확인됨이 먼저 뽑힌다
    assert head == sorted(head, key=passing.index)                   # 뽑힌 30곡은 LLM 순서
    assert [p["title"] for p in out[30:]] == ["c", "n0"]             # 예비 곡은 뒤에(확인됨 먼저)


def test_spares_fill_in_when_assemble_drops_songs(tmp_path, one_topic):
    one_topic(sm_topic())
    d = FakeDeps(tmp_path, FakeLLM(songs(35)), drop={"Song02", "Song05"})
    s = run(d, tmp_path)
    assert s.status == "succeeded" and s.songs == 30
    assert len(d.cmds("assemble")[0]["songs"]) == 35                 # 통과한 곡을 모두 보낸다
    answers = [q["answer"] for q in d.last_draft["questions"]]
    assert "가수30 - Song30" in answers and "가수31 - Song31" in answers
    keys = set(state_of(tmp_path).entries[0].song_keys)
    assert len(keys) == 30 and not any("song02" in k or "song05" in k for k in keys) and any("song31" in k for k in keys)
    verdict = json.loads((tmp_path / "runs" / "gen-20261216-050000" / "verdict.json").read_text(encoding="utf-8"))
    assert [f"{x['artist']} - {x['title']}" for x in verdict["songs"]] == answers


def test_existing_quiz_songs_are_not_filtered_only_overlap_rule_applies(tmp_path, one_topic):
    from alias_pipeline.text import norm
    one_topic(sm_topic())
    old = [{"key": norm(f"가수{i:02d}") + "|" + norm(f"Song{i:02d}"), "artist": f"가수{i:02d}", "title": f"Song{i:02d}",
            "questions": [{"quiz_id": "old-1"}]} for i in range(3)]
    d = FakeDeps(tmp_path, FakeLLM(songs(36)), targets={"songs": old, "videos": []})
    s = run(d, tmp_path)
    sent = {x["title"] for x in d.cmds("resolve")[0]}
    assert {"Song00", "Song01", "Song02"} <= sent and len(sent) == 36   # 기존 곡도 후보로 남는다
    assert s.status == "succeeded"
    assert "Song00" not in d._llm.last_user                              # 프롬프트에도 기존 곡을 적지 않는다
    # 기존 퀴즈 하나와 50% 넘게 겹치면 overlaps 규칙으로 떨어진다
    tmp2 = tmp_path / "b"
    tmp2.mkdir()
    many = [{**old[0], "key": norm(f"가수{i:02d}") + "|" + norm(f"Song{i:02d}")} for i in range(20)]
    s = run(FakeDeps(tmp2, FakeLLM(songs(36)), targets={"songs": many, "videos": []}), tmp2)
    assert s.attempts[0]["stage_failed"] == "overlap"


def test_attempt_counts_raw_and_dedupe_and_candidates_keep_raw_responses(tmp_path, one_topic):
    one_topic(sm_topic())
    dup = songs(35) + [{"artist": "가수00", "title": "song00"}]
    s = run(FakeDeps(tmp_path, FakeLLM(dup)), tmp_path)
    c = s.attempts[0]["counts"]
    assert (c["raw"], c["after_dedupe"], c["proposed"]) == (72, 35, 35)   # 같은 답을 두 번 받음(두 번째 묶음은 새 곡 0)
    art = json.loads((tmp_path / "runs" / "gen-20261216-050000" / "candidates-1.json").read_text(encoding="utf-8"))
    assert len(art["responses"]) == 2 and art["responses"][0] == {"songs": dup}
    assert len(art["candidates"]) == 35


def test_gen_llm_uses_gemini_when_env_key_set_and_scrubs_it(monkeypatch, tmp_path):
    from alias_pipeline.config import GEN_GEMINI_MODELS
    from alias_pipeline.llm.gemini import GeminiClient
    monkeypatch.setenv("GEMINI_API_KEY", "gk-env-12345")
    deps = LocalGenDeps(tmp_path / "qp", secrets=[])
    llm = deps.llm()
    assert isinstance(llm, GeminiClient) and llm.model == GEN_GEMINI_MODELS[0]
    assert "gk-env-12345" not in deps.scrub("failed with gk-env-12345")


def test_gen_llm_reads_key_from_repo_parent_env_file(monkeypatch, tmp_path):
    from alias_pipeline.llm.gemini import GeminiClient
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / "qp").mkdir()
    (tmp_path / ".env").write_text('GEMINI_API_KEY="gk-file-12345"\n', encoding="utf-8")
    deps = LocalGenDeps(tmp_path / "qp", secrets=[])
    assert isinstance(deps.llm(), GeminiClient)
    assert "gk-file-12345" not in deps.scrub("gk-file-12345")


def test_gen_llm_falls_back_to_ollama_without_key(monkeypatch, tmp_path):
    from alias_pipeline.llm.ollama import OllamaClient
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / "qp").mkdir()
    assert isinstance(LocalGenDeps(tmp_path / "qp", secrets=[]).llm(), OllamaClient)


def test_gen_llm_falls_back_through_free_tier_models(monkeypatch, tmp_path):
    from alias_pipeline.config import GEN_GEMINI_MODELS
    monkeypatch.setenv("GEMINI_API_KEY", "gk-env-12345")
    llm = LocalGenDeps(tmp_path / "qp", secrets=[]).llm()
    assert llm.model == GEN_GEMINI_MODELS[0] and list(llm.fallback_models) == list(GEN_GEMINI_MODELS[1:])
    assert len(set(GEN_GEMINI_MODELS)) == len(GEN_GEMINI_MODELS) >= 2


def test_local_gen_deps_accepts_log_like_service_main(tmp_path):
    # service/__main__.py 가 LocalGenDeps(REPO, log=print) 로 만든다(2026-12-16 배포 때 이 인자가 없어 서비스가 안 떴다)
    logs = []
    deps = LocalGenDeps(tmp_path, secrets=[], log=logs.append)
    deps.log("hi")
    assert logs == ["hi"]


def test_local_gen_deps_targets_path_is_callable(tmp_path):
    """부모(LocalDeps)의 targets_path 속성(None)이 메서드를 가려 매일 'NoneType is not callable' 로 실패했었다."""
    from alias_pipeline.generate.deps import LocalGenDeps

    p = tmp_path / "docs" / "private" / "alias_targets.json"
    p.parent.mkdir(parents=True)
    p.write_text("{}", encoding="utf-8")
    assert LocalGenDeps(tmp_path).targets_file() == p
