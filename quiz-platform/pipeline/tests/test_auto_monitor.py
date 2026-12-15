import json

from alias_pipeline.auto.monitor import build_report, write_report
from alias_pipeline.auto.run import run_auto
from test_auto_run import FakeDeps


def run(rid, status="succeeded", step="state", **kw):
    d = {"run_id": rid, "status": status, "step": step, "started_at": "2026-12-15T04:00:00", "songs": 10, "high_songs": 2,
         "applied": 2, "low_review": 1, "errors": 0, "gave_up": 0, "latency_mean_s": 3.0, "latency_p95_s": 8.0}
    d.update(kw)
    return d


def test_build_report_shows_recent_runs_and_totals():
    runs = [run("auto-1"), run("auto-2", "needs_review"), run("auto-3", "failed", step="apply", songs=0, applied=0)]
    md = build_report(runs, songs_done=20, songs_total=100, open_suspects=0, dead_open=0)
    for rid in ("auto-1", "auto-2", "auto-3"):
        assert rid in md
    assert "반영 문제 누적" in md
    assert "needs_review 1" in md
    assert "apply 1" in md
    assert "남은 곡" in md and "80" in md
    assert "docs/alias-pipeline-ops-guide.md" in md


def test_build_report_handles_no_runs():
    md = build_report([], songs_done=0, songs_total=0, open_suspects=0, dead_open=0)
    assert "실행 기록 없음" in md


def test_build_report_old_lines_and_unknown_total_and_llm_ratio():
    old = {"run_id": "old", "status": "succeeded", "started_at": "2026-12-14T04:00:00", "songs": 5, "applied": 1}
    md = build_report([old], songs_done=3, songs_total=None, open_suspects=0, dead_open=0)
    assert "알 수 없음" in md and "(근사)" in md
    r = [run("a", audit_new_suspects=3, audit_dead=1, audit_llm_cleared=2)]
    md = build_report(r, songs_done=1, songs_total=2, open_suspects=4, dead_open=1)
    assert "50%" in md  # 2 / (2 + (3-1))


def test_run_auto_writes_report(tmp_path):
    run_auto(FakeDeps(tmp_path, 2), runs_dir=tmp_path / "runs", run_id="auto-t1")
    assert (tmp_path / "runs" / "auto" / "report.md").exists()


def test_report_failure_does_not_break_run(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr("alias_pipeline.auto.run.write_report", boom)
    s = run_auto(FakeDeps(tmp_path, 2), runs_dir=tmp_path / "runs", run_id="auto-t2")
    assert s.run_id == "auto-t2"
    lines = (tmp_path / "runs" / "auto" / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[-1])["run_id"] == "auto-t2"


def test_report_counts_only_open_suspects_still_in_targets(tmp_path):
    auto = tmp_path / "runs" / "auto"
    auto.mkdir(parents=True)
    rec = lambda v: {"video_id": "v", "answer": "a", "checked_at": "2026-12-15T04:00:00", "verdict": v}
    (auto / "audit_state.json").write_text(json.dumps(
        {"q1": rec("different"), "q2": rec("dead"), "q3": rec("different")}), encoding="utf-8")
    t = tmp_path / "t.json"
    t.write_text(json.dumps({"songs": [], "videos": [{"question_id": "q1"}, {"question_id": "q2"}]}), encoding="utf-8")
    md = write_report(tmp_path / "runs", t).read_text(encoding="utf-8")
    assert "열린 의심: 2" in md and "영상 없음(열린 것 중): 1" in md
    md = write_report(tmp_path / "runs", tmp_path / "missing.json").read_text(encoding="utf-8")
    assert "열린 의심: 3" in md  # 대상 파일이 없으면 전부 센다
