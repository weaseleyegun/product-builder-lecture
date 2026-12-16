"""홍보 상태: 쓴 문제(question_id → 날짜), A 형식·커뮤니티 순번, 마지막 성공 날짜."""
from pathlib import Path

from pydantic import BaseModel, Field

from alias_pipeline.generate.state import _write_atomic


class PromoState(BaseModel):
    used: dict[str, str] = Field(default_factory=dict)  # question_id → YYYY-MM-DD
    next_a: int = 0
    next_cm: int = 0
    last_success_day: str | None = None


def load_state(path: Path) -> PromoState:
    path = Path(path)
    if not path.exists():
        return PromoState()
    return PromoState.model_validate_json(path.read_text(encoding="utf-8"))


def save_state(path: Path, st: PromoState) -> None:
    _write_atomic(Path(path), st.model_dump())
