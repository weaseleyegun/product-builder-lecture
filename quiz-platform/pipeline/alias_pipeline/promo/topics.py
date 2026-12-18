"""A 영상 주제: 한 영상 = 한 주제. 퀴즈 제목·문제 종류(kind)로 주제를 정하고, 날짜로 그날 A1·A2 주제와 형식을 정한다.

순수 함수(입출력·상태 없음). 날짜는 `today.toordinal()` 만 쓴다(성공한 날에만 늘어나는 순번이 아니라서
실행을 건너뛴 날이 있어도 일정이 밀리지 않는다).

- A1(12시): 늘 연예인. 날마다 celeb_photo ↔ kpop_song 을 번갈아 쓴다.
- A2(19시): 6일 주기 [연예인, 음식, 연예인, 명소, 연예인, 애니/동물(번갈아)].
  A2 가 연예인이면 그날 A1 이 쓰지 않은 쪽을 쓴다(연예인 사진은 하루 3장까지만).
"""
from datetime import date

# (주제, 쓰는 문제 종류, 퀴즈 제목 낱말) — 앞에서부터 맞는 첫 주제
_RULES: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("celeb_photo", ("photo",), ("아이돌", "K-POP", "축구 스타", "얼굴")),
    ("kpop_song", ("song", "year"),
     ("K-POP", "걸그룹", "보이그룹", "아이돌", "HYBE", "SM엔터", "JYP", "YG", "4세대", "3세대")),
    ("food_photo", ("photo",), ("음식", "요리")),
    ("place_photo", ("photo",), ("명소",)),
    ("anime_photo", ("photo",), ("애니",)),
    ("animal_photo", ("photo",), ("동물",)),
    ("art_photo", ("photo",), ("명화",)),
)
TOPICS = tuple(r[0] for r in _RULES)
CELEB = ("celeb_photo", "kpop_song")

_PHOTO3 = ("silhouette", "neon", "mosaic")
TOPIC_FORMATS: dict[str, tuple[str, ...]] = {
    "celeb_photo": _PHOTO3,
    "anime_photo": _PHOTO3,
    "animal_photo": _PHOTO3,
    "place_photo": ("silhouette", "mosaic"),   # 풍경은 네온 윤곽선이 어울리지 않는다
    "food_photo": ("mosaic",),
    "art_photo": ("mosaic",),
    "kpop_song": ("emoji", "chosung", "year"),
}

TOPIC_LABEL = {
    "celeb_photo": "연예인 사진", "kpop_song": "K-POP 노래", "food_photo": "음식", "place_photo": "명소",
    "anime_photo": "애니", "animal_photo": "동물", "art_photo": "명화",
}

# A2 6일 주기. "celeb" = A1 이 쓰지 않은 연예인 주제, "extra" = 애니/동물 번갈아
A2_CYCLE = ("celeb", "food_photo", "celeb", "place_photo", "celeb", "extra")
EXTRA = ("anime_photo", "animal_photo")

# 같은 주제가 몇 일마다 돌아오는지: 형식은 '몇 번째로 돌아왔나'(turn)로 돌린다.
# 날짜 그대로 돌리면 6일 주기 칸에 묶인 주제(명소 등)는 늘 같은 형식만 나온다.
_PERIOD = {"celeb_photo": 2, "kpop_song": 2, "food_photo": 6, "place_photo": 6,
           "anime_photo": 12, "animal_photo": 12, "art_photo": 1}

# 문제에 문구가 없을 때 쓰는 문제 문구(주제별 대상)
SUBJECT_QUESTION = {
    "idol": "이 아이돌은 누구일까요?", "player": "이 축구 선수는 누구일까요?",
    "group": "이 K-POP 그룹은 누구일까요?", "star": "이 스타는 누구일까요?",
    "food": "이 음식의 이름은 무엇일까요?", "place": "이곳은 어디일까요?",
    "anime": "이 캐릭터는 누구일까요?", "animal": "이 동물의 이름은 무엇일까요?", "art": "이 작품의 제목은 무엇일까요?",
}
_SUBJECT = {"kpop_song": "kpop", "food_photo": "food", "place_photo": "place", "anime_photo": "anime",
            "animal_photo": "animal", "art_photo": "art"}


def topic_of(q: dict) -> str | None:
    """문제 하나의 주제. A 영상에 쓰지 않는 문제(글 문제, 주제 낱말 없는 퀴즈)는 None."""
    kind, title = q.get("kind"), str(q.get("quiz_title") or "")
    for topic, kinds, words in _RULES:
        if kind in kinds and any(w in title for w in words):
            return topic
    return None


def _celeb_noun(title: str) -> str:
    if "축구" in title:
        return "player"
    if "그룹" in title:
        return "group"
    return "idol"


def subject_of(topic: str | None, questions: list[dict]) -> str | None:
    """문구에 쓸 대상: 연예인 사진은 문제들의 퀴즈 제목으로 idol·group·player, 섞였으면 star."""
    if topic == "celeb_photo":
        nouns = {_celeb_noun(str(q.get("quiz_title") or "")) for q in questions}
        return nouns.pop() if len(nouns) == 1 else "star"
    return _SUBJECT.get(topic) if topic else None


def question_subject(q: dict) -> str | None:
    """문제 하나의 대상(문제 문구가 비었을 때 쓸 SUBJECT_QUESTION 키)."""
    return subject_of(topic_of(q), [q])


def _uniq(items: list[str]) -> list[str]:
    out: list[str] = []
    for t in items:
        if t not in out:
            out.append(t)
    return out


def a1_topics(today: date) -> list[str]:
    """A1 이 시도할 주제 순서: 그날 연예인 주제 → 다른 연예인 주제 → 나머지 주제."""
    d = today.toordinal()
    return _uniq([CELEB[d % 2], CELEB[(d + 1) % 2], *TOPICS])


def a2_topics(today: date, a1_topic: str | None) -> list[str]:
    """A2 가 시도할 주제 순서: 주기의 그날 칸 → 주기의 다음 칸들 → 나머지 주제. A1 이 쓴 주제는 뺀다."""
    d = today.toordinal()
    if a1_topic in CELEB:
        celeb = CELEB[1 - CELEB.index(a1_topic)]
    else:
        celeb = CELEB[(d + 1) % 2]
    extra = EXTRA[(d // len(A2_CYCLE)) % 2]
    order: list[str] = []
    for i in range(len(A2_CYCLE)):
        slot = A2_CYCLE[(d + i) % len(A2_CYCLE)]
        if slot == "celeb":
            order.append(celeb)
        elif slot == "extra":
            order += [extra, EXTRA[1 - EXTRA.index(extra)]]
        else:
            order.append(slot)
    return [t for t in _uniq(order + list(TOPICS)) if t != a1_topic]


def format_order(topic: str, today: date) -> list[str]:
    """주제의 형식을 날짜(그 주제가 돌아온 번째)로 돌린 순서. 앞 형식을 못 만들면 다음 형식을 쓴다."""
    fmts = TOPIC_FORMATS[topic]
    k = (today.toordinal() // _PERIOD.get(topic, 1)) % len(fmts)
    return list(fmts[k:] + fmts[:k])


def ro(word: str) -> str:
    """'~로/~으로' 조사를 붙인다(받침이 있으면 '으로', ㄹ 받침은 '로')."""
    last = word[-1:] or " "
    code = ord(last) - 0xAC00
    if 0 <= code < 11172 and code % 28 not in (0, 8):
        return word + "으로"
    return word + "로"
