"""상수. DEFAULT_MODEL·K_YT 는 Task 9(모델 비교, P0 관문)에서 측정한 값으로 확정한다."""
from pathlib import Path

from .text import norm

REPO = Path(__file__).resolve().parents[2]  # quiz-platform/

OLLAMA_URL = "http://127.0.0.1:11434"  # 로컬 전용(127.0.0.1)
DEFAULT_MODEL = "qwen3:8b"
K_YT = 2             # HIGH 등급에 필요한 유튜브 한국어 제목 수
MAX_ALIASES = 6      # 곡당 유지하는 별칭 상한
MIN_HIGH_LEN = 4     # 정규화 길이가 이보다 짧은 별칭은 자동 적용(HIGH) 금지

# 별칭으로 쓸 수 없는 일반어(정규화 형태). 서버(src/quality/constants.js GENERIC_WORDS)가 따로 한 번 더 거른다.
GENERIC_ALIASES = frozenset(norm(w) for w in ["영상", "노래", "음악", "오프닝", "엔딩", "주제가", "OST", "애니", "main"])

CACHE_DIR = REPO / "docs" / "private" / "alias-cache"
RUNS_DIR = REPO / "docs" / "private" / "alias-runs"

# 일반 클라이언트 이름만 쓴다(이메일 등 개인정보 금지).
UA = "QuizRankAliasPipeline/0.1 (personal project)"
