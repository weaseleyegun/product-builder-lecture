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


# ---- P5 생성 ----
from alias_pipeline.generate.run import GenSummary  # noqa: E402


class Gen:
    def __init__(self, log_path, gate: threading.Event | None = None, boom: str | None = None):
        self.log_path, self.gate, self.boom, self.calls = log_path, gate, boom, []

    def __call__(self, run_id, kind, force, progress):
        self.calls.append((run_id, kind, force))
        progress("topic1")
        if self.gate:
            self.gate.wait(5)
        if self.boom:
            raise RuntimeError(self.boom)
        s = GenSummary(run_id=run_id, status="succeeded", kind=kind, started_at=NOW.isoformat(), finished_at=NOW.isoformat(),
                       title="테스트 퀴즈", songs=30, machine_ok=True)
        gen_log = self.log_path
        gen_log.parent.mkdir(parents=True, exist_ok=True)
        with gen_log.open("a", encoding="utf-8") as f:   # run_generate 가 하는 일을 흉내낸다
            f.write(s.model_dump_json() + "\n")
        return s



def GL(tmp_path):
    return tmp_path / "auto" / "gen_runs.jsonl"


def gen_client(tmp_path, generator, runner=None):
    return TestClient(create_app(token=TOKEN, runner=runner or Runner(), runs_dir=tmp_path, clock=lambda: NOW,
                                 ollama_ok=lambda: True, generator=generator))


def test_post_generate_runs_generator_and_get_reports_it(tmp_path):
    gate = threading.Event()
    gen = Gen(GL(tmp_path), gate=gate)
    c = gen_client(tmp_path, gen)
    r = c.post("/generate", json={"kind": "song_quiz", "force": True}, headers=AUTH)
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    assert run_id == "gen-20261216-090000"
    live = c.get(f"/runs/{run_id}", headers=AUTH).json()
    assert live["status"] == "running" and live["step"] == "topic1"
    gate.set()
    done = wait_done(c, run_id)
    assert done["status"] == "succeeded" and done["title"] == "테스트 퀴즈"
    assert gen.calls == [(run_id, "song_quiz", True)]
    # 서비스 재시작 뒤에도 gen_runs.jsonl 에서 찾는다
    c2 = gen_client(tmp_path, Gen(GL(tmp_path)))
    assert c2.get(f"/runs/{run_id}", headers=AUTH).json()["title"] == "테스트 퀴즈"
    assert not (tmp_path / "auto" / "runs.jsonl").exists()


def test_generate_while_alias_run_is_409(tmp_path):
    gate = threading.Event()
    c = gen_client(tmp_path, Gen(GL(tmp_path)), runner=Runner(gate=gate))
    alias_id = c.post("/runs", json={}, headers=AUTH).json()["run_id"]
    r = c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH)
    assert r.status_code == 409 and r.json() == {"error": "running", "run_id": alias_id}
    gate.set()
    wait_done(c, alias_id)


def test_alias_run_while_generate_is_409(tmp_path):
    gate = threading.Event()
    c = gen_client(tmp_path, Gen(GL(tmp_path), gate=gate))
    gen_id = c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH).json()["run_id"]
    r = c.post("/runs", json={"force": True}, headers=AUTH)
    assert r.status_code == 409 and r.json()["run_id"] == gen_id
    gate.set()
    wait_done(c, gen_id)


def test_unknown_kind_is_400(tmp_path):
    gen = Gen(GL(tmp_path))
    c = gen_client(tmp_path, gen)
    assert c.post("/generate", json={"kind": "movie_quiz"}, headers=AUTH).status_code == 400
    assert gen.calls == []
    assert c.post("/generate", json={"kind": "song_quiz"}).status_code == 401


def test_generate_failure_does_not_touch_runs_jsonl(tmp_path):
    c = gen_client(tmp_path, Gen(GL(tmp_path), boom="kaboom " + "x" * 600))
    run_id = c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH).json()["run_id"]
    r = wait_done(c, run_id)
    assert r["status"] == "failed" and "kaboom" in r["error"] and len(r["error"]) <= 500
    rows = [json.loads(x) for x in (tmp_path / "auto" / "gen_runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["run_id"] == run_id and rows[-1]["status"] == "failed"
    assert not (tmp_path / "auto" / "runs.jsonl").exists()
    assert c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH).status_code == 202   # 슬롯이 풀렸다


def test_generate_without_generator_is_503(tmp_path):
    c = client(tmp_path, Runner())
    assert c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH).status_code == 503


def test_generate_waits_for_ollama(tmp_path):
    answers, sleeps, gen = iter([False, True]), [], Gen(GL(tmp_path))
    c = TestClient(create_app(token=TOKEN, runner=Runner(), runs_dir=tmp_path, clock=lambda: NOW, generator=gen,
                              ollama_ok=lambda: next(answers), ollama_wait=300, ollama_poll=10, sleep=sleeps.append))
    wait_done(c, c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH).json()["run_id"])
    assert sleeps == [10] and len(gen.calls) == 1


# ---- P6 홍보 ----
from alias_pipeline.promo.run import PromoSummary  # noqa: E402


class Promo:
    def __init__(self, gate: threading.Event | None = None, boom: str | None = None):
        self.gate, self.boom, self.calls = gate, boom, []

    def __call__(self, run_id, force, progress):
        self.calls.append((run_id, force))
        progress("pool")
        if self.gate:
            self.gate.wait(5)
        if self.boom:
            raise RuntimeError(self.boom)
        return PromoSummary(run_id=run_id, status="succeeded", started_at=NOW.isoformat(), finished_at=NOW.isoformat(),
                            videos=["A1.mp4"])


def promo_client(tmp_path, promoter, generator=None, runner=None):
    return TestClient(create_app(token=TOKEN, runner=runner or Runner(), runs_dir=tmp_path, clock=lambda: NOW,
                                 ollama_ok=lambda: True, generator=generator, promoter=promoter))


def test_promo_returns_202_and_finishes(tmp_path):
    gate = threading.Event()
    p = Promo(gate=gate)
    c = promo_client(tmp_path, p)
    r = c.post("/promo", json={"force": True}, headers=AUTH)
    assert r.status_code == 202 and r.json()["run_id"] == "promo-20261216-090000"
    run_id = r.json()["run_id"]
    live = c.get(f"/runs/{run_id}", headers=AUTH).json()
    assert live["status"] == "running" and live["step"] == "pool"
    gate.set()
    done = wait_done(c, run_id)
    assert done["status"] == "succeeded" and done["videos"] == ["A1.mp4"]
    assert p.calls == [(run_id, True)]


def test_promo_conflicts_with_running_generate(tmp_path):
    gate = threading.Event()
    c = promo_client(tmp_path, Promo(), generator=Gen(GL(tmp_path), gate=gate))
    gen_id = c.post("/generate", json={"kind": "song_quiz"}, headers=AUTH).json()["run_id"]
    r = c.post("/promo", json={}, headers=AUTH)
    assert r.status_code == 409 and r.json()["error"] == "running"
    gate.set()
    wait_done(c, gen_id)


def test_promo_exception_releases_lock_and_logs_failure(tmp_path):
    c = promo_client(tmp_path, Promo(boom="kaboom " + "x" * 600))
    run_id = c.post("/promo", json={}, headers=AUTH).json()["run_id"]
    r = wait_done(c, run_id)
    assert r["status"] == "failed" and "kaboom" in r["error"] and len(r["error"]) <= 500
    rows = [json.loads(x) for x in (tmp_path / "auto" / "promo_runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["run_id"] == run_id and rows[0]["status"] == "failed"
    assert not (tmp_path / "auto" / "runs.jsonl").exists()
    assert c.post("/promo", json={}, headers=AUTH).status_code == 202


def test_promo_without_promoter_is_503(tmp_path):
    c = client(tmp_path, Runner())
    assert c.post("/promo", json={}, headers=AUTH).status_code == 503
    assert c.post("/promo", json={}).status_code == 401


def test_get_run_finds_promo_from_log(tmp_path):
    (tmp_path / "auto").mkdir(parents=True)
    row = PromoSummary(run_id="promo-20261215-090000", status="succeeded", started_at=NOW.isoformat(), community="refX")
    (tmp_path / "auto" / "promo_runs.jsonl").write_text(row.model_dump_json() + "\n", encoding="utf-8")
    c = promo_client(tmp_path, Promo())
    assert c.get("/runs/promo-20261215-090000", headers=AUTH).json()["community"] == "refX"
    assert c.get("/runs/promo-nope", headers=AUTH).status_code == 404
