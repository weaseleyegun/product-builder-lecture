"""결정론적 검증기 — 별칭이 DB 로 가는 최종 관문. LLM 출력은 여기서 전부 다시 확인하고, 등급은 LLM 인용이 아니라 **전체 근거를 직접 훑어** 계산한다.

탈락 사유(순서대로): too_short → generic → redundant → not_korean(한글 없음) → artist_only/artist_alias → not_in_evidence → quote_not_in_evidence → duplicate → cap.
근거로 세는 문자열은 항목의 `names`(트랙명·문서 제목·리다이렉트·작품 별칭·영상 제목)뿐이다 — 가수·앨범·채널 이름은 세지 않는다(없으면 text 전체).
등급: HIGH = 공식 근거(위키·MusicBrainz·iTunes, 또는 공식 유튜브 채널이 "원제 (별칭)" 으로 적은 제목) 1곳 이상 AND 서로 다른 유튜브 채널의 한국어 제목 K_YT 곳 이상, 경고가 없을 때. 그 외 근거가 있으면 LOW.
경고(→ LOW 로 강등): short_alias(정규화 길이 < MIN_HIGH_LEN, 공식 채널이 적은 한국어 이름은 MIN_HIGH_LEN_OFFICIAL), same_as_other_song_title(다른 가수 곡의 제목과 같은 문자열),
looks_like_credit("리노 & 승민" 처럼 괄호 속 참여 멤버 이름), meta_text("1월 선정곡"·"Live ver." 처럼 곡 이름이 아닌 부가 설명)."""
import re
import unicodedata

from .config import GENERIC_ALIASES, K_YT, MAX_ALIASES, MIN_HIGH_LEN, MIN_HIGH_LEN_OFFICIAL
from .models import (DropReason, DroppedAlias, EvidenceItem, LLMOutput, RawAlias, Song, ValidatedAlias,
                     ValidatedDisplay, ValidationResult)
from .text import has_hangul, norm

OFFICIAL = {"ko_wikipedia", "musicbrainz", "itunes_kr"}

_PAREN = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_INNER = re.compile(r"\(([^)]*)\)")


# 영상 제목을 나누는 기호. 제목에 흔한 쉼표·&(Eyes, Nose, Lips / You & I)와 낱말 속의 하이픈·작은따옴표(Butter-Fly, Can't)는 나누지 않는다.
_SEP = re.compile(r"""[\[\]_|:"“”「」『』《》<>@/+~–—]|(?<!\w)-|-(?!\w)|(?<!\w)['‘’]|['‘’](?!\w)""")


_CREDIT = re.compile(r"\s*\((?:with|feat|ft|featuring|prod)\b[^()]*\)", re.IGNORECASE)   # "(With 오혁)"·"(Feat. …)"

# 괄호 속 참여 멤버("CINEMA (리노 & 승민)"): 2~3자 한글 이름을 & · x · × 로 이은 것. 쉼표는 진짜 제목('눈, 코, 입')에 쓰이므로 보지 않는다.
_MEMBER_CREDIT = re.compile(r"[가-힣]{2,3}(?:\s*(?:&|×|\bx\b|\bX\b)\s*[가-힣]{2,3})+")
# 곡 이름이 아니라 영상·음원의 부가 설명에 쓰는 말("Hidden Track No.V 1월 선정곡", "Live ver.").
_META = re.compile(r"선정곡|수록곡|타이틀곡|히든\s*트랙|hidden\s*track|뮤직\s*비디오|선공개|티저|teaser|\bm/?v\b|\bver\b|버전|리믹스|remix|"
                   r"\binst\b|instrumental|반주|\blive\b|\bofficial\b|\baudio\b|lyrics|full\s*version|직캠|fancam", re.IGNORECASE)
_EDGE_QUOTES = "'\"‘’“”`"


def _paren_pairs(text: str) -> list[tuple[str, str]]:
    """제목 속 "앞 (안)" 을 (괄호 바로 앞 구절, 괄호 안) 으로. 예: '[MV] 10cm _ Phonecert (폰서트)' → ('Phonecert', '폰서트')."""
    text = _CREDIT.sub("", unicodedata.normalize("NFKC", text))
    pairs = []
    for m in _INNER.finditer(text):
        segments = [s.strip() for s in _SEP.split(_INNER.sub("|", text[:m.start()])) if s.strip()]
        if segments:
            pairs.append((segments[-1], m.group(1)))
    return pairs


def _pairs_with_title(a: str, song: Song, item: EvidenceItem) -> bool:
    """이 항목의 제목이 원제와 별칭을 '원제 (별칭)' 또는 '별칭 (원제)' 로 나란히 적었나. 앞 구절은 (가수명 +) 이름과 정확히 같아야 한다."""
    titles, artist = set(_title_norms(song.title)), norm(song.artist)
    for name in item.names or []:
        for before, inner in _paren_pairs(name):
            b, i = norm(before), norm(inner)
            if (i == a and b in titles | {artist + t for t in titles}) or (i in titles and b in {a, artist + a}):
                return True
    return False


def _pairs_with_artist(a: str, song: Song, item: EvidenceItem) -> bool:
    """제목이 별칭을 가수의 다른 이름으로 적었나: '10CM (십센치)', '십센치 (10CM)'."""
    artist = norm(song.artist)
    for name in item.names or []:
        for before, inner in _paren_pairs(name):
            words = before.split()
            tails = {norm(" ".join(words[k:])) for k in range(len(words))}   # 앞에 날짜 등이 붙어도("261208 10CM") 알아본다
            i = norm(inner)
            if artist and ((i == a and artist in tails) or (i == artist and a in tails)):
                return True
    return False


def _is_artist_name(a: str, song: Song, evidence: list[EvidenceItem]) -> bool:
    # 가수 옆에 곡명을 적은 제목("10CM (폰서트)") 때문에 진짜 곡명을 버리지 않도록, 원제와 짝지어진 이름은 제외한다.
    return any(_pairs_with_artist(a, song, e) for e in evidence) and not any(_pairs_with_title(a, song, e) for e in evidence)


def _title_norms(title: str) -> list[str]:
    """채점기(answer-match.js `variants`)와 같은 표기 후보: 원문, 괄호 뺀 것, 괄호 안 내용."""
    forms = [title, _PAREN.sub(" ", title), *_INNER.findall(title)]
    return [n for n in (norm(f) for f in forms) if n]


def _strip_title(text: str, song: Song) -> str:
    """별칭에 원제가 괄호로 붙어 있으면, 그리고 "(With …)"·"(Feat. …)" 를 떼어 낸다: '폰서트 (Phonecert)'·'Phonecert (폰서트)' → '폰서트'."""
    text = _CREDIT.sub("", text)
    m = re.fullmatch(r"\s*([^()]+?)\s*\(([^()]+)\)\s*", text)
    if m:
        titles = set(_title_norms(song.title))
        for kept, other in (m.groups(), m.groups()[::-1]):
            if norm(other) in titles:
                return kept.strip().strip(_EDGE_QUOTES).strip()
    return text.strip().strip(_EDGE_QUOTES).strip()   # 영상 제목에서 따옴표 한쪽만 딸려 온 것("널 붙잡을 노래'")


def _basic_problem(a: str, song: Song, evidence_artists: list[str] | None = None) -> DropReason | None:
    if len(a) < 2:
        return "too_short"
    if a in GENERIC_ALIASES:
        return "generic"
    if any(a in t for t in _title_norms(song.title)):   # 채점기가 이미 인정하는 부분 문자열
        return "redundant"
    if not has_hangul(a):
        return "not_korean"
    artist = norm(song.artist)
    if artist and a in artist:
        return "artist_only"
    if any(a in an for an in (evidence_artists or [])):  # 근거(iTunes)에 나온 가수 표기(예: 방탄소년단)
        return "artist_alias"
    return None


def _name_texts(item: EvidenceItem) -> list[str]:
    names = [item.text] if item.names is None else item.names
    return [n for n in (norm(x) for x in names) if n]


def _support(a: str, evidence: list[EvidenceItem]) -> tuple[list[str], int]:
    """별칭이 근거로 든 소스 이름들과 유튜브 '서로 다른 채널' 수. 항목의 names(곡을 부르는 이름이 될 수 있는 문자열)만 센다."""
    sources: set[str] = set()
    yt_groups: set[str] = set()
    for item in evidence:
        if any(a in t for t in _name_texts(item)):
            sources.add(item.source)
            if item.source == "youtube_ko":
                yt_groups.add(item.group or item.id)
    return sorted(sources), len(yt_groups)


def _official_support(a: str, song: Song, evidence: list[EvidenceItem]) -> bool:
    """공식 소스가 '이 곡의' 이름으로 별칭을 적었나. iTunes·MusicBrainz 검색은 같은 가수의 다른 곡도 돌려주므로,
    같은 항목에 원제가 함께 있거나 어떤 제목이든 원제와 나란히 적은 근거가 있어야 한다(위키는 수집기가 곡을 언급한 문서만 남긴다)."""
    items = [e for e in evidence if e.source in OFFICIAL and any(a in t for t in _name_texts(e))]
    if any(e.source == "ko_wikipedia" for e in items):
        return True
    titles = set(_title_norms(song.title))
    return any(titles & set(_name_texts(e)) for e in items) or (bool(items) and any(_pairs_with_title(a, song, e) for e in evidence))


def _quote_ok(a: str, raw: RawAlias, norm_by_id: dict[str, str]) -> bool:
    q = norm(raw.quote)
    if not q or a not in q:
        return False
    return any(q in norm_by_id[i] for i in raw.evidence_ids if i in norm_by_id)


def validate_output(song: Song, out: LLMOutput, evidence: list[EvidenceItem],
                    known_titles: dict[str, str] | None = None) -> ValidationResult:
    known_titles = known_titles or {}
    norm_by_id = {e.id: norm(e.text) for e in evidence}   # 인용문(quote) 확인은 항목 전체 문맥에서
    evidence_artists = [n for n in (norm(e.artist) for e in evidence if e.artist) if len(n) >= 2]

    kept: list[ValidatedAlias] = []
    dropped: list[DroppedAlias] = []
    seen: set[str] = set()
    for raw in out.aliases:
        text = _strip_title(raw.text, song)
        a = norm(text)
        reason = _basic_problem(a, song, evidence_artists)
        if reason is None and _is_artist_name(a, song, evidence):
            reason = "artist_alias"
        sources: list[str] = []
        yt_hits = 0
        if reason is None:
            sources, yt_hits = _support(a, evidence)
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
        yt_official = any(e.official and _pairs_with_title(a, song, e) for e in evidence)
        if yt_official:
            sources = [*sources, "youtube_official"]
        warnings: list[str] = []
        if len(a) < (MIN_HIGH_LEN_OFFICIAL if yt_official and has_hangul(a) else MIN_HIGH_LEN):
            warnings.append("short_alias")
        other = known_titles.get(a)
        if other and other != song.key and other.split("|")[0] != song.key.split("|")[0]:   # 같은 가수의 같은 제목은 같은 곡이다
            warnings.append("same_as_other_song_title")
        if _MEMBER_CREDIT.fullmatch(text):
            warnings.append("looks_like_credit")
        if _META.search(text):
            warnings.append("meta_text")
        official = yt_official or _official_support(a, song, evidence)
        grade = "HIGH" if official and yt_hits >= K_YT and not warnings else "LOW"
        kept.append(ValidatedAlias(text=text, grade=grade, sources=sources, yt_hits=yt_hits, warnings=warnings))

    if len(kept) > MAX_ALIASES:   # HIGH 를 우선 남기고 나머지는 입력 순서대로
        order = sorted(range(len(kept)), key=lambda i: (kept[i].grade != "HIGH", i))
        keep = set(order[:MAX_ALIASES])
        dropped += [DroppedAlias(text=v.text, reason="cap") for i, v in enumerate(kept) if i not in keep]
        kept = [v for i, v in enumerate(kept) if i in keep]

    return ValidationResult(aliases=kept, dropped=dropped, display=_validate_display(song, out.display_suggestion, evidence, evidence_artists))


def _validate_display(song: Song, text: str | None, evidence: list[EvidenceItem], evidence_artists: list[str]) -> ValidatedDisplay | None:
    """표시 이름 제안: 근거에 실제로 있고 원제·가수와 겹치지 않을 때만. 이 값은 항상 사람 검수 대상이다."""
    if not text:
        return None
    a = norm(text)
    if _basic_problem(a, song, evidence_artists) or _is_artist_name(a, song, evidence):
        return None
    sources, _ = _support(a, evidence)
    return ValidatedDisplay(text=text.strip(), sources=sources) if sources else None
