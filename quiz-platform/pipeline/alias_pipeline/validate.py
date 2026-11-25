"""결정론적 검증기 — 별칭이 DB 로 가는 최종 관문. LLM 출력은 여기서 전부 다시 확인하고, 등급은 LLM 인용이 아니라 **전체 근거를 직접 훑어** 계산한다.

탈락 사유(순서대로): too_short → generic → redundant → artist_only → not_in_evidence → quote_not_in_evidence → duplicate → cap.
등급: HIGH = 공식 소스(위키·MusicBrainz·iTunes) 1곳 이상 AND 유튜브 한국어 제목 K_YT 곳 이상, 경고가 없을 때. 그 외 근거가 있으면 LOW.
경고(→ LOW 로 강등): short_alias(정규화 길이 < MIN_HIGH_LEN), same_as_other_song_title(다른 곡의 제목과 같은 문자열)."""
import re

from .config import GENERIC_ALIASES, K_YT, MAX_ALIASES, MIN_HIGH_LEN
from .models import (DropReason, DroppedAlias, EvidenceItem, LLMOutput, RawAlias, Song, ValidatedAlias,
                     ValidatedDisplay, ValidationResult)
from .text import norm

OFFICIAL = {"ko_wikipedia", "musicbrainz", "itunes_kr"}

_PAREN = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_INNER = re.compile(r"\(([^)]*)\)")


def _title_norms(title: str) -> list[str]:
    """채점기(answer-match.js `variants`)와 같은 표기 후보: 원문, 괄호 뺀 것, 괄호 안 내용."""
    forms = [title, _PAREN.sub(" ", title), *_INNER.findall(title)]
    return [n for n in (norm(f) for f in forms) if n]


def _basic_problem(a: str, song: Song) -> DropReason | None:
    if len(a) < 2:
        return "too_short"
    if a in GENERIC_ALIASES:
        return "generic"
    if any(a in t for t in _title_norms(song.title)):   # 채점기가 이미 인정하는 부분 문자열
        return "redundant"
    artist = norm(song.artist)
    if artist and a in artist:
        return "artist_only"
    return None


def _support(a: str, evidence_norms: list[tuple[EvidenceItem, str]]) -> tuple[list[str], int]:
    sources: set[str] = set()
    yt_hits = 0
    for item, text in evidence_norms:
        if a in text:
            sources.add(item.source)
            if item.source == "youtube_ko":
                yt_hits += 1
    return sorted(sources), yt_hits


def _quote_ok(a: str, raw: RawAlias, norm_by_id: dict[str, str]) -> bool:
    q = norm(raw.quote)
    if not q or a not in q:
        return False
    return any(q in norm_by_id[i] for i in raw.evidence_ids if i in norm_by_id)


def validate_output(song: Song, out: LLMOutput, evidence: list[EvidenceItem],
                    known_titles: dict[str, str] | None = None) -> ValidationResult:
    known_titles = known_titles or {}
    evidence_norms = [(e, norm(e.text)) for e in evidence]
    norm_by_id = {e.id: t for e, t in evidence_norms}

    kept: list[ValidatedAlias] = []
    dropped: list[DroppedAlias] = []
    seen: set[str] = set()
    for raw in out.aliases:
        a = norm(raw.text)
        reason = _basic_problem(a, song)
        sources: list[str] = []
        yt_hits = 0
        if reason is None:
            sources, yt_hits = _support(a, evidence_norms)
            if not sources:
                reason = "not_in_evidence"
        if reason is None and not _quote_ok(a, raw, norm_by_id):
            reason = "quote_not_in_evidence"
        if reason is None and a in seen:
            reason = "duplicate"
        if reason:
            dropped.append(DroppedAlias(text=raw.text, reason=reason))
            continue
        seen.add(a)
        warnings: list[str] = []
        if len(a) < MIN_HIGH_LEN:
            warnings.append("short_alias")
        other = known_titles.get(a)
        if other and other != song.key:
            warnings.append("same_as_other_song_title")
        official = any(s in OFFICIAL for s in sources)
        grade = "HIGH" if official and yt_hits >= K_YT and not warnings else "LOW"
        kept.append(ValidatedAlias(text=raw.text.strip(), grade=grade, sources=sources, yt_hits=yt_hits, warnings=warnings))

    if len(kept) > MAX_ALIASES:   # HIGH 를 우선 남기고 나머지는 입력 순서대로
        order = sorted(range(len(kept)), key=lambda i: (kept[i].grade != "HIGH", i))
        keep = set(order[:MAX_ALIASES])
        dropped += [DroppedAlias(text=v.text, reason="cap") for i, v in enumerate(kept) if i not in keep]
        kept = [v for i, v in enumerate(kept) if i in keep]

    return ValidationResult(aliases=kept, dropped=dropped, display=_validate_display(song, out.display_suggestion, evidence_norms))


def _validate_display(song: Song, text: str | None, evidence_norms: list[tuple[EvidenceItem, str]]) -> ValidatedDisplay | None:
    """표시 이름 제안: 근거에 실제로 있고 원제·가수와 겹치지 않을 때만. 이 값은 항상 사람 검수 대상이다."""
    if not text:
        return None
    a = norm(text)
    if _basic_problem(a, song):
        return None
    sources, _ = _support(a, evidence_norms)
    return ValidatedDisplay(text=text.strip(), sources=sources) if sources else None
