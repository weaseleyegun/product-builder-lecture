"""주제 사실(발매 연도·소속사·세대)과 후보 곡을 기계적으로 대조한다. 곡의 "확인됨"은 LLM 이 아니라 이 검사가 정한다."""
from typing import Literal

from ..evidence.http import Http
from ..evidence.musicbrainz import fetch_release_year
from ..text import norm
from .templates import DEBUT_YEARS, Topic, agency_of_channel, generation_of

Verdict = Literal["confirmed", "contradicted", "none"]


def _verdict(actual: str, wanted: str) -> Verdict:
    return "confirmed" if actual == wanted else "contradicted"


def _youtube_year(released: object) -> int | None:
    if isinstance(released, str) and len(released) >= 4 and released[:4].isdigit():
        return int(released[:4])
    return None   # 형식이 이상하면 YouTube 날짜 없음으로 본다


def check_song(topic: Topic, row: dict, http: Http) -> tuple[Verdict, str]:
    if topic.fact == "release_year":
        year, src = _youtube_year(row.get("released")), "youtube"
        if year is None:
            year, src = fetch_release_year(row["artist"], row["title"], http), "musicbrainz"
        if year is None:
            return "none", "no release year found"
        return _verdict(str(year), topic.value), f"{src} {year}"
    if topic.fact == "agency":
        channel = row.get("channel")
        agency = agency_of_channel(channel)
        if agency is None:
            return "none", f"channel {channel} not in table"
        return _verdict(agency, topic.value), f"channel {channel} → {agency}"
    if topic.fact == "generation":
        debut = DEBUT_YEARS.get(norm(row["artist"]))
        if debut is None:
            return "none", "debut year not in table"
        gen = generation_of(debut)
        return _verdict(gen, topic.value), f"debut {debut} → gen {gen}"
    return "none", "no checkable fact"
