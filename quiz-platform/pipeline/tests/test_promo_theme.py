from datetime import date, timedelta

import numpy as np
from PIL import Image

from alias_pipeline.promo import theme
from alias_pipeline.promo.render import load_fonts


def test_theme_rotates_by_day():
    d = date(2026, 12, 17)
    names = {theme.theme_for(d + timedelta(days=i), 0) for i in range(3)}
    assert names == {"blue", "purple", "pink"}


def test_same_day_slots_differ():
    d = date(2026, 12, 17)
    assert len({theme.theme_for(d, s) for s in (0, 1, 2)}) == 3


def test_display_font_falls_back_when_missing():
    assert load_fonts({"PROMO_DISPLAY_FONT": "nope.otf"}).display == load_fonts({}).text


def test_background_is_full_size_and_cached():
    a = theme.background("blue")
    b = theme.background("blue")
    assert a.size == (1080, 1920)
    assert np.array_equal(np.asarray(a), np.asarray(b))


def _bar_pixels(frac):
    fonts = load_fonts({})
    img = Image.new("RGB", (1080, 1920), (0, 0, 0))
    color = (60, 230, 90)
    theme.progress_bar(img, fonts, frac, 3, color)
    a = np.asarray(img)
    return int((a == np.array(color)).all(-1).sum())


def test_progress_bar_fill_shrinks():
    assert _bar_pixels(0.2) < _bar_pixels(0.9)


def test_draw_functions_modify_image():
    fonts = load_fonts({})
    img = theme.background("pink").copy()
    before = np.asarray(img).copy()
    theme.hook_title(img, fonts, "선만 보고", "이 캐릭터는?", "오타쿠 판별기", (20, 20, 30))
    theme.number_badge(img, fonts, 5)
    theme.photo_frame(img, Image.new("RGB", (400, 300), (200, 50, 50)))
    theme.bottom_line(img, fonts, "몇 초 만에 맞혔어요?")
    assert not np.array_equal(before, np.asarray(img))
