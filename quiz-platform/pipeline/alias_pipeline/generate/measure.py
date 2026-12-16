"""P5 측정 관문: 주제마다 곡 목록 → 근거 → 영상 찾기(resolve) → 근거 2차까지만 돌려 표(Markdown)로 쓴다.
설명·조립·올리기(submit)는 부르지 않는다 — 실제 모델이 쓸 만한 곡을 충분히 내는지 사람이 판단하기 위한 수치다."""
from datetime import date
from pathlib import Path

from ..auto.run import StepFailed
from ..llm.base import LLMUnavailable
from .run import QUIZ_SONGS, GenDeps, screen_topic
from .templates import Topic, build_templates

COLUMNS = ["title", "raw", "after_dedupe", "proposed", "contradicted", "none", "confirmed", "video_ok", "usable", "error"]


def default_topics(today: date, n_templates: int = 4, n_values: int = 2) -> list[Topic]:
    """틀 4개 × 값 2개. 사실(fact)이 있는 틀을 먼저, 모자라면 mood 를 포함한다. 무작위 없음."""
    tpls = build_templates(today)
    chosen = [t for t in tpls if t.fact][:n_templates]
    chosen += [t for t in tpls if not t.fact][:n_templates - len(chosen)]
    return [Topic(template=t.key, value=v, title=t.title_fmt.format(v=v), blurb=t.blurb_fmt.format(v=v), fact=t.fact,
                  share_score=0.0, verify_score=1.0 if t.fact else 0.2, trend=None)
            for t in chosen for v in t.values[:n_values]]


def _row(deps: GenDeps, llm, http, topic: Topic, topic_dir: Path) -> dict:
    counts = {"raw": 0, "after_dedupe": 0, "proposed": 0, "evidence_ok": 0, "contradicted": 0, "none": 0, "video_ok": 0}
    row = {"title": topic.title, "raw": 0, "after_dedupe": 0, "proposed": 0, "contradicted": 0, "none": 0, "confirmed": 0, "video_ok": 0, "usable": 0,
           "error": ""}
    try:
        passing, failed = screen_topic(deps, llm, http, topic, topic_dir, counts, gate=False)
    except LLMUnavailable as e:
        row.update(error=f"LLMUnavailable: {e}"[:200], llm_unavailable=True)
        passing, failed = [], None
    except StepFailed as e:
        row["error"] = f"StepFailed {e.step}: {e.detail}"[:200]
        passing, failed = [], None
    if failed:
        row["error"] = f"{failed[0]}: {failed[1]}"[:200]
    confirmed = sum(1 for p in passing if p["verdict"] == "confirmed")
    row.update(raw=counts["raw"], after_dedupe=counts["after_dedupe"], proposed=counts["proposed"], contradicted=counts["contradicted"], none=counts["none"],
               confirmed=confirmed, video_ok=counts["video_ok"], usable=len(passing))
    return row


def _write(rows: list[dict], out_path: Path) -> None:
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    for r in rows:
        lines.append("| " + " | ".join(str(r[c]).replace("|", "/").replace("\n", " ") for c in COLUMNS) + " |")
    ok = sum(1 for r in rows if r["usable"] >= QUIZ_SONGS)
    full = sum(1 for r in rows if r["confirmed"] >= QUIZ_SONGS)
    lines += ["", f"usable ≥ {QUIZ_SONGS}: {ok}/{len(rows)} 주제 (그중 전부 confirmed ≥ {QUIZ_SONGS}: {full})", ""]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def measure(deps: GenDeps, topics: list[Topic], out_path: Path, run_dir: Path | None = None) -> list[dict]:
    """주제마다 usable(영상 있고 모순 아닌 곡) 수를 센다. 한 주제가 실패하면 error 열을 채우고 계속한다. submit 은 부르지 않는다."""
    out_path = Path(out_path)
    run_dir = Path(run_dir) if run_dir else out_path.parent / out_path.stem
    llm, http = deps.llm(), deps.http()
    rows = [_row(deps, llm, http, t, run_dir / str(i)) for i, t in enumerate(topics, 1)]
    _write(rows, out_path)
    return rows
