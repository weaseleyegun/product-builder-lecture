"""자동 실행 상태: 곡 키 → 처리한 문제 id 목록. 새 곡, 또는 문제가 늘어난 곡만 다시 처리한다."""
import json
import os
from pathlib import Path

from ..models import EnrichResult, Song
from ..pipeline import read_results

State = dict[str, list[str]]


def load_state(path: Path) -> State:
    path = Path(path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: sorted(v) for k, v in data.items()}


def save_state(path: Path, state: State) -> None:
    """임시 파일에 쓴 뒤 교체한다(쓰는 중에 꺼져도 이전 상태가 남는다)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: sorted(v) for k, v in sorted(state.items())}, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, path)


def seed_from_runs(run_dirs: list[Path]) -> State:
    """지금까지 사람이 돌린 실행 폴더의 results.jsonl(오류 없는 곡)을 '처리함'으로 모은다."""
    state: State = {}
    for d in run_dirs:
        p = Path(d) / "results.jsonl"
        if p.exists():
            state = mark_done(state, read_results(p))
    return state


def select_new(targets: list[Song], state: State, max_songs: int) -> list[Song]:
    picked = []
    for song in targets:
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
