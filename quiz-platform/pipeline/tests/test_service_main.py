import time
from datetime import datetime

from fastapi.testclient import TestClient

from alias_pipeline.promo.run import PromoSummary
from alias_pipeline.service import __main__ as entry
from alias_pipeline.service.app import create_app

TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_build_promoter_wires_deps_and_run_promo(tmp_path, monkeypatch):
    seen = {}

    def fake_run(deps, **kw):
        seen["deps"], seen["kw"] = deps, kw
        return PromoSummary(run_id=kw["run_id"], status="succeeded", started_at="2026-12-17T09:00:00")

    monkeypatch.setattr("alias_pipeline.promo.run.run_promo", fake_run)
    logs = []
    promoter = entry.build_promoter(tmp_path, tmp_path / "runs", log=logs.append)   # LocalPromoDeps 를 main 과 같은 인자로 만든다
    steps = []
    out = promoter("promo-1", True, steps.append)
    assert out.status == "succeeded"
    assert type(seen["deps"]).__name__ == "LocalPromoDeps" and seen["deps"].repo == tmp_path
    assert seen["kw"] == {"runs_dir": tmp_path / "runs", "run_id": "promo-1", "force": True, "progress": steps.append}


def test_app_with_built_promoter_answers_post_promo(tmp_path, monkeypatch):
    monkeypatch.setattr("alias_pipeline.promo.run.run_promo", lambda deps, **kw: PromoSummary(
        run_id=kw["run_id"], status="succeeded", started_at="2026-12-17T09:00:00", videos=["A1.mp4"]))
    app = create_app(token=TOKEN, runner=lambda *a: None, runs_dir=tmp_path, clock=datetime.now,
                     promoter=entry.build_promoter(tmp_path, tmp_path))
    c = TestClient(app)
    r = c.post("/promo", json={}, headers=AUTH)
    assert r.status_code == 202
    for _ in range(100):
        got = c.get(f"/runs/{r.json()['run_id']}", headers=AUTH).json()
        if got["status"] != "running":
            break
        time.sleep(0.02)
    assert got["status"] == "succeeded" and got["videos"] == ["A1.mp4"]
