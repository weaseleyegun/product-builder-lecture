"""곡 단위 실행과 배치 실행. Python 은 DB 를 건드리지 않는다 — 결과는 results.jsonl 로만 남긴다."""
import json
from pathlib import Path
from typing import Callable

from .evidence.collect import collect_evidence
from .evidence.http import Http
from .extract import extract_candidates
from .llm.base import LLMClient, LLMFormatError, LLMUnavailable
from .models import EnrichResult, EvidenceItem, Song
from .report import summarize, write_review_sheet
from .text import norm
from .validate import validate_output

MAX_CONSECUTIVE_UNAVAILABLE = 3

Collect = Callable[[Song, Http], tuple[list[EvidenceItem], list[str]]]


def load_targets(path: Path) -> list[Song]:
    """`node scripts/alias_targets.mjs` 가 만든 docs/private/alias_targets.json 을 읽는다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Song.model_validate(s) for s in data["songs"]]


def enrich_song(song: Song, llm: LLMClient, http: Http, known_titles: dict[str, str],
                collect: Collect = collect_evidence) -> EnrichResult:
    """한 곡: 근거 수집 → LLM → 검증. 곡 단위 실패는 예외 대신 `result.error` 로 돌려준다."""
    evidence, unavailable = collect(song, http)
    result = EnrichResult(song=song, model=llm.name, evidence=evidence, unavailable_sources=unavailable)
    try:
        out, metrics = extract_candidates(song, evidence, llm)
    except (LLMUnavailable, LLMFormatError) as e:
        result.error = f"{type(e).__name__}: {e}"
        return result
    result.metrics = metrics
    v = validate_output(song, out, evidence, known_titles)
    result.aliases, result.dropped, result.display = v.aliases, v.dropped, v.display
    return result


def _is_unavailable(r: EnrichResult) -> bool:
    return bool(r.error) and r.error.startswith("LLMUnavailable")


def _read_results(path: Path) -> list[EnrichResult]:
    if not path.exists():
        return []
    return [EnrichResult.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_enrich(targets: list[Song], llm: LLMClient, http: Http, out_dir: Path, *, limit: int | None = None,
               priority_max: int = 2, resume: bool = True, collect: Collect = collect_evidence,
               log: Callable[[str], None] = lambda m: None) -> dict:
    """대상 곡을 차례로 처리해 out_dir/results.jsonl 에 한 곡씩 덧붙인다(중단돼도 이어서 할 수 있다).

    - `limit` 은 이 출력 폴더의 총 곡 수(이미 끝낸 곡 포함).
    - LLM 이 응답하지 않은(LLMUnavailable) 곡은 기록하지 않는다(다음 실행이 다시 시도). 연속 3곡이면 중단한다.
    - `known_titles` 는 처리 대상이 아닌 곡까지 포함한 **전체** 목록에서 만든다(다른 곡 제목과 같은 별칭 경고용)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    if not resume and results_path.exists():
        results_path.unlink()
    results = _read_results(results_path)
    done = {r.song.key for r in results}
    known_titles = {norm(s.title): s.key for s in targets}

    todo = [s for s in targets if s.priority <= priority_max and s.key not in done]
    if limit is not None:
        todo = todo[: max(limit - len(done), 0)]

    processed = unavailable_songs = consecutive = 0
    aborted: str | None = None
    with results_path.open("a", encoding="utf-8") as f:
        for i, song in enumerate(todo, 1):
            r = enrich_song(song, llm, http, known_titles, collect=collect)
            if _is_unavailable(r):
                unavailable_songs += 1
                consecutive += 1
                log(f"[{i}/{len(todo)}] {song.artist} - {song.title}: {r.error}")
                if consecutive >= MAX_CONSECUTIVE_UNAVAILABLE:
                    aborted = (f"연속 {MAX_CONSECUTIVE_UNAVAILABLE}곡에서 LLM 응답이 없어 중단했습니다(Ollama 실행·모델 이름을 확인). "
                               "같은 명령을 다시 실행하면 이어서 합니다.")
                    break
                continue
            consecutive = 0
            f.write(r.model_dump_json() + "\n")
            f.flush()
            results.append(r)
            processed += 1
            log(f"[{i}/{len(todo)}] {song.artist} - {song.title}: "
                f"HIGH {sum(a.grade == 'HIGH' for a in r.aliases)} / LOW {sum(a.grade == 'LOW' for a in r.aliases)}"
                + (f" ({r.error})" if r.error else ""))

    summary = summarize(results)
    summary.update({"processed": processed, "skipped_done": len(done), "unavailable_songs": unavailable_songs, "aborted": aborted})
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    write_review_sheet(results, out_dir)
    return summary
