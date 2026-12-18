"""별칭 자동 실행 API. 127.0.0.1 에서만 띄우고, 모든 요청에 Bearer 토큰을 요구한다.

- POST /runs   : 실행 시작(202 {run_id}). 이미 실행 중이면 409, 최근 20시간 안에 끝난 실행이 있으면 200 {skipped}.
- GET  /runs/{id}: 진행 중이면 status=running 과 단계(step), 끝났으면 RunSummary.
- POST /generate: P5 생성 한 번(202 {run_id:"gen-..."}). 별칭 실행이든 생성이든 하나라도 돌고 있으면 409, 모르는 kind 는 400.
- POST /promo   : P6 홍보 묶음 한 번(202 {run_id:"promo-..."}). 하나라도 돌고 있으면 409, 홍보 실행기가 없으면 503.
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
from ..generate.run import GenSummary
from ..promo.run import PromoSummary

SKIP_WITHIN = timedelta(hours=20)
DONE_FOR_SKIP = {"succeeded", "needs_review"}   # 검토 필요도 '오늘 할 일은 했다'로 본다(같은 곡을 하루에 여러 번 다시 돌리지 않게)

Runner = Callable[[str, int, Callable[[str], None]], RunSummary]
Generator = Callable[[str, str, bool, Callable[[str], None]], GenSummary]   # (run_id, kind, force, progress)
Promoter = Callable[[str, bool, Callable[[str], None]], PromoSummary]   # (run_id, force, progress)
GEN_KINDS = {"song_quiz", "celeb_photo_quiz"}   # song_quiz 는 매일 실행(노래 다음 연예인 사진), celeb_photo_quiz 는 연예인 사진만


class GenerateRequest(BaseModel):
    kind: str = "song_quiz"
    force: bool = False


class PromoRequest(BaseModel):
    force: bool = False


class RunRequest(BaseModel):
    max_songs: int = Field(300, ge=1, le=1000)
    force: bool = False


def create_app(*, token: str, runner: Runner, runs_dir: Path, clock: Callable[[], datetime] = datetime.now,
               ollama_ok: Callable[[], bool] = lambda: False, ollama_wait: float = 0, ollama_poll: float = 10,
               sleep: Callable[[float], None] = time.sleep, generator: Generator | None = None, promoter: Promoter | None = None,
               scrub: Callable[[str], str] = lambda s: s) -> FastAPI:
    """ollama_wait: 실행 시작 전 Ollama 가 켜지기를 기다리는 최대 초. 부팅 직후 Ollama 가 서비스보다 늦게 뜨는 경우를 메운다.
    기다려도 꺼져 있으면 그대로 시작하고, 러너가 'Ollama 연결 안 됨' 으로 실패를 기록한다."""
    if len(token) < 16:
        raise ValueError("token too short")
    auto_dir = Path(runs_dir) / "auto"
    runs_log, current_path = auto_dir / "runs.jsonl", auto_dir / "current.json"
    gen_log = auto_dir / "gen_runs.jsonl"   # 생성 실행 기록(run_generate 가 쓴다). 별칭 runs.jsonl 과 섞지 않는다
    promo_log = auto_dir / "promo_runs.jsonl"   # 홍보 실행 기록(run_promo 가 쓴다)
    lock = threading.Lock()
    state: dict = {"current": None, "finished": {}}

    def read_log(path: Path = runs_log) -> list[dict]:
        if not path.exists():
            return []
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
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

    def wait_ollama(progress: Callable[[str], None]) -> None:
        waited = 0.0
        while waited < ollama_wait and not ollama_ok():
            if waited == 0:
                progress("waiting_ollama")
            sleep(ollama_poll)
            waited += ollama_poll

    def worker(s: RunSummary, max_songs: int) -> None:
        def progress(step: str) -> None:
            s.step = step
            current_path.write_text(s.model_dump_json(), encoding="utf-8")
        wait_ollama(progress)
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

    def gen_worker(s: GenSummary, kind: str, force: bool) -> None:
        def progress(step: str) -> None:
            s.step = step   # 진행은 메모리에만 둔다(서비스가 죽으면 생성 실행은 기록 없이 사라지고 다음 실행이 다시 한다)
        wait_ollama(progress)
        try:
            result = generator(s.run_id, kind, force, progress)
        except Exception as e:  # noqa: BLE001 — 생성기가 예외를 던져도 실패 기록은 gen_runs.jsonl 에 남긴다(별칭 기록은 건드리지 않는다)
            result = s.model_copy(update={"status": "failed", "step": s.step, "finished_at": clock().isoformat(timespec="seconds"),
                                          "error": scrub(f"{type(e).__name__}: {e}")[:500]})
            auto_dir.mkdir(parents=True, exist_ok=True)
            with gen_log.open("a", encoding="utf-8") as f:
                f.write(result.model_dump_json() + "\n")
        with lock:
            state["finished"][s.run_id] = result
            state["current"] = None

    def promo_worker(s: PromoSummary, force: bool) -> None:
        def progress(step: str) -> None:
            s.step = step   # 홍보에는 LLM 이 없어 Ollama 를 기다리지 않는다
        try:
            result = promoter(s.run_id, force, progress)   # 정상 종료 기록은 run_promo 가 이미 남겼다
        except Exception as e:  # noqa: BLE001 — 실행기가 예외를 던질 때만 여기서 실패 기록을 남긴다
            result = s.model_copy(update={"status": "failed", "finished_at": clock().isoformat(timespec="seconds"),
                                          "error": scrub(f"{type(e).__name__}: {e}")[:500]})
            auto_dir.mkdir(parents=True, exist_ok=True)
            with promo_log.open("a", encoding="utf-8") as f:
                f.write(result.model_dump_json() + "\n")
        with lock:
            state["finished"][s.run_id] = result
            state["current"] = None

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

    @app.post("/generate")
    def generate(req: GenerateRequest):
        if req.kind not in GEN_KINDS:
            return JSONResponse({"error": "unknown_kind", "kind": req.kind}, status_code=400)
        if generator is None:
            return JSONResponse({"error": "generator_not_configured"}, status_code=503)
        with lock:
            cur = state["current"]
            if cur is not None:
                return JSONResponse({"error": "running", "run_id": cur.run_id}, status_code=409)
            now = clock()
            s = GenSummary(run_id=f"gen-{now:%Y%m%d-%H%M%S}", status="running", step="queued", kind=req.kind,
                           started_at=now.isoformat(timespec="seconds"))
            state["current"] = s
        threading.Thread(target=gen_worker, args=(s, req.kind, req.force), daemon=True).start()
        return JSONResponse({"run_id": s.run_id}, status_code=202)

    @app.post("/promo")
    def promo(req: PromoRequest):
        if promoter is None:
            return JSONResponse({"error": "promoter_not_configured"}, status_code=503)
        with lock:
            cur = state["current"]
            if cur is not None:
                return JSONResponse({"error": "running", "run_id": cur.run_id}, status_code=409)
            now = clock()
            s = PromoSummary(run_id=f"promo-{now:%Y%m%d-%H%M%S}", status="running", step="queued",
                             started_at=now.isoformat(timespec="seconds"))
            state["current"] = s
        threading.Thread(target=promo_worker, args=(s, req.force), daemon=True).start()
        return JSONResponse({"run_id": s.run_id}, status_code=202)

    @app.get("/runs/{run_id}")
    def get_run(run_id: str):
        cur = state["current"]
        if cur is not None and cur.run_id == run_id:
            return cur
        if run_id in state["finished"]:
            return state["finished"][run_id]
        path = gen_log if run_id.startswith("gen-") else promo_log if run_id.startswith("promo-") else runs_log
        for row in reversed(read_log(path)):
            if row.get("run_id") == run_id:
                return row
        raise HTTPException(status_code=404, detail="not found")

    return app
