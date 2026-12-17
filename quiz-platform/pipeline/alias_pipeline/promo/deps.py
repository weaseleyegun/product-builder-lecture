"""운영용 PromoDeps: Node CLI(scripts/promo_pool.mjs)와 사진용 Http 를 실제로 부른다.

Node 호출은 LocalGenDeps.node(고정 인자 목록, shell=False, 시간 제한, .dev.vars 비밀값 가리기)에 CLI 만 바꿔 넘긴다.
PROMO_* 설정은 환경변수 → quiz-platform/.dev.vars 순으로 읽는다. 값은 어디에도 출력하지 않는다."""
import os
from pathlib import Path
from typing import Any

from ..auto.deps import read_dev_vars
from ..generate.deps import LocalGenDeps
from .effects import load_cutter

PROMO_CLI = "scripts/promo_pool.mjs"
PROMO_KEYS = ("PROMO_FONT", "PROMO_DISPLAY_FONT", "PROMO_EMOJI_FONT", "PROMO_SYNC_DIR", "PROMO_BGM_DIR", "PROMO_AUTO_UPLOAD")


class LocalPromoDeps(LocalGenDeps):
    def node(self, cmd: str, payload: Any, out_dir: Path, *, cli: str = PROMO_CLI) -> Any:
        return super().node(cmd, payload, out_dir, cli=cli)

    def promo_env(self) -> dict[str, str]:
        dev = read_dev_vars(self.repo / ".dev.vars")
        return {k: v for k in PROMO_KEYS if (v := os.environ.get(k) or dev.get(k))}

    def youtube(self) -> Any:
        """자동 업로드용 YouTube 서비스. 브라우저 로그인을 띄우지 않는다(없으면 LoginNeeded)."""
        from .upload import load_service
        return load_service(self.repo / "docs" / "private" / "youtube", interactive=False)

    def cutter(self) -> Any:
        """실루엣용 누끼 함수. 없거나 불러오다 실패하면 None(절대 예외를 던지지 않는다)."""
        try:
            return load_cutter()
        except Exception:  # noqa: BLE001
            return None
