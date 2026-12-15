"""자동 실행 상태: 곡 키 → 처리한 문제 id 목록. 새 곡, 또는 문제가 늘어난 곡만 다시 처리한다."""
import json
import os
from pathlib import Path

from ..models import EnrichResult, Song
from ..pipeline import read_results

State = dict[str, list[str]]
Fails = dict[str, int]

# 생성 오류가 이만큼 연달아 난 곡은 더 이상 자동으로 고르지 않는다(failures.json 에서 그 곡을 지우면 다시 시도한다).
MAX_FAILS = 3


def load_state(path: Path) -> State:
    path = Path(path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: sorted(v) for k, v in data.items()}


def _write_atomic(path: Path, data: dict) -> None:
    """임시 파일에 쓴 뒤 교체한다(쓰는 중에 꺼져도 이전 상태가 남는다)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, path)


def save_state(path: Path, state: State) -> None:
    _write_atomic(path, {k: sorted(v) for k, v in sorted(state.items())})


def load_fails(path: Path) -> Fails:
    path = Path(path)
    return {k: int(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()} if path.exists() else {}


def save_fails(path: Path, fails: Fails) -> None:
    _write_atomic(path, dict(sorted(fails.items())))


def bump_fails(fails: Fails, results: list[EnrichResult]) -> Fails:
    """오류 난 곡은 횟수 +1, 성공한 곡은 기록을 지운다."""
    out = dict(fails)
    for r in results:
        if r.error:
            out[r.song.key] = out.get(r.song.key, 0) + 1
        else:
            out.pop(r.song.key, None)
    return out


def seed_from_runs(run_dirs: list[Path]) -> State:
    """지금까지 사람이 돌린 실행 폴더의 results.jsonl(오류 없는 곡)을 '처리함'으로 모은다."""
    state: State = {}
    for d in run_dirs:
        p = Path(d) / "results.jsonl"
        if p.exists():
            state = mark_done(state, read_results(p))
    return state


def select_new(targets: list[Song], state: State, max_songs: int, fails: Fails | None = None) -> list[Song]:
    picked = []
    for song in targets:
        if (fails or {}).get(song.key, 0) >= MAX_FAILS:
            continue
        known = state.get(song.key)
        if known is None or {q.id for q in song.questions} - set(known):
            picked.append(song)
            if len(picked) >= max_songs:
                break
    return picked


def mark_done(state: State, results: list[EnrichResult]) -> State:
    out = {k: list(v) for k, v in state.items()}
    for r in results:
        if r.error:
            continue
        out[r.song.key] = sorted(set(out.get(r.song.key, [])) | {q.id for q in r.song.questions})
    return out
