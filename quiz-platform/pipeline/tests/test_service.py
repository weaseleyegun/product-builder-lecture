import json
import threading
import time
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from alias_pipeline.auto.run import RunSummary
from alias_pipeline.service.app import create_app

TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}
NOW = datetime(2026, 12, 16, 9, 0, 0)


class Runner:
    def __init__(self, status="succeeded", gate: threading.Event | None = None):
        self.status, self.gate, self.calls = status, gate, []

    def __call__(self, run_id, max_songs, progress):
        self.calls.append((run_id, max_songs))
        progress("enrich")
        if self.gate:
            self.gate.wait(5)
        return RunSummary(run_id=run_id, status=self.status, started_at=NOW.isoformat(), finished_at=NOW.isoformat(), songs=3)


def client(tmp_path, runner, now=NOW):
    return TestClient(create_app(token=TOKEN, runner=runner, runs_dir=tmp_path, clock=lambda: now, ollama_ok=lambda: True))


def wait_done(c, run_id):
    for _ in range(100):
        r = c.get(f"/runs/{run_id}", headers=AUTH).json()
        if r["status"] not in ("queued", "running"):
            return r
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def log(tmp_path, *rows):
    (tmp_path / "auto").mkdir(parents=True, exist_ok=True)
    (tmp_path / "auto" / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_requires_bearer_token(tmp_path):
    c = client(tmp_path, Runner())
    assert c.get("/health").status_code == 401
    assert c.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.post("/runs", json={}).status_code == 401
    r = c.get("/health", headers=AUTH)
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["ollama"] is True
    assert TOKEN not in c.get("/health", headers={"Authorization": "Bearer wrong"}).text


def test_post_runs_starts_and_get_reports_result(tmp_path):
    runner = Runner()
    c = client(tmp_path, runner)
    r = c.post("/runs", json={"max_songs": 5}, headers=AUTH)
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    assert run_id == "auto-20261216-090000"
    done = wait_done(c, run_id)
    assert done["status"] == "succeeded" and done["songs"] == 3
    assert runner.calls == [(run_id, 5)]
    assert c.get("/runs/nope", headers=AUTH).status_code == 404


def test_second_post_while_running_is_409(tmp_path):
    gate = threading.Event()
    c = client(tmp_path, Runner(gate=gate))
    run_id = c.post("/runs", json={}, headers=AUTH).json()["run_id"]
    r = c.post("/runs", json={"force": True}, headers=AUTH)
    assert r.status_code == 409 and r.json() == {"error": "running", "run_id": run_id}
    assert c.get(f"/runs/{run_id}", headers=AUTH).json()["step"] == "enrich"
    gate.set()
    wait_done(c, run_id)


def test_recent_success_is_skipped_unless_force(tmp_path):
    log(tmp_path, {"run_id": "auto-old", "status": "succeeded", "started_at": "x",
                   "finished_at": (NOW - timedelta(hours=19)).isoformat()})
    runner = Runner()
    c = client(tmp_path, runner)
    r = c.post("/runs", json={}, headers=AUTH)
    assert r.status_code == 200 and r.json() == {"skipped": True, "reason": "recent_success", "last_run_id": "auto-old"}
    assert runner.calls == []
    assert c.post("/runs", json={"force": True}, headers=AUTH).status_code == 202


def test_old_or_failed_runs_do_not_skip(tmp_path):
    log(tmp_path,
        {"run_id": "a", "status": "succeeded", "started_at": "x", "finished_at": (NOW - timedelta(hours=21)).isoformat()},
        {"run_id": "b", "status": "failed", "started_at": "x", "finished_at": (NOW - timedelta(hours=1)).isoformat()})
    assert client(tmp_path, Runner()).post("/runs", json={}, headers=AUTH).status_code == 202


def test_stale_running_marked_interrupted_on_startup(tmp_path):
    (tmp_path / "auto").mkdir()
    (tmp_path / "auto" / "current.json").write_text(json.dumps({"run_id": "auto-crashed", "status": "running",
                                                                "started_at": "x", "step": "enrich"}), encoding="utf-8")
    c = client(tmp_path, Runner())
    r = c.get("/runs/auto-crashed", headers=AUTH).json()
    assert (r["status"], r["error"], r["step"]) == ("failed", "interrupted", "enrich")
    assert not (tmp_path / "auto" / "current.json").exists()
    assert c.post("/runs", json={}, headers=AUTH).status_code == 202


def test_max_songs_out_of_range_is_422(tmp_path):
    c = client(tmp_path, Runner())
    assert c.post("/runs", json={"max_songs": 0}, headers=AUTH).status_code == 422
    assert c.post("/runs", json={"max_songs": 1001}, headers=AUTH).status_code == 422


def test_runner_crash_is_recorded_as_failed(tmp_path):
    def boom(run_id, max_songs, progress):
        raise RuntimeError("kaboom")
    c = client(tmp_path, boom)
    run_id = c.post("/runs", json={}, headers=AUTH).json()["run_id"]
    r = wait_done(c, run_id)
    assert r["status"] == "failed" and "kaboom" in r["error"]


def test_run_waits_for_ollama_before_starting(tmp_path):
    # 부팅 직후: Ollama 가 서비스보다 늦게 뜬다. 세 번째 확인에서야 켜졌다면 그때 실행을 시작해야 한다.
    answers, sleeps, runner = iter([False, False, True]), [], Runner()
    c = TestClient(create_app(token=TOKEN, runner=runner, runs_dir=tmp_path, clock=lambda: NOW,
                              ollama_ok=lambda: next(answers), ollama_wait=300, ollama_poll=10, sleep=sleeps.append))
    done = wait_done(c, c.post("/runs", json={}, headers=AUTH).json()["run_id"])
    assert done["status"] == "succeeded"
    assert sleeps == [10, 10]
    assert len(runner.calls) == 1


def test_run_still_starts_when_ollama_never_comes_up(tmp_path):
    # 기다린 뒤에도 꺼져 있으면 그대로 시작한다. 러너가 기존처럼 'Ollama 연결 안 됨' 으로 실패를 기록하고 알린다.
    sleeps, runner = [], Runner()
    c = TestClient(create_app(token=TOKEN, runner=runner, runs_dir=tmp_path, clock=lambda: NOW,
                              ollama_ok=lambda: False, ollama_wait=30, ollama_poll=10, sleep=sleeps.append))
    wait_done(c, c.post("/runs", json={}, headers=AUTH).json()["run_id"])
    assert sleeps == [10, 10, 10]
    assert len(runner.calls) == 1
