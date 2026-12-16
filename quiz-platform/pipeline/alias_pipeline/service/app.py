"""별칭 자동 실행 API. 127.0.0.1 에서만 띄우고, 모든 요청에 Bearer 토큰을 요구한다.

- POST /runs   : 실행 시작(202 {run_id}). 이미 실행 중이면 409, 최근 20시간 안에 끝난 실행이 있으면 200 {skipped}.
- GET  /runs/{id}: 진행 중이면 status=running 과 단계(step), 끝났으면 RunSummary.
- GET  /health : 서비스·Ollama 상태와 마지막 실행.
실행은 백그라운드 스레드 하나에서 한 번에 하나만 돈다. 실행 중에는 auto/current.json 을 남겨 두고, 서비스가 실행 중에
죽었다면 다음 시작 때 그 실행을 failed(interrupted) 로 기록한다."""
import hmac
import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..auto.run import RunSummary

SKIP_WITHIN = timedelta(hours=20)
DONE_FOR_SKIP = {"succeeded", "needs_review"}   # 검토 필요도 '오늘 할 일은 했다'로 본다(같은 곡을 하루에 여러 번 다시 돌리지 않게)

Runner = Callable[[str, int, Callable[[str], None]], RunSummary]


class RunRequest(BaseModel):
    max_songs: int = Field(300, ge=1, le=1000)
    force: bool = False


def create_app(*, token: str, runner: Runner, runs_dir: Path, clock: Callable[[], datetime] = datetime.now,
               ollama_ok: Callable[[], bool] = lambda: False, ollama_wait: float = 0, ollama_poll: float = 10,
               sleep: Callable[[float], None] = time.sleep) -> FastAPI:
    """ollama_wait: 실행 시작 전 Ollama 가 켜지기를 기다리는 최대 초. 부팅 직후 Ollama 가 서비스보다 늦게 뜨는 경우를 메운다.
    기다려도 꺼져 있으면 그대로 시작하고, 러너가 'Ollama 연결 안 됨' 으로 실패를 기록한다."""
    if len(token) < 16:
        raise ValueError("token too short")
    auto_dir = Path(runs_dir) / "auto"
    runs_log, current_path = auto_dir / "runs.jsonl", auto_dir / "current.json"
    lock = threading.Lock()
    state: dict = {"current": None, "finished": {}}

    def read_log() -> list[dict]:
        if not runs_log.exists():
            return []
        rows = []
        for line in runs_log.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows

    def append_log(s: RunSummary) -> None:
        auto_dir.mkdir(parents=True, exist_ok=True)
        with runs_log.open("a", encoding="utf-8") as f:
            f.write(s.model_dump_json() + "\n")

    # 지난번 서비스가 실행 도중 죽었으면 그 실행을 interrupted 로 남긴다.
    if current_path.exists():
        try:
            stale = RunSummary.model_validate_json(current_path.read_text(encoding="utf-8"))
            stale.status, stale.error, stale.finished_at = "failed", "interrupted", clock().isoformat(timespec="seconds")
            append_log(stale)
        except ValueError:
            pass
        current_path.unlink(missing_ok=True)

    def auth(request: Request) -> None:
        got = request.headers.get("authorization", "")
        if not hmac.compare_digest(got.encode(), f"Bearer {token}".encode()):
            raise HTTPException(status_code=401, detail="unauthorized")

    app = FastAPI(title="alias-pipeline", docs_url=None, redoc_url=None, openapi_url=None,
                  dependencies=[Depends(auth)])

    def worker(s: RunSummary, max_songs: int) -> None:
        def progress(step: str) -> None:
            s.step = step
            current_path.write_text(s.model_dump_json(), encoding="utf-8")
        waited = 0.0
        while waited < ollama_wait and not ollama_ok():
            if waited == 0:
                progress("waiting_ollama")
            sleep(ollama_poll)
            waited += ollama_poll
        try:
            result = runner(s.run_id, max_songs, progress)
        except Exception as e:  # noqa: BLE001 — 러너가 예외를 던져도 기록은 남긴다
            result = s.model_copy(update={"status": "failed", "error": f"{type(e).__name__}: {e}"[:500],
                                          "finished_at": clock().isoformat(timespec="seconds")})
            append_log(result)
        with lock:
            state["finished"][s.run_id] = result
            state["current"] = None
            current_path.unlink(missing_ok=True)

    @app.get("/health")
    def health():
        log = read_log()
        cur = state["current"]
        return {"ok": True, "ollama": bool(ollama_ok()), "running": cur.run_id if cur else None,
                "last_run": log[-1] if log else None}

    @app.post("/runs")
    def start(req: RunRequest):
        with lock:
            cur = state["current"]
            if cur is not None:
                return JSONResponse({"error": "running", "run_id": cur.run_id}, status_code=409)
            now = clock()
            if not req.force:
                for row in reversed(read_log()):
                    if row.get("status") in DONE_FOR_SKIP and row.get("finished_at"):
                        try:
                            done_at = datetime.fromisoformat(row["finished_at"])
                        except ValueError:
                            continue
                        if now - done_at < SKIP_WITHIN:
                            return {"skipped": True, "reason": "recent_success", "last_run_id": row.get("run_id")}
                        break
            s = RunSummary(run_id=f"auto-{now:%Y%m%d-%H%M%S}", status="running", step="queued",
                           started_at=now.isoformat(timespec="seconds"))
            auto_dir.mkdir(parents=True, exist_ok=True)
            current_path.write_text(s.model_dump_json(), encoding="utf-8")
            state["current"] = s
        threading.Thread(target=worker, args=(s, req.max_songs), daemon=True).start()
        return JSONResponse({"run_id": s.run_id}, status_code=202)

    @app.get("/runs/{run_id}")
    def get_run(run_id: str):
        cur = state["current"]
        if cur is not None and cur.run_id == run_id:
            return cur
        if run_id in state["finished"]:
            return state["finished"][run_id]
        for row in reversed(read_log()):
            if row.get("run_id") == run_id:
                return row
        raise HTTPException(status_code=404, detail="not found")

    return app
