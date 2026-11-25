"""모델 비교 실행: 같은 골든셋·같은 근거로 모델마다 파이프라인을 돌려 채점하고 표를 만든다.

  python -m alias_pipeline.eval.run_eval --golden golden/golden_set.json --models qwen3:8b,gemma3:4b [--gemini gemini-2.0-flash]

근거는 곡마다 **한 번만** 모아 모든 모델이 같은 것을 본다(공정한 비교). 모델은 VRAM 때문에 순차로 돌린다."""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..config import CACHE_DIR, REPO, RUNS_DIR
from ..evidence.collect import collect_evidence
from ..evidence.http import Http
from ..llm.base import LLMClient
from ..models import EnrichResult, Song
from ..pipeline import Collect, read_results, run_enrich
from ..text import norm
from .golden import ModelReport, aggregate, labeled, load_golden, render_comparison, score_song


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")


def evaluate_models(golden, llms: dict[str, LLMClient], collect: Collect, out_root: Path,
                    log: Callable[[str], None] = lambda m: None) -> dict[str, ModelReport]:
    gl = labeled(golden)
    songs = [Song(key=f"{norm(g.artist)}|{norm(g.title)}", artist=g.artist, title=g.title, priority=0) for g in gl]
    gold = {s.key: g for s, g in zip(songs, gl)}
    evidence = {s.key: collect(s, None) for s in songs}          # 근거는 곡마다 한 번만
    shared = lambda s, _http: evidence[s.key]                      # noqa: E731

    reports: dict[str, ModelReport] = {}
    for name, llm in llms.items():
        out = Path(out_root) / f"eval-{_slug(name)}"
        log(f"== {name} ==")
        run_enrich(songs, llm, None, out, resume=False, collect=shared, log=log)
        by_key = {r.song.key: r for r in read_results(out / "results.jsonl")}
        results = []
        for s in songs:   # LLM 이 응답하지 않아 기록되지 않은 곡은 '못 찾음 + 오류'로 센다
            results.append(by_key.get(s.key) or EnrichResult(song=s, model=name, error="LLMUnavailable: no result recorded"))
        scores = [score_song(r, gold[r.song.key]) for r in results]
        reports[name] = aggregate(name, scores, results)
    return reports


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="alias_pipeline.eval.run_eval")
    p.add_argument("--golden", default=str(REPO / "pipeline" / "golden" / "golden_set.json"))
    p.add_argument("--models", required=True, help="쉼표로 구분한 Ollama 모델 이름")
    p.add_argument("--gemini", default=None, help="Gemini 모델 이름(환경변수 GEMINI_API_KEY 가 있을 때만 포함, 비교 기준선)")
    p.add_argument("--out", default=str(REPO / "docs" / "alias-pipeline" / "model-comparison.md"))
    args = p.parse_args(argv)

    from ..llm.ollama import OllamaClient
    llms: dict[str, LLMClient] = {m.strip(): OllamaClient(m.strip()) for m in args.models.split(",") if m.strip()}
    if args.gemini:
        key = os.environ.get("GEMINI_API_KEY")
        if key:
            from ..llm.gemini import GeminiClient
            llms[f"{args.gemini} (Gemini 기준선)"] = GeminiClient(args.gemini, api_key=key)
        else:
            print("GEMINI_API_KEY 가 없어 Gemini 기준선은 건너뜁니다.", file=sys.stderr)

    golden = load_golden(Path(args.golden))
    http = Http(cache_dir=CACHE_DIR)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = RUNS_DIR / f"eval-{stamp}"
    reports = evaluate_models(golden, llms, lambda s, _h: collect_evidence(s, http), root, log=print)

    first = next(iter(llms))
    summary_path = root / f"eval-{_slug(first)}" / "summary.json"
    unavailable = json.loads(summary_path.read_text(encoding="utf-8")).get("unavailable_sources", {}) if summary_path.exists() else {}
    md = [f"# 모델 비교 (골든셋 {len(labeled(golden))}곡)", "",
          f"- 실행: {datetime.now():%Y-%m-%d %H:%M} · 근거는 곡마다 한 번만 수집해 모든 모델이 같은 것을 봤다",
          f"- 근거 소스를 못 쓴 곡 수: {unavailable or '없음'}", "",
          render_comparison(reports), "",
          "정밀도·재현율은 유지된(HIGH+LOW) 별칭 기준, HIGH 정밀도는 자동 적용 대상만. **관문**: HIGH 별칭이 골든셋 reject 에 걸린 수가 0 이어야 한다. "
          "환각률 = 검증기가 '근거에 없음'으로 버린 별칭 / 모델이 낸 전체 별칭.", ""]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    print(f"저장: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
