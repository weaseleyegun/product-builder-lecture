"""python -m alias_pipeline.service  → 127.0.0.1:8765 에서 별칭 자동 실행 API 를 띄운다.

.dev.vars 의 PIPELINE_TOKEN(16자 이상)이 필요하다. 창 없이(pythonw) 띄우면 출력은 alias-runs/auto/service.log 로 간다."""
import sys

HOST, PORT = "127.0.0.1", 8765
OLLAMA_WAIT_S = 300   # 부팅 직후 Ollama 가 늦게 뜨는 것을 기다리는 최대 시간(5분)


def build_promoter(repo, runs_dir, *, log=print):
    """POST /promo 가 부르는 실행기를 만든다: (run_id, force, progress) -> PromoSummary. 서버·실제 실행 없이 시험할 수 있게 분리."""
    from ..promo.deps import LocalPromoDeps
    from ..promo.run import run_promo

    promo_deps = LocalPromoDeps(repo, log=log)

    def promoter(run_id, force, progress):
        return run_promo(promo_deps, runs_dir=runs_dir, run_id=run_id, force=force, progress=progress)

    return promoter


def build_generator(gen_deps, runs_dir):
    """POST /generate 가 부르는 생성기: (run_id, kind, force, progress) -> GenSummary.
    song_quiz(n8n 매일 호출)는 노래 퀴즈 다음에 연예인 사진 퀴즈까지(run_daily), celeb_photo_quiz 는 연예인 사진만."""
    from ..generate import celeb
    from ..generate import run as gen_run

    def generator(run_id, kind, force, progress):
        if kind == celeb.CELEB:
            return celeb.run_celeb(gen_deps, runs_dir=runs_dir, run_id=run_id, force=force, progress=progress)
        return gen_run.run_daily(gen_deps, runs_dir=runs_dir, run_id=run_id, force=force, progress=progress)

    return generator


def main() -> int:
    from ..config import OLLAMA_URL, REPO, RUNS_DIR
    from ..auto.deps import LocalDeps, read_dev_vars

    log_dir = RUNS_DIR / "auto"
    log_dir.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:      # pythonw: 콘솔이 없다
        f = open(log_dir / "service.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or f
        sys.stderr = sys.stderr or f

    token = read_dev_vars(REPO / ".dev.vars").get("PIPELINE_TOKEN", "")
    if len(token) < 16:
        print(".dev.vars 에 PIPELINE_TOKEN(16자 이상)이 필요합니다.", file=sys.stderr)
        return 1

    import httpx
    import uvicorn

    from ..auto.run import run_auto
    from .app import create_app

    def ollama_ok() -> bool:
        try:
            return httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3).status_code == 200
        except httpx.HTTPError:
            return False

    def runner(run_id, max_songs, progress):
        return run_auto(LocalDeps(REPO, log=print), runs_dir=RUNS_DIR, run_id=run_id, max_songs=max_songs, progress=progress)

    from ..generate.deps import LocalGenDeps

    gen_deps = LocalGenDeps(REPO, log=print)
    generator = build_generator(gen_deps, RUNS_DIR)

    app = create_app(token=token, runner=runner, runs_dir=RUNS_DIR, ollama_ok=ollama_ok,
                     ollama_wait=OLLAMA_WAIT_S, generator=generator, promoter=build_promoter(REPO, RUNS_DIR, log=print), scrub=gen_deps.scrub)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
