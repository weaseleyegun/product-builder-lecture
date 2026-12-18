"""첫 화면 자극 문구(LLM 없음). 형식별 문구를 날짜+salt 로 돌려 쓴다(같은 날이면 같은 결과).

subject(topics.subject_of)를 넘기면 주제에 맞는 문구를 쓴다: 사진은 1줄 = 형식("실루엣만 보고"),
2줄 = 대상("이 아이돌 누구?"), K-POP 노래는 "K-POP" 을 넣은 문구. 없으면 예전 형식별 문구.

낚시·사실과 다른 문구는 쓰지 않는다. 정답률 숫자는 실제 집계(플레이 30회 이상)일 때만 보여 준다."""
from datetime import date

from pydantic import BaseModel

MIN_PLAYS = 30

PILLS = ("찐팬만 아는 문제", "오타쿠 판별기", "3초 안에 맞혀 봐요")

RED = (235, 30, 60)
DARK = (20, 20, 30)

# (1줄, 2줄) — 1줄 10자, 2줄 9자 안팎
HOOKS: dict[str, list[tuple[str, str]]] = {
    "silhouette": [("실루엣만 보고", "맞히면 천재"), ("그림자만 보고", "3초 컷?")],
    "emoji": [("이모지만 보고", "노래 맞히기"), ("이모지 몇 개로", "맞힐 수 있어?"), ("이모지 힌트", "알면 찐팬")],
    "neon": [("선만 보고", "이 캐릭터는?"), ("윤곽선만 남았다", "누구게?")],
    "chosung": [("초성만 보고", "노래 맞히기"), ("ㅊㅅ만 보여도", "알겠어?"), ("초성 힌트로", "몇 개 맞혀?")],
    "mosaic": [("모자이크 속", "누구게?"), ("점점 선명해진다", "언제 알았어?")],
    "year": [("이 노래 발매", "몇 년도?"), ("연도만 맞혀도", "음악 덕후"), ("발매 연도", "기억나?")],
}

# 주제 영상의 사진 1줄(형식별)과 2줄(대상별)
PHOTO_LINE1: dict[str, tuple[str, ...]] = {
    "silhouette": ("실루엣만 보고", "그림자만 보고"),
    "neon": ("선만 보고", "윤곽선만 남았다"),
    "mosaic": ("모자이크 속", "점점 선명해진다"),
}
SUBJECT_LINE: dict[str, str] = {
    "idol": "이 아이돌 누구?", "group": "이 그룹 누구?", "player": "이 선수 누구?", "star": "이 스타 누구?",
    "food": "이 음식 이름은?", "place": "여기 어디게?", "anime": "이 캐릭터는?", "animal": "이 동물 이름은?",
    "art": "이 명화 제목은?",
}
# K-POP 노래 주제의 글자 형식 문구
TOPIC_HOOKS: dict[str, list[tuple[str, str]]] = {
    "emoji": [("이모지만 보고", "K-POP 노래 맞히기"), ("이모지 힌트", "알면 K-POP 찐팬")],
    "chosung": [("초성만 보고", "K-POP 노래 맞히기"), ("초성 힌트로", "몇 곡 맞혀?")],
    "year": [("이 K-POP 발매", "몇 년도?"), ("발매 연도", "K-POP 기억나?")],
}
# 대상별 알약(정답률이 없을 때). 애니만 '오타쿠' 문구를 쓴다
SUBJECT_PILLS: dict[str, tuple[str, ...]] = {
    "anime": PILLS,
    "food": ("3초 안에 맞혀 봐요", "몇 개 맞힐까?"), "place": ("3초 안에 맞혀 봐요", "몇 개 맞힐까?"),
    "animal": ("3초 안에 맞혀 봐요", "몇 개 맞힐까?"), "art": ("3초 안에 맞혀 봐요", "몇 개 맞힐까?"),
}
FAN_PILLS = ("찐팬만 아는 문제", "3초 안에 맞혀 봐요")   # 연예인·K-POP

BOTTOMS: dict[str, str] = {
    "silhouette": "3초 안에 맞혀 봐요",
    "emoji": "몇 개 맞혔어요?",
    "neon": "몇 초 만에 맞혔어요?",
    "chosung": "몇 개 맞혔어요?",
    "mosaic": "점점 선명해져요",
    "year": "몇 년도일까요?",
}


class Hook(BaseModel):
    line1: str
    line2: str
    pill: str
    pill_color: tuple[int, int, int]
    bottom: str


def real_rate(q: dict) -> int | None:
    """끝까지 푼(기록된) 게임 수 game_count 가 충분하고 정답률이 숫자일 때만 반올림한 정수(0~100), 아니면 None."""
    try:
        if int(q.get("game_count")) < MIN_PLAYS:
            return None
        rate = float(q.get("correct_rate"))
    except (TypeError, ValueError):
        return None
    if rate != rate or not 0 <= rate <= 100:  # NaN·범위 밖 제외
        return None
    return round(rate)


def _lines(fmt: str, subject: str | None, n: int) -> tuple[str, str]:
    if subject in SUBJECT_LINE and fmt in PHOTO_LINE1:
        l1 = PHOTO_LINE1[fmt]
        return l1[n % len(l1)], SUBJECT_LINE[subject]
    if subject == "kpop" and fmt in TOPIC_HOOKS:
        return TOPIC_HOOKS[fmt][n % len(TOPIC_HOOKS[fmt])]
    return HOOKS[fmt][n % len(HOOKS[fmt])]


def hook_for(fmt: str, today: date, salt: int, rate: int | None, subject: str | None = None) -> Hook:
    """형식·날짜·salt(·주제 대상)로 문구를 고른다. rate 가 있으면 정답률을, 없으면 알약 문구를 돌려 쓴다."""
    n = today.toordinal() + salt
    line1, line2 = _lines(fmt, subject, n)
    bottom = BOTTOMS[fmt]
    if rate is None:
        pills = SUBJECT_PILLS.get(subject, FAN_PILLS) if subject else PILLS
        pill, color = pills[n % len(pills)], (RED if n % 3 else DARK)
        if pill == bottom:   # 알약과 아래 문구가 같으면 다음 알약으로 넘긴다
            pill = pills[(n + 1) % len(pills)]
    else:
        pill, color = f"정답률 {rate}%", RED
    return Hook(line1=line1, line2=line2, pill=pill, pill_color=color, bottom=bottom)
