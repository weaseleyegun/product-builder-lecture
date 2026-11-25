"""파이프라인 전체가 공유하는 데이터 모델(pydantic v2)."""
from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["ko_wikipedia", "musicbrainz", "itunes_kr", "youtube_ko"]
Grade = Literal["HIGH", "LOW"]
DropReason = Literal[
    "too_short", "generic", "redundant", "artist_only",
    "not_in_evidence", "quote_not_in_evidence", "duplicate", "cap",
]


class QuestionRef(BaseModel):
    id: str
    quiz_id: str


class Song(BaseModel):
    key: str            # norm(artist) + "|" + norm(title)
    artist: str
    title: str
    priority: int       # 0: 제목에 가나·한자, 1: 가수·곡명 모두 한글 아님, 2: 한쪽만 한글
    questions: list[QuestionRef] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    id: str             # "wiki:1", "mb:1", "itunes:1", "yt:1"
    source: Source
    url: str | None = None
    text: str


class RawAlias(BaseModel):
    """LLM 이 낸 별칭 후보. 아직 신뢰하지 않는다."""
    text: str
    kind: Literal["ko_official", "ko_popular", "translation", "abbrev"]
    evidence_ids: list[str]
    quote: str


class LLMOutput(BaseModel):
    aliases: list[RawAlias] = Field(default_factory=list)
    display_suggestion: str | None = None
    notes: str | None = None


class CallMetrics(BaseModel):
    model: str
    latency_s: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    retries: int = 0


class ValidatedAlias(BaseModel):
    text: str
    grade: Grade
    sources: list[str]
    yt_hits: int
    warnings: list[str] = Field(default_factory=list)


class DroppedAlias(BaseModel):
    text: str
    reason: DropReason


class ValidatedDisplay(BaseModel):
    text: str
    sources: list[str]


class ValidationResult(BaseModel):
    aliases: list[ValidatedAlias] = Field(default_factory=list)
    dropped: list[DroppedAlias] = Field(default_factory=list)
    display: ValidatedDisplay | None = None


class EnrichResult(BaseModel):
    song: Song
    model: str
    aliases: list[ValidatedAlias] = Field(default_factory=list)
    dropped: list[DroppedAlias] = Field(default_factory=list)
    display: ValidatedDisplay | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    unavailable_sources: list[str] = Field(default_factory=list)
    metrics: CallMetrics | None = None
    error: str | None = None
