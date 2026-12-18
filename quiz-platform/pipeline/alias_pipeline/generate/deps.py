"""운영용 GenDeps: Node CLI(scripts/gen_song_quiz.mjs), Ollama, 근거용 Http 를 실제로 부른다.

Node 호출은 별칭 파이프라인의 `LocalDeps._node` 를 그대로 쓴다(고정 인자 목록, shell=False, 시간 제한, .dev.vars 값 가리기).
입력·출력 JSON 은 실행 폴더에 남긴다. 관리자 로그인은 Node CLI 가 .dev.vars 에서 직접 하므로 여기 파일에는 비밀값이 없다."""
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..auto.deps import LocalDeps, read_dev_vars
from ..config import CACHE_DIR, DEFAULT_MODEL, GEN_GEMINI_MODELS, OLLAMA_URL, REPO

CLI = "scripts/gen_song_quiz.mjs"
TIMEOUTS = {"resolve": 1800, "assemble": 120, "submit": 300, "status": 600, "unpublish": 120, "export": 600,
            "upload": 600, "validate": 120}
# 위키데이터·커먼즈용 클라이언트 이름. 위키미디어 로봇 정책상 연락처(사이트 주소)가 없으면 403 이다. 이메일은 넣지 않는다
IMAGE_UA = "QuizRankImageCuration/1.0 (https://quiz-rank.com)"


def gemini_key(repo: Path) -> str:
    """GEMINI_API_KEY 를 환경변수 → quiz-platform/.dev.vars → products/.env 순으로 찾는다. 값은 어디에도 출력하지 않는다."""
    repo = Path(repo)
    return (os.environ.get("GEMINI_API_KEY")
            or read_dev_vars(repo / ".dev.vars").get("GEMINI_API_KEY")
            or read_dev_vars(repo.parent / ".env").get("GEMINI_API_KEY")
            or "")


class LocalGenDeps(LocalDeps):
    def __init__(self, repo: Path = REPO, *, run: Callable = subprocess.run, secrets: list[str] | None = None,
                 model: str = DEFAULT_MODEL, log: Callable[[str], None] = lambda m: None):
        super().__init__(repo, run=run, secrets=secrets, model=model, log=log)
        self._http = None
        self._gemini_key = gemini_key(self.repo)
        if self._gemini_key:
            self.secrets.append(self._gemini_key)  # 실패 메시지에 키가 섞여도 *** 로 가린다

    def now(self) -> datetime:
        return datetime.now()

    def scrub(self, text: str) -> str:
        return self._scrub(text)

    def llm(self):
        """키가 있으면 Gemini(생성만), 없으면 로컬 Ollama. 별칭 실행은 이 함수를 쓰지 않아 계속 Ollama 다."""
        if self._gemini_key:
            from ..llm.gemini import GeminiClient
            return GeminiClient(GEN_GEMINI_MODELS[0], api_key=self._gemini_key, fallback_models=GEN_GEMINI_MODELS[1:])
        from ..llm.ollama import OllamaClient
        return OllamaClient(self.model, base_url=OLLAMA_URL)

    def http(self):
        # 캐시는 별칭 파이프라인과 같은 곳. 트렌드는 fetch_trends 가 날짜를 요청 변수에 넣어 날마다 새로 받는다.
        if self._http is None:
            from ..evidence.http import Http
            self._http = Http(cache_dir=CACHE_DIR)
        return self._http

    def targets_file(self) -> Path:
        """별칭 실행이 내보낸 대상 파일. 없으면 한 번 내보낸다."""
        p = self.repo / "docs" / "private" / "alias_targets.json"
        if not p.exists():
            self._node("export", ["scripts/alias_targets.mjs"], timeout=TIMEOUTS["export"])
        return p

    def _image_client(self):
        if getattr(self, "_img_client", None) is None:
            import httpx
            self._img_client = httpx.Client(headers={"User-Agent": IMAGE_UA}, timeout=60.0, follow_redirects=True)
        return self._img_client

    def _fetch(self, url: str, params: dict | None = None):
        """429·5xx 는 5초 쉬고 한 번만 다시. 그 밖의 오류 응답은 바로 예외(연예인 퀴즈는 그 주제·사람만 건너뛴다)."""
        import time
        last = None
        for attempt in range(2):
            r = self._image_client().get(url, params=params)
            if r.status_code == 200:
                return r
            last = r.status_code
            if (r.status_code == 429 or r.status_code >= 500) and attempt == 0:
                time.sleep(5)
                continue
            break
        raise RuntimeError(f"HTTP {last}: {url[:80]}")

    def get_json(self, url: str, params: dict) -> Any:
        """연예인 사진 퀴즈: 위키데이터 SPARQL·커먼즈 API(키 없음)."""
        return self._fetch(url, params).json()

    def get_bytes(self, url: str) -> bytes:
        return self._fetch(url).content

    def person_cutter(self):
        """연예인 사진 검사용 사람 누끼 함수. 사람 후보 모델(promo.models CANDIDATES['people']) 파일이 하나도 없으면 None.
        모델 폴더는 PROMO_MODEL_DIR(환경변수 → .dev.vars, 기본 ~/.quizrank-models). 절대 내려받지 않는다."""
        try:
            from ..promo.models import load_cutter, people_model_present
            root = os.environ.get("PROMO_MODEL_DIR") or read_dev_vars(self.repo / ".dev.vars").get("PROMO_MODEL_DIR")
            return load_cutter(root) if people_model_present(root) else None
        except Exception:  # noqa: BLE001
            return None

    def node(self, cmd: str, payload: Any, out_dir: Path, *, cli: str = CLI) -> Any:
        """`node <cli> <cmd> <in.json> <out.json>`. cli 기본값은 생성 CLI(홍보는 scripts/promo_pool.mjs 를 넘긴다)."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        inp, outp = out_dir / f"{cmd}-in.json", out_dir / f"{cmd}-out.json"
        inp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        self._node(cmd, [cli, cmd, str(inp), str(outp)], timeout=TIMEOUTS.get(cmd, 600))
        return json.loads(outp.read_text(encoding="utf-8"))
