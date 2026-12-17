import re
from datetime import date, timedelta

from alias_pipeline.promo.hooks import HOOKS, PILLS, Hook, hook_for, real_rate

FORMATS = ("silhouette", "emoji", "neon", "chosung", "mosaic", "year")


def test_every_format_has_hooks():
    for f in FORMATS:
        assert f in HOOKS and len(HOOKS[f]) >= 2


def test_no_number_without_enough_plays():
    assert real_rate({"game_count": 29, "correct_rate": 40}) is None
    # PILLS 의 "3초" 처럼 정답률이 아닌 숫자는 허용 — 정답률(%)만 막는다
    for i in range(6):
        h = hook_for("silhouette", date(2026, 12, 17) + timedelta(days=i), i, None)
        assert isinstance(h, Hook)
        assert not re.search(r"%|정답률", h.pill)


def test_real_rate_shown_when_enough_plays():
    rate = real_rate({"game_count": 30, "correct_rate": 7.4})
    assert rate == 7
    assert hook_for("neon", date(2026, 12, 17), 0, rate).pill == "정답률 7%"


def test_rate_accepts_string_and_none():
    def r(v):
        return real_rate({"game_count": "50", "correct_rate": v})
    assert r("40") == 40
    assert r("0.00") == 0
    assert r(None) is None
    assert r("abc") is None


def test_hook_rotates_by_day():
    d = date(2026, 12, 17)
    assert hook_for("emoji", d, 1, None) == hook_for("emoji", d, 1, None)
    seen = {hook_for("emoji", d + timedelta(days=i), 1, None).line1 for i in range(6)}
    assert len(seen) > 1
    assert all(p in PILLS for p in {hook_for("year", d, s, None).pill for s in range(3)})


def test_pill_never_equals_bottom_line():
    from alias_pipeline.promo.hooks import BOTTOMS
    for fmt in BOTTOMS:
        for d in range(30):
            for salt in range(3):
                h = hook_for(fmt, date(2026, 12, 1) + timedelta(days=d), salt, None)
                assert h.pill != h.bottom


def test_real_rate_needs_finished_games_not_plays():
    # 시작 수가 많아도 끝까지 푼(기록된) 게임 수가 30 미만이면 정답률을 쓰지 않는다
    assert real_rate({"play_count": 500, "game_count": 5, "correct_rate": 40}) is None
    assert real_rate({"play_count": 500, "correct_rate": 0}) is None
    assert real_rate({"play_count": 500, "game_count": None, "correct_rate": 40}) is None


def test_neon_copy_does_not_claim_clearing():
    # 네온은 윤곽선만 빛나는 효과라 "점점 또렷/선명해진다" 는 거짓 문구를 쓰면 안 된다
    from alias_pipeline.promo.copy import A_COPY
    for c in A_COPY["neon"]:
        assert "또렷" not in c["desc"] and "선명" not in c["desc"]
