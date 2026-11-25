"""텍스트 유틸. `norm`은 js/utils/answer-match.js 의 `normalize`와 같은 결과를 내야 한다
(pipeline/tests/norm_vectors.json 을 두 언어가 함께 검증한다)."""
import re
import unicodedata

# 글자·숫자가 아닌 것(밑줄 포함)은 모두 지운다 — JS: /[^\p{L}\p{N}]/gu
_NON_ALNUM = re.compile(r"[\W_]+")
_HANGUL = re.compile(r"[ㄱ-ㆎ가-힣]")
_KANA_OR_HAN = re.compile(r"[぀-ヿ㐀-鿿]")


def norm(s: str) -> str:
    return _NON_ALNUM.sub("", unicodedata.normalize("NFKC", "" if s is None else str(s)).lower())


def has_hangul(s: str) -> bool:
    return bool(_HANGUL.search(s or ""))


def has_kana_or_han(s: str) -> bool:
    return bool(_KANA_OR_HAN.search(s or ""))


def contains_norm(haystack: str, needle: str) -> bool:
    n = norm(needle)
    return bool(n) and n in norm(haystack)
