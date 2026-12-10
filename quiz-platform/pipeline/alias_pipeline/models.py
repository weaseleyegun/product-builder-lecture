"""파이프라인 전체가 공유하는 데이터 모델(pydantic v2)."""
from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["ko_wikipedia", "musicbrainz", "itunes_kr", "youtube_ko"]
Grade = Literal["HIGH", "LOW"]
DropReason = Literal[
    "too_short", "generic", "not_korean", "redundant", "artist_only", "artist_alias",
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
    text: str           # 프롬프트에 보이는 전체 문맥(가수·채널·앨범 이름 등이 섞여 있다)
    # 검증기가 별칭 '근거'로 세는 문자열 = 그 곡을 부르는 이름이 될 수 있는 것만(트랙명·문서 제목·리다이렉트·작품 별칭·영상 제목).
    # None 이면 text 전체를 쓴다. 빈 목록이면 이 항목은 근거가 아니다(곡을 언급하지 않는 검색 결과 등).
    names: list[str] | None = None
    group: str | None = None    # 같은 출처로 묶는 키(유튜브 채널): 같은 채널의 영상 여러 개는 한 곳으로 센다
    official: bool = False      # 가수·소속사·유통사의 공식 유튜브 채널(배지로 확인)
    artist: str | None = None   # 근거 속 가수 표기(iTunes artistName): 별칭이 가수 이름이면 탈락시키는 데 쓴다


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
