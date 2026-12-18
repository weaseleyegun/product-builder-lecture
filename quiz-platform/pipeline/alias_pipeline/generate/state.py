"""P5 생성 기록: 만든 초안, 사람이 어떻게 다뤘는지(결과), 연속 통과 수, 자동 공개 스위치."""
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal["pending", "as_is", "edited", "rejected"]

STREAK_NEEDED = 20
DEFAULT_CONFIG = {"auto_publish": {"song_quiz": False}}
# 설정 파일에 키가 없을 때 바로 공개(ON)로 보는 종류. 연예인 사진 퀴즈는 운영자 결정(2026-12-18)으로 기계 검사만 통과하면 공개한다.
DEFAULT_ON = frozenset({"celeb_photo_quiz"})


class GenEntry(BaseModel):
    quiz_id: str
    kind: str = "song_quiz"
    title: str
    created_at: str
    machine_ok: bool
    machine_why: list[str] = Field(default_factory=list)
    auto_published: bool = False
    snapshot: list[dict] = Field(default_factory=list)
    song_keys: list[str] = Field(default_factory=list)
    outcome: Outcome = "pending"
    outcome_at: str | None = None
    # 연예인 사진 퀴즈만 쓴다: 주제 키, 쓴 인물(위키데이터 QID), 설명(다음 설명이 너무 비슷하지 않게)
    topic_key: str | None = None
    qids: list[str] = Field(default_factory=list)
    description: str | None = None


class GenState(BaseModel):
    entries: list[GenEntry] = Field(default_factory=list)


def _write_atomic(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_state(path: Path) -> GenState:
    path = Path(path)
    if not path.exists():
        return GenState()
    return GenState.model_validate_json(path.read_text(encoding="utf-8"))


def save_state(path: Path, state: GenState) -> None:
    _write_atomic(path, state.model_dump())


def _parse(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _option_key(o: dict) -> tuple:
    return (o.get("text"), bool(o.get("isCorrect")))


def _question_key(q: dict) -> tuple:
    """별칭·id 는 뺀다. 보기는 순서와 무관하게 비교한다."""
    return (q.get("video_id"), q.get("start_time"), q.get("end_time"), q.get("answer"),
            frozenset(Counter(_option_key(o) for o in (q.get("options") or [])).items()))


def _keys(questions: list[dict]) -> Counter:
    """멀티셋 비교(정렬하지 않으므로 None 과 int 가 섞여도 예외가 없다)."""
    return Counter(_question_key(q) for q in questions)


def classify_outcome(entry: GenEntry, status_row: dict) -> Outcome:
    if not status_row.get("found", True):
        return "rejected"
    status = status_row.get("status")
    if status == "hidden":
        return "rejected"
    if status != "published":
        return "pending"
    if not entry.snapshot:
        return "pending"  # 스냅샷이 비었으면(생성 버그) 깨끗한 통과로 세지 않는다
    return "as_is" if _keys(entry.snapshot) == _keys(status_row.get("questions") or []) else "edited"


def streak(state: GenState, kind: str, now: datetime) -> int:
    """기계 판정 ok 인 초안만 생성 순서대로 본다. as_is +1, edited/rejected 는 0, pending 은 건너뛴다.
    (14일 넘은 pending 도, 아직 14일 안인 pending 도 끊지도 늘리지도 않는다.)"""
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    n = 0
    for e in sorted((e for e in state.entries if e.kind == kind and e.machine_ok), key=lambda e: _parse(e.created_at)):
        if e.outcome == "as_is":
            n += 1
        elif e.outcome in ("edited", "rejected"):
            n = 0
        # pending 은 14일 안이든 넘었든 모두 건너뛴다(끊지도 늘리지도 않음).
    return n


def pending_count(state: GenState, kind: str) -> int:
    return sum(1 for e in state.entries if e.kind == kind and e.outcome == "pending")


def load_config(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        return json.loads(json.dumps(DEFAULT_CONFIG))
    return json.loads(path.read_text(encoding="utf-8"))


def publish_on(cfg: dict, kind: str) -> bool:
    """자동 공개 스위치. 값이 없으면 DEFAULT_ON 에 든 종류만 켜진 것으로 본다."""
    v = (cfg.get("auto_publish") or {}).get(kind)
    return v is True if v is not None else kind in DEFAULT_ON


def kind_enabled(cfg: dict, kind: str) -> bool:
    """생성 자체를 멈추는 스위치(generate_config.json 의 "enabled": {kind: false}). 값이 없으면 켜짐."""
    return (cfg.get("enabled") or {}).get(kind) is not False


def disable(path: Path, kind: str, reason: str) -> None:
    """서비스가 쓰는 유일한 쓰기: 스위치를 끈다."""
    cfg = load_config(path)
    cfg.setdefault("auto_publish", {})[kind] = False
    cfg.setdefault("disabled_log", []).append({"kind": kind, "reason": reason, "at": datetime.now(timezone.utc).isoformat()})
    _write_atomic(path, cfg)
