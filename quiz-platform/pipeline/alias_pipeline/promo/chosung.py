"""곡명 → 초성 문제. 한글 음절만 초성으로 바꾸고 나머지 글자(공백·영어·숫자)는 그대로 둔다."""

_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_FIRST, _LAST = 0xAC00, 0xD7A3


def chosung(title: str) -> str | None:
    """한글 음절이 2자 미만이면 None(빈 초성 화면을 만들지 않는다)."""
    out, n = [], 0
    for c in (title or "").strip():
        o = ord(c)
        if _FIRST <= o <= _LAST:
            out.append(_CHO[(o - _FIRST) // 588])
            n += 1
        else:
            out.append(c)
    return "".join(out) if n >= 2 else None
