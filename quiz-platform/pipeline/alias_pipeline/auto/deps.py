"""운영용 Deps: Node CLI(대상 내보내기·반영·검증·되돌리기 SQL)와 Ollama 별칭 생성을 실제로 부른다.

- Node 는 고정 인자 목록으로만 부른다(shell=False). 사용자 입력을 명령에 넣지 않는다.
- 관리자 비밀번호 등은 Node CLI 가 .dev.vars 에서 직접 읽는다. 여기서는 실패 메시지에서 그 값들을 *** 로 가릴 때만 쓴다."""
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..config import CACHE_DIR, DEFAULT_MODEL, OLLAMA_URL, REPO
from ..models import Song
from .run import StepFailed

TAIL = 500
TIMEOUTS = {"export": 600, "apply": 1800, "verify": 1800, "rollback": 300, "audit": 3600}


def read_dev_vars(path: Path) -> dict[str, str]:
    out = {}
    path = Path(path)
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class LocalDeps:
    def __init__(self, repo: Path = REPO, *, run: Callable = subprocess.run, secrets: list[str] | None = None,
                 model: str = DEFAULT_MODEL, log: Callable[[str], None] = lambda m: None):
        self.repo, self._run, self.model, self.log = Path(repo), run, model, log
        if secrets is None:
            secrets = [v for k, v in read_dev_vars(self.repo / ".dev.vars").items()
                       if any(w in k for w in ("PASSWORD", "TOKEN", "KEY", "SECRET", "WEBHOOK"))]
        self.secrets = [s for s in secrets if len(s) >= 4]
        self.targets_path: Path | None = None

    def now(self) -> datetime:
        return datetime.now()

    def _scrub(self, text: str) -> str:
        for s in self.secrets:
            text = text.replace(s, "***")
        return text

    def _node(self, step: str, args: list[str], *, ok_codes=(0,), timeout: int | None = None) -> subprocess.CompletedProcess:
        try:
            p = self._run(["node", *args], cwd=str(self.repo), shell=False, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout or TIMEOUTS.get(step, 600))
        except subprocess.TimeoutExpired:
            raise StepFailed(step, "시간 초과") from None
        except OSError as e:
            raise StepFailed(step, self._scrub(f"node 실행 실패: {e}")) from None
        if p.returncode not in ok_codes:
            tail = ((p.stderr or "") + "\n" + (p.stdout or "")).strip()[-TAIL:]
            raise StepFailed(step, self._scrub(f"exit {p.returncode}: {tail}"))
        return p

    def export_targets(self) -> Path:
        self._node("export", ["scripts/alias_targets.mjs"])
        self.targets_path = self.repo / "docs" / "private" / "alias_targets.json"
        return self.targets_path

    def enrich(self, targets: list[Song], out_dir: Path) -> dict:
        from ..evidence.http import Http
        from ..llm.ollama import OllamaClient
        from ..pipeline import load_known_titles, run_enrich
        known = load_known_titles(self.targets_path) if self.targets_path else None
        return run_enrich(targets, OllamaClient(self.model, base_url=OLLAMA_URL), Http(cache_dir=CACHE_DIR), Path(out_dir),
                          known_titles=known, retry_errors=True, log=self.log)

    def apply(self, out_dir: Path, *, apply: bool, approve: Path | None) -> dict:
        args = ["scripts/alias_apply.mjs", str(out_dir), "--live"]
        if approve is not None:
            args += ["--approve", str(approve)]
        if apply:
            args.append("--apply")
        self._node("apply", args)
        reports = sorted(Path(out_dir).glob(f"apply-{'apply' if apply else 'dryrun'}-*.json"))
        if not reports:
            return {"items": []}       # 보낼 항목이 없으면 alias_apply 는 리포트를 쓰지 않는다
        return json.loads(reports[-1].read_text(encoding="utf-8"))

    def verify(self, batch_id: str) -> dict:
        p = self._node("verify", ["scripts/alias_verify.mjs", batch_id], ok_codes=(0, 1))
        for line in reversed((p.stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{"):
                return json.loads(line)
        raise StepFailed("verify", self._scrub(f"검증 결과 없음: {(p.stderr or '').strip()[-TAIL:]}"))

    def rollback_sql(self, batch_id: str) -> str:
        return self._node("rollback", ["scripts/alias_apply.mjs", "--rollback-sql", batch_id]).stdout

    def audit_videos(self, items: list, out_dir: Path) -> list[dict]:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        inp, outp = out_dir / "audit-input.json", out_dir / "audit-output.json"
        inp.write_text(json.dumps([{"question_id": q.question_id, "video_id": q.video_id, "answer": q.answer} for q in items],
                                  ensure_ascii=False), encoding="utf-8")
        self._node("audit", ["scripts/answer_audit.mjs", str(inp), str(outp)])
        return json.loads(outp.read_text(encoding="utf-8"))

    def audit_llm(self):
        from ..llm.ollama import OllamaClient
        return OllamaClient(self.model, base_url=OLLAMA_URL)
