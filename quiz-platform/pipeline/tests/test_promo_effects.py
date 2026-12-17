"""홍보 쇼츠 사진 효과 테스트."""
import sys

import numpy as np
from PIL import Image, ImageDraw

from alias_pipeline.promo import effects
from alias_pipeline.promo.render import load_fonts

DISPLAY = load_fonts({}).display


def test_cover_fills_box_from_tall_small_image():
    pic = Image.new("RGB", (225, 350), (200, 50, 50))
    assert effects.cover(pic, 860, 860).size == (860, 860)


def test_mosaic_block_shrinks_smoothly():
    assert effects.mosaic_block(0, 4) == 64
    assert effects.mosaic_block(4, 4) == 6
    vals = [effects.mosaic_block(4 * i / 119, 4) for i in range(120)]
    assert all(a >= b for a, b in zip(vals, vals[1:]))
    assert len(set(vals)) >= 10


def _mask_with_ratio(ratio: float) -> Image.Image:
    m = Image.new("L", (100, 100), 0)
    n = int(round(ratio * 10000))
    ImageDraw.Draw(m).rectangle((0, 0, 99, n // 100 - 1), fill=255)
    return m


def test_cutout_ok_bounds():
    assert effects.cutout_ok(_mask_with_ratio(0.04)) is False
    assert effects.cutout_ok(_mask_with_ratio(0.05)) is True
    assert effects.cutout_ok(_mask_with_ratio(0.85)) is True
    assert effects.cutout_ok(_mask_with_ratio(0.9)) is False


def test_silhouette_paints_mask_dark():
    pic = Image.new("RGB", (200, 300), (30, 160, 90))
    mask = Image.new("L", (200, 300), 0)
    ImageDraw.Draw(mask).rectangle((60, 120, 140, 260), fill=255)
    out = effects.silhouette(pic, mask, DISPLAY)
    assert out.size == pic.size
    assert out.getpixel((100, 200)) == (12, 10, 20)
    assert out.getpixel((5, 290)) != (12, 10, 20)


def test_neon_is_mostly_dark_with_bright_edges():
    pic = Image.new("RGB", (200, 200))
    d = ImageDraw.Draw(pic)
    for y in range(0, 200, 50):
        for x in range(0, 200, 50):
            if (x // 50 + y // 50) % 2:
                d.rectangle((x, y, x + 49, y + 49), fill=(240, 240, 240))
    out = effects.neon(pic, (255, 60, 200))
    px = np.asarray(out.convert("L"))
    assert (px < 60).mean() > 0.5
    assert px.max() > 150


def test_load_cutter_none_without_rembg(monkeypatch):
    monkeypatch.setitem(sys.modules, "rembg", None)
    assert effects.load_cutter() is None


def test_silhouette_draws_large_question_mark_with_empty_mask():
    pic = Image.new("RGB", (400, 600), (30, 160, 90))
    out = effects.silhouette(pic, Image.new("L", (400, 600), 0), DISPLAY)
    top = np.asarray(out.crop((0, 0, 400, 180)).convert("L"))
    assert (top < 60).sum() > 800  # 큰 ? 가 위쪽에 그려져야 한다


def test_load_cutter_pins_small_model(monkeypatch):
    import types

    seen = []
    fake = types.SimpleNamespace(new_session=lambda *a, **k: seen.append((a, k)) or object(), remove=None)
    monkeypatch.setitem(sys.modules, "rembg", fake)
    assert effects.load_cutter() is not None
    assert seen == [((effects.CUTTER_MODEL,), {})]
    assert effects.CUTTER_MODEL == "isnet-general-use"  # 약 170MB, 기본값(bria 1GB) 대신


def test_silhouette_hard_edges_hide_inner_detail():
    """반투명 마스크 값이 그대로 섞이면 얼굴 윤곽이 비쳐 보인다. 실루엣은 단색이어야 한다."""
    pic = Image.new("RGB", (200, 200), (0, 0, 0))
    mask = Image.new("L", (200, 200), 0)
    ImageDraw.Draw(mask).rectangle((0, 100, 199, 199), fill=90)   # 흐릿한 부분 → 바탕
    ImageDraw.Draw(mask).rectangle((0, 150, 199, 199), fill=200)  # 진한 부분 → 실루엣
    out = np.asarray(effects.silhouette(pic, mask, DISPLAY).convert("L")).astype(int)
    bg = out[120, 100]
    ink = out[180, 100]
    assert bg > 150 and ink < 60
