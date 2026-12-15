import json
from datetime import datetime
from pathlib import Path

from alias_pipeline.auto.run import RunSummary, StepFailed, run_auto
from alias_pipeline.auto.state import load_state, save_state
from alias_pipeline.models import EnrichResult, QuestionRef, Song, ValidatedAlias


def song(i):
    return Song(key=f"a|t{i}", artist="가수", title=f"Title{i}", priority=1, questions=[QuestionRef(id=f"q{i}", quiz_id="z")])


def result(i, *aliases):
    return EnrichResult(song=song(i), model="m",
                        aliases=[ValidatedAlias(text=t, grade=g, sources=["youtube_ko"], yt_hits=2) for t, g in aliases])


class FakeDeps:
    """targets: 내보낼 곡, results: enrich 가 쓸 결과(곡 번호 → EnrichResult), fail: 실패시킬 단계 이름."""

    def __init__(self, tmp: Path, n_songs: int, results: dict[int, EnrichResult] | None = None, fail: str | None = None,
                 verify_failed: list | None = None, videos: list[dict] | None = None, mech: list[dict] | None = None):
        self.tmp, self.n, self.results, self.fail = tmp, n_songs, results or {}, fail
        self.videos, self.mech = videos or [], mech or []
        self.verify_failed = verify_failed or []
        self.calls: list[str] = []

    def now(self):
        return datetime(2026, 12, 16, 4, 0, 0)

    def export_targets(self):
        self.calls.append("export")
        p = self.tmp / "targets.json"
        p.write_text(json.dumps({"songs": [song(i).model_dump() for i in range(self.n)], "known_titles": {},
                                       "videos": self.videos}), encoding="utf-8")
        return p

    def enrich(self, targets, out_dir):
        self.calls.append("enrich")
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = [self.results.get(int(s.key.split("t")[-1]), EnrichResult(song=s, model="m")) for s in targets]
        (out_dir / "results.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in rows), encoding="utf-8")
        return {"processed": len(rows), "errors": 0, "latency_mean_s": 1.0, "latency_p95_s": 2.0, "aborted": None}

    def apply(self, out_dir, *, apply, approve):
        self.calls.append("apply" if apply else "dryrun")
        if apply and self.fail == "apply":
            raise StepFailed("apply", "HTTP 503")
        items = []
        if apply:
            items = [{"question_id": "q0", "kind": "aliases", "status": "applied", "added": ["하이"]}]
        else:
            for a in json.loads(Path(approve).read_text(encoding="utf-8")):
                i = int(a["song_key"].split("t")[-1])
                items.append({"question_id": f"q{i}", "kind": "aliases", "status": "dry_run_ok", "added": [a["alias"]]})
        return {"items": items}

    def verify(self, batch_id):
        self.calls.append("verify")
        return {"batch_id": batch_id, "checked": 1, "failed": self.verify_failed}

    def rollback_sql(self, batch_id):
        self.calls.append("rollback")
        return "-- rollback\n"

    def audit_videos(self, items, out_dir):
        self.calls.append("audit")
        if self.fail == "audit":
            raise StepFailed("audit", "node 폭발")
        return self.mech

    def audit_llm(self):
        return FakeLLM()


class FakeLLM:
    def chat_json(self, system, user, schema):
        return {"same_song": "no", "reason": "다른 곡"}, 0.1


def run(tmp_path, deps, **kw):
    return run_auto(deps, runs_dir=tmp_path / "runs", run_id="auto-20261216-040000", **kw)


def runs_log(tmp_path):
    return [json.loads(l) for l in (tmp_path / "runs" / "auto" / "runs.jsonl").read_text(encoding="utf-8").splitlines()]


def test_no_new_songs_succeeds_without_enrich_or_apply(tmp_path):
    save_state(tmp_path / "runs" / "auto" / "state.json", {"a|t0": ["q0"]})
    deps = FakeDeps(tmp_path, 1)
    s = run(tmp_path, deps)
    assert (s.status, s.songs) == ("succeeded", 0)
    assert deps.calls == ["export"]
    assert runs_log(tmp_path)[0]["status"] == "succeeded"


def test_high_guard_blocks_apply_but_still_advances_the_queue(tmp_path):
    deps = FakeDeps(tmp_path, 10, {i: result(i, (f"하이{i}", "HIGH")) for i in range(4)})
    s = run(tmp_path, deps)
    assert s.status == "needs_review" and s.high_songs == 4
    assert "apply" not in deps.calls and "verify" not in deps.calls
    # 사람이 폴더에서 HIGH 를 검토·반영하고, 다음 실행은 뒤의 곡으로 넘어간다
    assert set(load_state(tmp_path / "runs" / "auto" / "state.json")) == {f"a|t{i}" for i in range(10)}


def test_normal_high_rate_on_a_full_batch_is_applied(tmp_path):
    deps = FakeDeps(tmp_path, 300, {i: result(i, (f"하이{i}", "HIGH")) for i in range(45)})   # 15%: P2 의 실제 비율
    s = run(tmp_path, deps, max_songs=300)
    assert s.status == "succeeded" and s.high_songs == 45
    assert "apply" in deps.calls


def test_apply_failure_fails_run_and_keeps_state(tmp_path):
    deps = FakeDeps(tmp_path, 10, {0: result(0, ("하이", "HIGH"))}, fail="apply")
    s = run(tmp_path, deps)
    assert (s.status, s.step) == ("failed", "apply")
    assert "503" in s.error
    assert load_state(tmp_path / "runs" / "auto" / "state.json") == {}


def test_verify_failure_fails_run_but_keeps_rollback_sql(tmp_path):
    deps = FakeDeps(tmp_path, 10, {0: result(0, ("하이", "HIGH"))}, verify_failed=[{"question_id": "q0", "problems": ["x"]}])
    s = run(tmp_path, deps)
    assert (s.status, s.step) == ("failed", "verify")
    assert Path(s.rollback_sql_path).read_text(encoding="utf-8") == "-- rollback\n"


def test_low_only_skips_apply_and_writes_review(tmp_path):
    deps = FakeDeps(tmp_path, 3, {1: result(1, ("봄날", "LOW"), ("가수 Title1", "LOW"))})
    s = run(tmp_path, deps)
    assert s.status == "succeeded" and s.low_review == 1
    assert "apply" not in deps.calls and "dryrun" in deps.calls
    tpl = json.loads((Path(s.out_dir) / "approve.template.json").read_text(encoding="utf-8"))
    assert tpl == [{"song_key": "a|t1", "alias": "봄날", "approve": False}]
    assert load_state(tmp_path / "runs" / "auto" / "state.json") == {f"a|t{i}": [f"q{i}"] for i in range(3)}


def test_success_records_summary_and_high_list(tmp_path):
    deps = FakeDeps(tmp_path, 10, {0: result(0, ("하이", "HIGH"))})
    s = run(tmp_path, deps)
    assert s.status == "succeeded"
    assert (s.songs, s.high_songs, s.applied) == (10, 1, 1)
    assert s.high_list == ["가수 - Title0 → 하이"]
    assert deps.calls == ["export", "enrich", "apply", "rollback", "verify"]
    log = runs_log(tmp_path)
    assert log[-1]["run_id"] == "auto-20261216-040000" and log[-1]["latency_p95_s"] == 2.0


def test_state_seeded_from_applied_runs_on_first_run(tmp_path):
    old = tmp_path / "runs" / "kall-reviewed"
    old.mkdir(parents=True)
    (old / "results.jsonl").write_text(result(0).model_dump_json() + "\n", encoding="utf-8")
    (old / "apply-apply-2026-12-15.json").write_text("{}", encoding="utf-8")
    split = tmp_path / "runs" / "kall-split"        # 나눠서 반영해 리포트는 없지만 rollback.sql 이 있는 배치
    split.mkdir()
    (split / "results.jsonl").write_text(result(2).model_dump_json() + "\n", encoding="utf-8")
    (split / "rollback.sql").write_text("--", encoding="utf-8")
    trial = tmp_path / "runs" / "trial5"          # 반영하지 않은 시험 실행은 '처리함'이 아니다
    trial.mkdir()
    (trial / "results.jsonl").write_text(result(1).model_dump_json() + "\n", encoding="utf-8")
    deps = FakeDeps(tmp_path, 3)
    s = run(tmp_path, deps)
    assert s.songs == 1
    assert set(load_state(tmp_path / "runs" / "auto" / "state.json")) == {"a|t0", "a|t1", "a|t2"}


def test_summary_is_json_serializable():
    assert RunSummary(run_id="r", status="running", step="enrich", started_at="t").model_dump_json()


def test_low_review_drops_alias_that_an_earlier_run_gave_another_song(tmp_path):
    past = tmp_path / "runs" / "auto-20261215-040000"
    past.mkdir(parents=True)
    (past / "results.jsonl").write_text(result(1, ("소리꾼", "HIGH")).model_dump_json() + "\n", encoding="utf-8")
    save_state(tmp_path / "runs" / "auto" / "state.json", {"a|t1": ["q1"]})
    s = run(tmp_path, FakeDeps(tmp_path, 2, {0: result(0, ("소리꾼", "LOW"))}))
    assert (s.songs, s.low_review) == (1, 0)


def test_songs_that_keep_failing_are_given_up_after_three_runs(tmp_path):
    bad = EnrichResult(song=song(0), model="m", error="json")
    summaries = [run(tmp_path, FakeDeps(tmp_path, 2, {0: bad})) for _ in range(3)]
    assert [s.gave_up for s in summaries] == [0, 0, 1]
    deps = FakeDeps(tmp_path, 2, {0: bad})
    assert run(tmp_path, deps).songs == 0 and "enrich" not in deps.calls


def vid(i):
    return {"question_id": f"v{i}", "quiz_id": "z", "quiz_title": f"퀴즈{i}", "video_id": f"vid{i}", "answer": f"가수 - 곡{i}"}


def mech3():
    return [{"question_id": "v0", "status": "ok", "why": "", "video_title": "t0", "channel": "c"},
            {"question_id": "v1", "status": "mismatch", "why": "다름", "video_title": "t1", "channel": "c"},
            {"question_id": "v2", "status": "dead", "why": "삭제", "video_title": "", "channel": ""}]


def test_audit_runs_after_aliases_and_counts_new_suspects(tmp_path):
    deps = FakeDeps(tmp_path, 3, videos=[vid(0), vid(1), vid(2)], mech=mech3())
    s = run(tmp_path, deps)
    assert s.status == "succeeded"
    assert (s.audited, s.audit_new_suspects, s.audit_dead) == (3, 2, 1)
    assert (s.audit_new_different, s.audit_new_unsure) == (1, 0)
    assert s.audit_suspect_list[0] == "퀴즈1 · 가수 - 곡1 ↔ t1 (다른 곡)"
    assert s.audit_suspect_list[1] == "퀴즈2 · 가수 - 곡2 ↔ - (영상 없음)"
    assert (tmp_path / "runs" / "auto" / "audit_state.json").exists()
    assert deps.calls.index("audit") > deps.calls.index("enrich")


def test_audit_runs_even_when_no_new_songs(tmp_path):
    save_state(tmp_path / "runs" / "auto" / "state.json", {"a|t0": ["q0"]})
    deps = FakeDeps(tmp_path, 1, videos=[vid(0), vid(1), vid(2)], mech=mech3())
    s = run(tmp_path, deps)
    assert s.status == "succeeded" and s.audited > 0
    assert "enrich" not in deps.calls
    assert (tmp_path / "runs" / "auto-20261216-040000" / "audit.md").exists()


def test_audit_failure_does_not_change_run_status(tmp_path):
    deps = FakeDeps(tmp_path, 3, videos=[vid(0)], mech=mech3(), fail="audit")
    s = run(tmp_path, deps)
    assert (s.status, s.step) == ("succeeded", "state")
    assert "node 폭발" in s.audit_error
    assert set(load_state(tmp_path / "runs" / "auto" / "state.json")) == {f"a|t{i}" for i in range(3)}


def test_audit_skipped_when_run_failed_earlier(tmp_path):
    deps = FakeDeps(tmp_path, 10, {0: result(0, ("하이", "HIGH"))}, fail="apply", videos=[vid(0)], mech=mech3())
    s = run(tmp_path, deps)
    assert s.status == "failed" and "audit" not in deps.calls
