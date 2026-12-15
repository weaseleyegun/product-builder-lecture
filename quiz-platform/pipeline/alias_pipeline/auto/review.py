"""LOW 별칭 검토 목록 자동화. 2026-12-15 에 손으로 한 거르기를 코드로 옮겼다.

1) 기계적 거르기(prefilter_reason): 영상 제목 조각·부가 설명·다른 곡 제목·가수명이나 원제가 섞인 것·너무 긴 것을 뺀다.
2) 남은 것을 서버 dry-run 에 보내 '새로 정답이 되는' 것만 남긴다(dryrun_added).
3) review.md(사람이 읽는 목록) + approve.template.json(approve:false) 을 쓴다. 승인은 사람이 --approve 로 반영한다."""
import json
import re
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel, Field

from ..models import EnrichResult, Song
from ..text import norm

_FRAGMENT = re.compile(r"[|'\"‘’“”()\[\]【】「」『』:/–—#]| - ")
_LATIN_WORD = re.compile(r"[A-Za-z]{3,}")
MAX_LEN = 15


class LowRow(BaseModel):
    key: str
    artist: str
    title: str
    text: str
    warnings: list[str] = Field(default_factory=list)
    yt_hits: int = 0
    questions: int = 0


def other_titles_from(results: list[EnrichResult], catalog: Iterable[Song] = ()) -> dict[str, dict[str, str]]:
    """가수(정규화) → {곡 제목·HIGH 별칭(정규화) → 곡 키}. results 는 이번 배치와 지난 실행 결과,
    catalog 는 전체 대상 곡(이번 배치에 없는 곡 제목도 '다른 곡'으로 거르기 위해)."""
    out: dict[str, dict[str, str]] = {}
    for r in results:
        m = out.setdefault(norm(r.song.artist), {})
        m.setdefault(norm(r.song.title), r.song.key)
        for a in r.aliases:
            if a.grade == "HIGH":
                m.setdefault(norm(a.text), r.song.key)
    for song in catalog:
        out.setdefault(norm(song.artist), {}).setdefault(norm(song.title), song.key)
    return out


def prefilter_reason(row: LowRow, other_titles: dict[str, dict[str, str]]) -> str | None:
    if {"meta_text", "looks_like_credit"} & set(row.warnings):
        return "meta"
    t = norm(row.text)
    owner = other_titles.get(norm(row.artist), {}).get(t)
    if owner and owner != row.key:
        return "other_song"
    if _FRAGMENT.search(row.text):
        return "fragment"
    a = norm(row.artist)
    lower = row.text.lower()
    if (len(a) >= 2 and a in t) or any(w.lower() in lower for w in _LATIN_WORD.findall(row.artist)):
        return "has_artist"
    if _LATIN_WORD.search(row.text) and norm(row.title)[:4] and norm(row.title)[:4] in t:
        return "has_title"
    if len(t) > MAX_LEN:
        return "too_long"
    return None


def low_candidates(results: list[EnrichResult], other_titles: dict[str, dict[str, str]]) -> list[LowRow]:
    rows = []
    for r in results:
        for a in r.aliases:
            if a.grade != "LOW":
                continue
            row = LowRow(key=r.song.key, artist=r.song.artist, title=r.song.title, text=a.text, warnings=a.warnings,
                         yt_hits=a.yt_hits, questions=len(r.song.questions))
            if prefilter_reason(row, other_titles) is None:
                rows.append(row)
    return rows


def dryrun_added(report: dict, results: list[EnrichResult]) -> set[tuple[str, str]]:
    """alias_apply dry-run 리포트에서 '새로 추가될' (곡 키, 정규화 별칭)을 모은다."""
    q2key = {q.id: r.song.key for r in results for q in r.song.questions}
    out = set()
    for it in report.get("items", []):
        key = q2key.get(it.get("question_id"))
        if key and it.get("kind") == "aliases" and it.get("status") == "dry_run_ok":
            out |= {(key, norm(a)) for a in it.get("added", [])}
    return out


def write_review(rows: list[LowRow], dryrun_ok: set[tuple[str, str]], out_dir: Path) -> int:
    keep, seen = [], set()
    for r in rows:
        k = (r.key, norm(r.text))
        if k in dryrun_ok and k not in seen:
            seen.add(k)
            keep.append(r)
    keep.sort(key=lambda r: (r.artist, r.title, r.text))
    out_dir = Path(out_dir)
    lines = [f"# LOW 별칭 검토 ({len(keep)}개)", "",
             "서버 dry-run 으로 새로 정답이 되는 것만 남겼다. 승인할 항목은 approve.template.json 에서 approve 를 true 로 바꾸고",
             "`node scripts/alias_apply.mjs <이 폴더> --approve approve.template.json --live --apply` 로 반영한다.", "",
             "기호: [유튜브 채널 수] 문제 수", ""]
    lines += [f"- {r.artist} - {r.title} → **{r.text}** [{r.yt_hits}] {r.questions}문제" for r in keep]
    (out_dir / "review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    tpl = [{"song_key": r.key, "alias": r.text, "approve": False} for r in keep]
    (out_dir / "approve.template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(keep)
