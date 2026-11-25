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

MAX_CONSECUTIVE_ERRORS = 3

Collect = Callable[[Song, Http], tuple[list[EvidenceItem], list[str]]]


def load_targets(path: Path) -> list[Song]:
    """`node scripts/alias_targets.mjs` 가 만든 docs/private/alias_targets.json 을 읽는다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Song.model_validate(s) for s in data["songs"]]


def load_known_titles(path: Path) -> dict[str, str]:
    """내보내기 파일의 known_titles(정규화한 곡명 → 곡 키): 한글 곡·이미 처리한 곡까지 **모든** 정답 제목. 없으면 빈 사전."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return dict(data.get("known_titles") or {})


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


def _write_results(path: Path, results: list[EnrichResult]) -> None:
    path.write_text("".join(r.model_dump_json() + "\n" for r in results), encoding="utf-8")


def read_results(path: Path) -> list[EnrichResult]:
    """results.jsonl 읽기. PC 가 꺼져 마지막 줄이 쓰다 만 상태면 그 줄만 버리고 파일을 고쳐 둔다(이어하기가 죽지 않게).
    중간 줄이 깨진 것은 데이터 손상이므로 예외를 그대로 낸다."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    results: list[EnrichResult] = []
    for i, line in enumerate(lines):
        try:
            results.append(EnrichResult.model_validate_json(line))
        except ValueError:
            if i == len(lines) - 1:
                _write_results(path, results)
                return results
            raise
    if text and not text.endswith("\n"):   # 마지막 줄 뒤에 줄바꿈이 없으면 다음에 덧붙일 때 한 줄로 붙어 버린다
        _write_results(path, results)
    return results


def run_enrich(targets: list[Song], llm: LLMClient, http: Http, out_dir: Path, *, limit: int | None = None,
               priority_max: int = 2, resume: bool = True, retry_errors: bool = False,
               known_titles: dict[str, str] | None = None, collect: Collect = collect_evidence,
               log: Callable[[str], None] = lambda m: None) -> dict:
    """대상 곡을 차례로 처리해 out_dir/results.jsonl 에 한 곡씩 덧붙인다(중단돼도 이어서 할 수 있다).

    - `limit` 은 이 출력 폴더의 총 곡 수(이미 끝낸 곡 포함).
    - LLM 이 응답하지 않은(LLMUnavailable) 곡은 기록하지 않는다(다음 실행이 다시 시도). JSON 오류(LLMFormatError)는 오류와 함께 기록한다.
    - 오류(응답 없음·JSON 오류)가 연속 3곡이면 중단한다. 모델 설정이 틀렸을 때 전체를 '완료'로 기록하지 않게 하려는 것이다.
    - `retry_errors` 는 이어하기에서 오류가 났거나 근거 소스를 못 쓴(unavailable_sources) 곡을 다시 처리한다.
    - `known_titles` 는 내보내기 파일의 전체 정답 제목(없으면 targets 로 대신한다): 다른 곡 제목과 같은 별칭 경고용."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    if not resume and results_path.exists():
        results_path.unlink()
    results = read_results(results_path)
    if retry_errors:
        kept = [r for r in results if not r.error and not r.unavailable_sources]
        if len(kept) != len(results):
            _write_results(results_path, kept)
            results = kept
    done = {r.song.key for r in results}
    titles = {**{norm(s.title): s.key for s in targets}, **(known_titles or {})}

    todo = [s for s in targets if s.priority <= priority_max and s.key not in done]
    if limit is not None:
        todo = todo[: max(limit - len(done), 0)]

    processed = unavailable_songs = consecutive = 0
    aborted: str | None = None
    with results_path.open("a", encoding="utf-8") as f:
        for i, song in enumerate(todo, 1):
            r = enrich_song(song, llm, http, titles, collect=collect)
            label = f"[{i}/{len(todo)}] {song.artist} - {song.title}"
            if r.error:
                consecutive += 1
                if _is_unavailable(r):
                    unavailable_songs += 1       # 기록하지 않는다 → 다음 실행이 다시 시도
                else:
                    f.write(r.model_dump_json() + "\n")
                    f.flush()
                    results.append(r)
                    processed += 1
                log(f"{label}: {r.error}")
                if consecutive >= MAX_CONSECUTIVE_ERRORS:
                    aborted = (f"연속 {MAX_CONSECUTIVE_ERRORS}곡에서 오류가 나 중단했습니다(마지막: {r.error}). Ollama 실행·모델 이름·프롬프트를 확인하세요. "
                               f"같은 폴더에서 이어서 하려면 --out {out_dir} 로 다시 실행하고, JSON 오류로 기록된 곡까지 다시 처리하려면 --retry-errors 를 붙이세요.")
                    break
                continue
            consecutive = 0
            f.write(r.model_dump_json() + "\n")
            f.flush()
            results.append(r)
            processed += 1
            log(f"{label}: HIGH {sum(a.grade == 'HIGH' for a in r.aliases)} / LOW {sum(a.grade == 'LOW' for a in r.aliases)}")

    summary = summarize(results)
    summary.update({"processed": processed, "skipped_done": len(done), "unavailable_songs": unavailable_songs, "aborted": aborted})
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    write_review_sheet(results, out_dir)
    return summary
