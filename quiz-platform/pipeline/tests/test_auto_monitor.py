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


def test_report_has_generation_section_with_streak(tmp_path):
    from alias_pipeline.generate.state import GenEntry, GenState, save_state
    auto = tmp_path / "auto"
    auto.mkdir()
    entries = [GenEntry(quiz_id=f"q{i}", title=f"t{i}", created_at=f"2026-12-{i + 1:02d}T05:00:00", machine_ok=True,
                        outcome="as_is") for i in range(3)]
    entries.append(GenEntry(quiz_id="q9", title="t9", created_at="2026-12-10T05:00:00", machine_ok=False, outcome="edited"))
    entries.append(GenEntry(quiz_id="q10", title="t10", created_at="2026-12-11T05:00:00", machine_ok=True))
    save_state(auto / "generate_state.json", GenState(entries=entries))
    (auto / "generate_config.json").write_text(json.dumps({"auto_publish": {"song_quiz": False}}), encoding="utf-8")
    rows = [
        {"run_id": "gen-1", "status": "succeeded", "kind": "song_quiz", "started_at": "2026-12-14T05:00:00", "title": "A",
         "songs": 30, "machine_ok": True, "attempts": [{"stage_failed": "video"}, {"stage_failed": None}]},
        {"run_id": "gen-2", "status": "failed", "kind": "song_quiz", "started_at": "2026-12-15T05:00:00", "error": "x",
         "attempts": [{"stage_failed": "evidence"}, {"stage_failed": "video"}],
         "unpublish_failed": ["qa"], "switch_disabled": "자동 공개 퀴즈 q1 가 as_is → edited", "unpublished": ["qb"]},
    ]
    (auto / "gen_runs.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    md = write_report(tmp_path, None).read_text(encoding="utf-8")
    assert "## 생성" in md
    assert "gen-1" in md and "gen-2" in md
    assert "video 2" in md and "evidence 1" in md          # 단계별 탈락 합계
    assert "기계 판정 ok" in md and "80%" in md             # 4 of 5
    assert "as_is 3" in md and "edited 1" in md and "pending 1" in md
    assert "3 / 20" in md                                   # 기계 ok 만 센 연속 수
    assert "대기 1" in md and "OFF" in md
    assert "내리지 못한 퀴즈: qa" in md and "자동 공개 꺼짐" in md and "내린 퀴즈: qb" in md


def test_report_without_generation_has_no_section(tmp_path):
    (tmp_path / "auto").mkdir()
    assert "## 생성" not in write_report(tmp_path, None).read_text(encoding="utf-8")


def test_malformed_generation_row_does_not_stop_report(tmp_path):
    auto = tmp_path / "auto"
    auto.mkdir()
    bad = {"run_id": "gen-x", "status": "failed", "attempts": 5, "unpublish_failed": 7}
    (auto / "gen_runs.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
    md = write_report(tmp_path, None).read_text(encoding="utf-8")
    assert "생성 섹션 읽기 실패: TypeError" in md and "## 점검" in md


# ---- P6 홍보·유입 ----
def _promo_rows(n):
    return [{"run_id": f"promo-2026121{i}-090000", "status": "succeeded" if i % 2 else "skipped", "started_at": f"2026-12-1{i}T09:00:00",
             "videos": ["A1.mp4", "B1.mp4"][: i % 3], "short": ["B: 곡 부족"] if i == 3 else []} for i in range(n)]


def test_promo_section_lists_runs_and_ref_table(tmp_path):
    auto = tmp_path / "auto"
    auto.mkdir()
    (auto / "promo_runs.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in _promo_rows(9)), encoding="utf-8")
    stats = {"generated_at": "2026-12-17T01:00:00Z", "rows": [
        {"ref": "small", "plays7": 1, "sessions7": 1, "plays28": 5, "sessions28": 2},
        {"ref": "(none)", "plays7": 9, "sessions7": 4, "plays28": 90, "sessions28": 30},
        {"ref": "yt-a1", "plays7": 3, "sessions7": 2, "plays28": 40, "sessions28": 10}]}
    (auto / "ref_stats.json").write_text(json.dumps(stats), encoding="utf-8")
    md = write_report(tmp_path, None).read_text(encoding="utf-8")
    assert "## 홍보·유입" in md
    assert "| 출처 | 7일 플레이 | 7일 세션 | 28일 플레이 | 28일 세션 |" in md
    assert "2026-12-17T01:00:00Z" in md
    assert md.index("(출처 없음)") < md.index("yt-a1") < md.index("small")
    assert "(none)" not in md
    assert md.count("promo-2026121") == 7   # 최근 7개만
    assert "B: 곡 부족" in md
    assert md.index("## 홍보·유입") < md.index("지표 뜻은")


def test_promo_section_absent_without_data(tmp_path):
    (tmp_path / "auto").mkdir()
    assert "## 홍보·유입" not in write_report(tmp_path, None).read_text(encoding="utf-8")


def test_broken_promo_log_does_not_break_report(tmp_path):
    auto = tmp_path / "auto"
    auto.mkdir()
    (auto / "promo_runs.jsonl").write_text(json.dumps({"run_id": "promo-x", "videos": 5, "short": 7}) + "\n", encoding="utf-8")
    (auto / "ref_stats.json").write_text("{not json", encoding="utf-8")
    md = write_report(tmp_path, None).read_text(encoding="utf-8")
    assert "## 점검" in md
