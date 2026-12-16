"""주제 틀·손으로 관리하는 작은 표·기존 퀴즈 색인·주제 고르기. 같은 입력+같은 `today` → 같은 결과(무작위 없음)."""
import json
import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..text import norm

DATA_DIR = Path(__file__).parent / "data"


def _load(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


AGENCY_CHANNELS: dict[str, str] = _load("agency_channels.json")   # 채널 표시 이름 → 소속사
DEBUT_YEARS: dict[str, int] = _load("debut_years.json")           # norm(가수) → 데뷔 연도

# mood 값 → 어울리는 달
SEASON_MONTHS = {"비 오는 날": {6, 7}, "여름": {6, 7, 8}, "겨울": {12, 1, 2}, "드라이브": {4, 5, 9, 10}}
MOOD_VALUES = ["비 오는 날", "여름", "겨울", "드라이브"]


_JOINT = re.compile(r"\s+(?:및|&|and|x)\s+", re.IGNORECASE)


def agency_of_channel(channel: str | None) -> str | None:
    """"STARSHIP 및 IVE" 같은 공동 표기에서 앞부분만 떼어 표의 채널 이름과 정규화 비교한다."""
    if not channel:
        return None
    head = norm(_JOINT.split(channel, maxsplit=1)[0])
    for name, agency in AGENCY_CHANNELS.items():
        if norm(name) == head:
            return agency
    return None


def generation_of(year: int) -> str:
    if year <= 2002:
        return "1"
    if year <= 2011:
        return "2"
    if year <= 2017:
        return "3"
    return "4"


class Template(BaseModel):
    key: str
    fact: Literal["release_year", "agency", "generation"] | None
    values: list[str]
    title_fmt: str
    blurb_fmt: str


def build_templates(today: date) -> list[Template]:
    return [
        Template(key="year_hits", fact="release_year", values=[str(y) for y in range(2000, today.year)],
                 title_fmt="{v}년 K-POP 히트곡 노래 맞히기", blurb_fmt="{v}년에 발매된 K-POP 히트곡을 얼마나 기억하나요?"),
        Template(key="agency_hits", fact="agency", values=sorted(set(AGENCY_CHANNELS.values())),
                 title_fmt="{v} 아티스트 노래 맞히기", blurb_fmt="{v} 소속 아티스트의 노래를 맞혀 보세요."),
        Template(key="generation_idols", fact="generation", values=["2", "3", "4"],
                 title_fmt="{v}세대 아이돌 노래 맞히기", blurb_fmt="{v}세대 아이돌의 대표곡을 맞혀 보세요."),
        Template(key="mood", fact=None, values=list(MOOD_VALUES),
                 title_fmt="{v} 듣기 좋은 노래 맞히기", blurb_fmt="{v}에 어울리는 노래를 맞혀 보세요."),
    ]


TEMPLATES: list[Template] = build_templates(date.today())


class Topic(BaseModel):
    template: str
    value: str
    title: str
    blurb: str
    fact: str | None
    share_score: float
    verify_score: float
    trend: str | None


class ExistingIndex(BaseModel):
    titles: set[str]
    quiz_songs: dict[str, set[str]]


def load_existing(targets_path: Path, extra_titles: set[str], extra_songs: dict[str, set[str]]) -> ExistingIndex:
    data = json.loads(Path(targets_path).read_text(encoding="utf-8"))
    quiz_songs: dict[str, set[str]] = {}
    for song in data.get("songs", []):
        for q in song.get("questions", []):
            quiz_songs.setdefault(q["quiz_id"], set()).add(song["key"])
    for qid, keys in extra_songs.items():
        quiz_songs.setdefault(qid, set()).update(keys)
    return ExistingIndex(titles=set(extra_titles), quiz_songs=quiz_songs)


def overlaps(index: ExistingIndex, song_keys: set[str]) -> bool:
    if not song_keys:
        return False
    return any(len(song_keys & keys) / len(song_keys) > 0.5 for keys in index.quiz_songs.values())


def _trend_for(template: str, value: str, trending: list[str], artist_index: dict[str, str]) -> str | None:
    """이 주제가 오늘 뜨는 가수와 이어지는가: 세대·연도 주제는 그 가수의 데뷔 정보로, mood 는 검색어 자체로."""
    for name in trending:
        keys = [norm(name)] + [k for k, display in artist_index.items() if display == name]
        year = next((DEBUT_YEARS[k] for k in keys if k in DEBUT_YEARS), None)
        if template == "generation_idols" and year is not None and generation_of(year) == value:
            return name
        if template == "year_hits" and year is not None and str(year) == value:
            return name
        if template == "mood" and norm(name) == norm(value):
            return name
    return None


def pick_topics(existing: ExistingIndex, trends: list[str], artist_index: dict[str, str],
                today: date, n: int = 3) -> list[Topic]:
    from .trends import match_trends
    trending = match_trends(trends, artist_index)
    taken = {norm(t) for t in existing.titles}
    offset = today.toordinal()
    best: list[Topic] = []
    for tpl in build_templates(today):
        cands: list[tuple[tuple, Topic]] = []
        for idx, v in enumerate(tpl.values):
            title = tpl.title_fmt.format(v=v)
            if norm(title) in taken:
                continue
            share = 0.0
            trend = _trend_for(tpl.key, v, trending, artist_index)
            if trend is not None:
                share += 1.0
            if tpl.key == "mood" and today.month in SEASON_MONTHS.get(v, set()):
                share += 0.5
            topic = Topic(template=tpl.key, value=v, title=title, blurb=tpl.blurb_fmt.format(v=v),
                          fact=tpl.fact, share_score=share,
                          verify_score=1.0 if tpl.fact else 0.2, trend=trend)
            # 같은 점수 안에서는 날짜로 돌린 순서(연속한 날은 다른 값)
            cands.append(((-share, (idx - offset) % len(tpl.values), v), topic))
        if cands:
            best.append(min(cands, key=lambda c: c[0])[1])   # 틀마다 하나만
    best.sort(key=lambda t: (-t.verify_score, -t.share_score, t.template, t.value))
    return best[:n]
