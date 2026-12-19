"""상수. DEFAULT_MODEL·K_YT 는 골든셋 48곡 모델 비교(docs/alias-pipeline/model-comparison.md, 2026-12-11)로 확정했다."""
from pathlib import Path

from .text import norm

REPO = Path(__file__).resolve().parents[2]  # quiz-platform/

OLLAMA_URL = "http://127.0.0.1:11434"  # 로컬 전용(127.0.0.1)
DEFAULT_MODEL = "qwen3:8b"
# 퀴즈 생성(P5)만 쓰는 Gemini 모델. 무료 등급만 쓴다(유료 결제 안 함, 2026-12-16 결정).
# 무료 한도는 모델마다 하루 20회라, 앞 모델의 하루 한도가 차면 다음 모델로 넘어간다. 첫째는 별칭 이름이라
# Google 이 옛 모델을 내려도 그대로 돈다(2026-12-16 기준 gemini-3.8-flash). 목록의 모델이 없어지면(404) 빼면 된다.
# 로컬 qwen3:8b 는 측정에서 곡-가수 짝을 자주 틀려 8개 주제 모두 30곡을 못 채웠다. 키가 없으면 Ollama 로 돌아간다.
GEN_GEMINI_MODELS = ("gemini-flash-latest", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash")
K_YT = 2             # HIGH 등급에 필요한 유튜브 한국어 제목 수
MAX_ALIASES = 6      # 곡당 유지하는 별칭 상한
MIN_HIGH_LEN = 4     # 정규화 길이가 이보다 짧은 별칭은 자동 적용(HIGH) 금지
MIN_HIGH_LEN_OFFICIAL = 3   # 공식 유튜브 채널이 "원제 (별칭)" 으로 적은 경우의 하한(폰서트·박수쳐)

# 별칭으로 쓸 수 없는 일반어(정규화 형태). 서버(src/quality/constants.js GENERIC_WORDS)가 따로 한 번 더 거른다.
GENERIC_ALIASES = frozenset(norm(w) for w in ["영상", "노래", "음악", "오프닝", "엔딩", "주제가", "OST", "애니", "main",
    # 제목 괄호에 흔히 붙는 설명("Phonecert (라이브)") — 곡 이름이 아니다
    "가사", "라이브", "자막", "한글자막", "뮤직비디오", "뮤비", "직캠", "커버", "안무", "응원법", "리액션", "티저",
    "한국어", "한국어 버전", "일본어 버전", "풀버전", "교차편집", "노래방"])

# 인증 배지가 있을 때만 공식으로 인정하는 소속사·유통사 채널. 배지만으로는 부족하고(개인 채널도 받는다) 이름만으로도 부족하다(사칭).
# 방송사는 커버·메들리가 많아 넣지 않는다. 가수 본인 채널은 '공식 아티스트' 배지로 알아본다.
OFFICIAL_YT_CHANNELS = frozenset(norm(c) for c in [
    "1theK (원더케이)", "1theK Originals - 원더케이 오리지널", "Stone Music Entertainment", "HYBE LABELS", "SMTOWN",
    "JYP Entertainment", "YG ENTERTAINMENT", "starshipTV", "Antenna 안테나",
])

CACHE_DIR = REPO / "docs" / "private" / "alias-cache"
RUNS_DIR = REPO / "docs" / "private" / "alias-runs"

# 일반 클라이언트 이름만 쓴다(이메일 등 개인정보 금지).
UA = "QuizRankAliasPipeline/0.1 (https://quiz-rank.com)"
