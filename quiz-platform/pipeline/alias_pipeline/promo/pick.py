"""그날 홍보 묶음에 넣을 공개 퀴즈 문제 고르기. 순수 함수(입출력·상태 변경 없음).

고르는 순서: A 영상 2개 → B(본곡 + 예비 곡) → 커뮤니티 글 1개.
한 묶음 안에서 같은 퀴즈·같은 문제·같은 곡은 한 번만 쓴다.
A 는 그날 P5 가 공개한 퀴즈(`prefer_quiz_id`)의 문제를 B 몫으로 남겨 둔다.
"""
import json
import random
import re
from datetime import date
from pathlib import Path
from typing import Callable

from pydantic import BaseModel, Field

from alias_pipeline.promo.chosung import chosung
from alias_pipeline.promo.state import PromoState
from alias_pipeline.text import norm

# 사진·글자 번갈아: 평소 2칸 전진이라 하루 = 사진 형식 1 + 글자 형식 1
A_FORMATS = ("silhouette", "emoji", "neon", "chosung", "mosaic", "year")
PHOTO_FORMATS = ("silhouette", "neon", "mosaic")  # 사진 문제를 쓰는 형식
CM_REFS = ("cm_kpop", "cm_anime")
REUSE_DAYS = 60
A_PER_DAY = 2
A_QUESTIONS = 3
B_SONGS = 2  # 본곡 + 예비 곡
CM_QUESTIONS = 3

_YEAR_EXPL = re.compile(r"^(.*) - (.*)은\(는\) \d{4}년에 발매")
_ANIME_TITLE = re.compile(r"애니|애니메이션|만화|게임")
_LATIN = re.compile(r"[A-Za-z]")
_PAREN_TAIL = re.compile(r"\s*[(（].*[)）]\s*$")


class AItem(BaseModel):
    format: str
    questions: list[dict]


class CmItem(BaseModel):
    ref: str
    questions: list[dict]
    fallback: bool = False  # 애니 제목 문제가 모자라 일반 사진 문제로 채운 경우


class PackPlan(BaseModel):
    a: list[AItem] = Field(default_factory=list)
    b: list[dict] = Field(default_factory=list)
    cm: CmItem | None = None
    short: list[str] = Field(default_factory=list)
    next_a: int = 0  # 성공하면 Task 7 이 상태에 넣을 다음 순번
    next_cm: int = 0


def load_emoji_table(path: Path) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_deny(path: Path) -> set[str]:
    return set(json.loads(Path(path).read_text(encoding="utf-8")))


def song_parts(q: dict) -> tuple[str, str] | None:
    """노래 문제는 정답 `가수 - 곡명`, 연도 문제는 해설에서 (가수, 곡명)."""
    if q.get("kind") == "song":
        ans = str(q.get("answer") or "")
        if " - " not in ans:
            return None
        artist, title = ans.split(" - ", 1)
        return artist.strip(), title.strip()
    if q.get("kind") == "year":
        m = _YEAR_EXPL.match(str(q.get("explanation") or ""))
        return (m.group(1).strip(), m.group(2).strip()) if m else None
    return None


def _song_key(q: dict) -> tuple[str, str] | None:
    p = song_parts(q)
    return (norm(p[0]), norm(p[1])) if p else None


def _recently_used(st: PromoState, qid: str, today: date) -> bool:
    day = st.used.get(qid)
    if day is None:
        return False
    try:
        return (today - date.fromisoformat(day)).days <= REUSE_DAYS
    except ValueError:
        return True  # 읽을 수 없는 기록은 쓴 것으로 본다


def eligible(pool: list[dict], st: PromoState, today: date, suspects: set[str], deny: set[str]) -> list[dict]:
    """60일 안에 쓴 문제, 의심 문제, DENY 가수의 노래·연도 문제를 뺀다."""
    deny_keys = {norm(d) for d in deny} - {""}
    out = []
    for q in pool:
        qid = q.get("question_id")
        if not qid or qid in suspects or _recently_used(st, qid, today):
            continue
        parts = song_parts(q)
        if parts and norm(parts[0]) in deny_keys:
            continue
        out.append(q)
    return out


# --- 형식별 prompt -----------------------------------------------------------

def _with_song(q: dict, prompt) -> dict:
    artist, title = song_parts(q)
    return {**q, "artist": artist, "title": title, "prompt": prompt}


def _emoji_prompt(q: dict, table: dict) -> dict | None:
    key = _song_key(q) if q.get("kind") == "song" else None
    return _with_song(q, table[key]) if key in table else None


def _chosung_prompt(q: dict) -> dict | None:
    parts = song_parts(q) if q.get("kind") == "song" else None
    if not parts:
        return None
    title = _PAREN_TAIL.sub("", parts[1])  # 괄호 속 다른 언어 제목은 정답을 드러낸다
    if _LATIN.search(title):  # 영어가 섞인 곡명은 초성이 반쯤 정답이거나 알아볼 수 없다
        return None
    c = chosung(title)
    return _with_song(q, c) if c else None


def _mosaic_prompt(q: dict) -> dict | None:
    return {**q, "prompt": q.get("question_text")} if q.get("kind") == "photo" else None


def _year_prompt(q: dict) -> dict | None:
    opts = q.get("options") or []
    if q.get("kind") != "year" or len(opts) != 4 or not song_parts(q):
        return None
    return _with_song(q, [str(o.get("text")) for o in opts])


def _song_prompt(q: dict, table: dict) -> dict | None:
    return _emoji_prompt(q, table) or _chosung_prompt(q)


def _text_prompt(q: dict) -> dict | None:
    """그림·영상 없이 글만으로 풀리는 문제(커뮤니티 카드용)."""
    text = (q.get("question_text") or "").strip()
    return {**q, "prompt": text} if q.get("kind") == "other" and text and not q.get("video_id") else None


# --- 고르기 ------------------------------------------------------------------

class _Pack:
    """한 묶음에서 이미 쓴 퀴즈·문제·곡."""

    def __init__(self, reserved_quiz: str | None):
        self.quizzes: set[str] = set()
        self.qids: set[str] = set()
        self.songs: set[tuple[str, str]] = set()
        self.reserved_quiz = reserved_quiz

    def take(self, cands: list[dict], make: Callable[[dict], dict | None], n: int,
             allow_reserved: bool = False, one_quiz_ok: bool = False) -> list[dict]:
        """후보에서 n 개를 모은다. 모자라면 아무것도 쓰지 않고 [] (묶음 기록도 그대로).
        one_quiz_ok: 이 항목 안에서는 같은 퀴즈를 여러 번 써도 된다(연도 영상). 묶음의 다른 항목과는 여전히 겹치지 않는다."""
        got, quizzes, songs = [], set(), set()
        for q in cands:
            quiz, qid, key = q.get("quiz_id"), q.get("question_id"), _song_key(q)
            if qid in self.qids or quiz in self.quizzes or (quiz in quizzes and not one_quiz_ok):
                continue
            if quiz == self.reserved_quiz and not allow_reserved:
                continue
            if key and (key in self.songs or key in songs):
                continue
            item = make(q)
            if item is None:
                continue
            got.append(item)
            quizzes.add(quiz)
            if key:
                songs.add(key)
            if len(got) == n:
                break
        if len(got) < n:
            return []
        self.quizzes |= quizzes
        self.songs |= songs
        self.qids |= {q["question_id"] for q in got}
        return got


def _a_maker(fmt: str, table: dict) -> Callable[[dict], dict | None]:
    return {
        "emoji": lambda q: _emoji_prompt(q, table),
        "chosung": _chosung_prompt,
        "silhouette": _mosaic_prompt,
        "neon": _mosaic_prompt,
        "mosaic": _mosaic_prompt,
        "year": _year_prompt,
    }[fmt]


def _b_order(songs: list[dict], table: dict, prefer_quiz_id: str | None, rng: random.Random) -> list[dict]:
    mixed = list(songs)
    rng.shuffle(mixed)  # 같은 순위 안에서는 날마다 다르게

    def rank(q):
        if prefer_quiz_id and q.get("quiz_id") == prefer_quiz_id:
            return (0, 0)
        if _song_key(q) in table:
            return (1, 0)
        return (2, -int(q.get("play_count") or 0))

    return sorted(mixed, key=rank)


def _advance(offsets: list[int]) -> int:
    """다음 날 순번이 오늘 순번에서 몇 칸 갈지. 같은 형식이 이틀 연속 첫 자리에 오지 않게 한다.
    - 건너뛴 형식 없이 2개(0, 1칸): 평소처럼 2칸.
    - 건너뛴 형식이 있었으면 오늘 두 번째 형식에서 시작한다(오늘 만들 수 있었고 첫 자리와 다르다).
    - 1개만 만들었으면 그다음 칸, 하나도 못 만들었으면 2칸."""
    if offsets == list(range(A_PER_DAY)):
        return A_PER_DAY
    if len(offsets) >= 2:
        return offsets[-1]
    if offsets:
        return offsets[0] + 1
    return A_PER_DAY


def pick_pack(pool: list[dict], st: PromoState, today: date, suspects: set[str], deny: set[str],
              emoji_table: list[dict], prefer_quiz_id: str | None) -> PackPlan:
    rng = random.Random(today.toordinal())
    table = {(norm(r["artist"]), norm(r["title"])): r["emoji"] for r in emoji_table}
    cands = eligible(pool, st, today, suspects, deny)
    rng.shuffle(cands)
    pack = _Pack(prefer_quiz_id)
    short: list[str] = []

    # A: 순번에서 시작해 형식을 돌며 만들 수 있는 것 2개
    a: list[AItem] = []
    offsets: list[int] = []  # 만든 형식이 순번에서 몇 칸 뒤였는지
    for i in range(len(A_FORMATS)):
        if len(a) == A_PER_DAY:
            break
        fmt = A_FORMATS[(st.next_a + i) % len(A_FORMATS)]
        # 연도 문제는 퀴즈 두 개에 몰려 있어, 연도 영상 하나는 한 퀴즈에서 3문제를 모두 가져와도 된다
        got = pack.take(cands, _a_maker(fmt, table), A_QUESTIONS, one_quiz_ok=(fmt == "year"))
        if got:
            a.append(AItem(format=fmt, questions=got))
            offsets.append(i)
        else:
            short.append(f"A {fmt}: 쓸 수 있는 문제가 {A_QUESTIONS}개 미만이라 건너뜀")
    if len(a) < A_PER_DAY:
        short.append(f"A 영상 {len(a)}/{A_PER_DAY}개만 만듦")

    # B: 그날 P5 퀴즈 → 이모지 표 곡 → 플레이 많은 퀴즈
    b: list[dict] = []
    for q in _b_order([q for q in cands if q.get("kind") == "song"], table, prefer_quiz_id, rng):
        got = pack.take([q], lambda x: _with_song(x, None) if song_parts(x) else None, 1, allow_reserved=True)
        b += got
        if len(b) == B_SONGS:
            break
    if not b:
        short.append("B: 쓸 수 있는 노래 문제가 없음")
    elif len(b) < B_SONGS:
        short.append("B: 예비 곡 없음")

    # 커뮤니티: cm_kpop ↔ cm_anime 번갈아
    ref = CM_REFS[st.next_cm % len(CM_REFS)]
    cm_q: list[dict] = []
    fallback = False
    if ref == "cm_kpop":
        cm_q = pack.take(cands, lambda q: _song_prompt(q, table) if q.get("kind") == "song" else None,
                         CM_QUESTIONS, allow_reserved=True)
    else:
        anime = [q for q in cands if _ANIME_TITLE.search(str(q.get("quiz_title") or ""))]
        cm_q = pack.take(anime, lambda q: _song_prompt(q, table) or _text_prompt(q), CM_QUESTIONS,
                         allow_reserved=True)
        if not cm_q:
            cm_q = pack.take(cands, _mosaic_prompt, CM_QUESTIONS, allow_reserved=True)
            fallback = bool(cm_q)
    cm = CmItem(ref=ref, questions=cm_q, fallback=fallback) if cm_q else None
    if cm is None:
        short.append(f"커뮤니티 {ref}: 쓸 수 있는 문제가 {CM_QUESTIONS}개 미만")

    return PackPlan(a=a, b=b, cm=cm, short=short,
                    next_a=st.next_a + _advance(offsets), next_cm=st.next_cm + 1)
