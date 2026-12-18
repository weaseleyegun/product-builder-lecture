"""그날 홍보 묶음에 넣을 공개 퀴즈 문제 고르기. 순수 함수(입출력·상태 변경 없음).

고르는 순서: A 영상 2개 → B(본곡 + 예비 곡) → 커뮤니티 글 1개.
A 영상 하나는 한 주제(topics.py)의 문제 3개로 만든다. 주제·형식은 날짜로 정한다(A1 연예인, A2 6일 주기).
같은 문제·같은 곡은 묶음에서 한 번만, 퀴즈는 항목(영상·B 곡·커뮤니티)끼리 겹치지 않는다.
A 영상 안에서는 한 퀴즈에서 3문제를 모두 가져오는 것을 먼저 노린다.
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
from alias_pipeline.promo.topics import (
    SUBJECT_QUESTION, TOPIC_LABEL, a1_topics, a2_topics, format_order, question_subject, ro, topic_of,
)
from alias_pipeline.text import norm

# A 영상 형식 전체(주제별로 쓸 수 있는 형식은 topics.TOPIC_FORMATS)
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
    topic: str | None = None  # topics.TOPICS 중 하나(주제 없이 만든 샘플 영상은 None)


class CmItem(BaseModel):
    ref: str
    questions: list[dict]
    fallback: bool = False  # 애니 제목 문제가 모자라 일반 사진 문제로 채운 경우


class PackPlan(BaseModel):
    a: list[AItem] = Field(default_factory=list)
    b: list[dict] = Field(default_factory=list)
    cm: CmItem | None = None
    short: list[str] = Field(default_factory=list)
    next_a: int = 0  # 예전 형식 순번(이제 A 주제·형식은 날짜로 정한다). 상태 파일 호환용으로 그대로 넘긴다
    next_cm: int = 0
    notes: list[str] = Field(default_factory=list)  # 주제를 대신한 일 등 알릴 것(실행 알림으로 간다)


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


def _topic_photo_prompt(q: dict) -> dict | None:
    """주제 사진 문제: 퀴즈의 문제 문구를 그대로, 비었으면 주제에 맞는 문구(사진 위에 엉뚱한 문구가 뜨지 않게)."""
    if q.get("kind") != "photo":
        return None
    text = str(q.get("question_text") or "").strip()
    return {**q, "prompt": text or SUBJECT_QUESTION.get(question_subject(q) or "", "이 사진은?")}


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

    def __init__(self, reserved_quiz: str | None, quiz_last: dict[str, str] | None = None):
        self.quiz_last = quiz_last or {}   # 퀴즈 → 그 퀴즈 문제를 마지막으로 쓴 날(YYYY-MM-DD)
        self.quizzes: set[str] = set()
        self.qids: set[str] = set()
        self.songs: set[tuple[str, str]] = set()
        self.reserved_quiz = reserved_quiz

    def take(self, cands: list[dict], make: Callable[[dict], dict | None], n: int,
             allow_reserved: bool = False) -> list[dict]:
        """후보에서 퀴즈가 모두 다른 n 개를 모은다(B 곡·커뮤니티). 모자라면 아무것도 쓰지 않고 [] (묶음 기록도 그대로)."""
        got, quizzes, songs = [], set(), set()
        for q in cands:
            quiz, qid, key = q.get("quiz_id"), q.get("question_id"), _song_key(q)
            if qid in self.qids or quiz in self.quizzes or quiz in quizzes:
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

    def take_topic(self, cands: list[dict], make: Callable[[dict], dict | None], n: int) -> list[dict]:
        """한 주제의 후보에서 n 개. 모자라면 [] (묶음 기록 그대로).
        - n 개 이상 쓸 수 있는 퀴즈가 있으면 그중 가장 덜 최근에 쓴 퀴즈 하나에서 모두(안 쓴 퀴즈가 먼저,
          같으면 후보 순서 = 날짜로 섞은 순서). 같은 주제가 이어지는 날에도 퀴즈가 바뀐다.
        - 없으면 쓸 수 있는 문제가 가장 많은 퀴즈부터 채우고 같은 주제의 다른 퀴즈로 메운다.
        어느 경우든 첫 문제는 가장 많이 나온 퀴즈의 문제다(고정 댓글 링크)."""
        groups: dict[str, list[tuple[dict, tuple[str, str] | None]]] = {}
        for q in cands:
            quiz, qid, key = q.get("quiz_id"), q.get("question_id"), _song_key(q)
            if qid in self.qids or quiz in self.quizzes or quiz == self.reserved_quiz:
                continue
            if key and key in self.songs:
                continue
            item = make(q)
            if item is not None:
                groups.setdefault(quiz, []).append((item, key))
        def distinct(g):   # 같은 곡은 한 번만 세어 실제로 뽑을 수 있는 개수
            return len({k for _, k in g if k}) + sum(1 for _, k in g if not k)
        full = [g for g in groups.values() if distinct(g) >= n]
        if full:   # sorted 는 안정 정렬: 같으면 먼저 나온 퀴즈
            order = sorted(full, key=lambda g: self.quiz_last.get(g[0][0].get("quiz_id"), ""))[:1]
        else:
            order = sorted(groups.values(), key=len, reverse=True)
        got, songs = [], set()
        for group in order:
            for item, key in group:
                if key and key in songs:
                    continue
                got.append(item)
                if key:
                    songs.add(key)
                if len(got) == n:
                    break
            if len(got) == n:
                break
        if len(got) < n:
            return []
        self.quizzes |= {q.get("quiz_id") for q in got}
        self.songs |= songs
        self.qids |= {q["question_id"] for q in got}
        return got


def _a_maker(fmt: str, table: dict) -> Callable[[dict], dict | None]:
    return {
        "emoji": lambda q: _emoji_prompt(q, table),
        "chosung": _chosung_prompt,
        "silhouette": _topic_photo_prompt,
        "neon": _topic_photo_prompt,
        "mosaic": _topic_photo_prompt,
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


def _topic_item(pack: _Pack, by_topic: dict[str, list[dict]], topic: str, today: date,
                table: dict) -> AItem | None:
    """주제 하나로 A 영상 하나. 그날 형식부터 차례로 시도한다(연도는 연도 문제, 이모지·초성은 노래 문제만)."""
    for fmt in format_order(topic, today):
        got = pack.take_topic(by_topic.get(topic, []), _a_maker(fmt, table), A_QUESTIONS)
        if got:
            return AItem(format=fmt, questions=got, topic=topic)
    return None


def _pick_a(pack: _Pack, cands: list[dict], today: date, table: dict,
            short: list[str], notes: list[str]) -> list[AItem]:
    """A1(연예인) → A2(6일 주기). 그날 주제를 못 채우면 순서대로 다음 주제를 쓰고 notes 에 한 줄 남긴다."""
    by_topic: dict[str, list[dict]] = {}
    for q in cands:
        t = topic_of(q)
        if t:
            by_topic.setdefault(t, []).append(q)
    a: list[AItem] = []
    a1_topic: str | None = None
    for slot in ("A1", "A2"):
        order = a1_topics(today) if slot == "A1" else a2_topics(today, a1_topic)
        item = next((it for it in (_topic_item(pack, by_topic, t, today, table) for t in order) if it), None)
        want = TOPIC_LABEL[order[0]]
        if item is None:
            short.append(f"{slot} 주제 {want}: 어느 주제도 문제가 {A_QUESTIONS}개 미만이라 건너뜀")
            continue
        if item.topic != order[0]:
            notes.append(f"{slot} 주제 {want}: 문제가 모자라 {ro(TOPIC_LABEL[item.topic])} 대신")
        if slot == "A1":
            a1_topic = item.topic
        a.append(item)
    if len(a) < A_PER_DAY:
        short.append(f"A 영상 {len(a)}/{A_PER_DAY}개만 만듦")
    return a


def pick_pack(pool: list[dict], st: PromoState, today: date, suspects: set[str], deny: set[str],
              emoji_table: list[dict], prefer_quiz_id: str | None) -> PackPlan:
    rng = random.Random(today.toordinal())
    table = {(norm(r["artist"]), norm(r["title"])): r["emoji"] for r in emoji_table}
    cands = eligible(pool, st, today, suspects, deny)
    rng.shuffle(cands)
    quiz_last: dict[str, str] = {}
    for q in pool:
        day = st.used.get(q.get("question_id") or "")
        if day and q.get("quiz_id"):
            quiz_last[q["quiz_id"]] = max(quiz_last.get(q["quiz_id"], ""), day)
    pack = _Pack(prefer_quiz_id, quiz_last)
    short: list[str] = []

    # A: 날짜로 정한 주제(A1 연예인 → A2 주기), 영상 하나 = 한 주제
    notes: list[str] = []
    a = _pick_a(pack, cands, today, table, short, notes)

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

    return PackPlan(a=a, b=b, cm=cm, short=short, notes=notes, next_a=st.next_a, next_cm=st.next_cm + 1)
