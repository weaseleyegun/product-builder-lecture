"""홍보 쇼츠 사진 효과 테스트."""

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


def test_silhouette_draws_large_question_mark_with_empty_mask():
    pic = Image.new("RGB", (400, 600), (30, 160, 90))
    out = effects.silhouette(pic, Image.new("L", (400, 600), 0), DISPLAY)
    top = np.asarray(out.crop((0, 0, 400, 180)).convert("L"))
    assert (top < 60).sum() > 800  # 큰 ? 가 위쪽에 그려져야 한다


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


# --- 3D 줌(깊이 시차) -------------------------------------------------------------

def _xgrad(w=300, h=200) -> Image.Image:
    """빨강 채널 = 가로 위치(0~255). 표본을 어디서 가져왔는지 읽을 수 있다."""
    a = np.zeros((h, w, 3), np.float32)
    a[..., 0] = np.linspace(0, 255, w, dtype=np.float32)
    a[..., 1] = 128
    return Image.fromarray(a.round().astype("uint8"))


def test_dolly_starts_at_the_photo():
    pic = _xgrad()
    d = effects.Dolly(pic, Image.new("L", pic.size, 200))
    a = np.asarray(d.frame(0.0)).astype(int)
    assert np.abs(a - np.asarray(pic).astype(int)).max() <= 1


def test_dolly_zooms_in_and_near_pixels_move_more():
    w, h = 300, 200
    pic = _xgrad(w, h)
    depth = Image.new("L", (w, h), 0)
    ImageDraw.Draw(depth).rectangle((0, 0, w - 1, h // 2 - 1), fill=255)   # 위 절반 = 가깝다
    d = effects.Dolly(pic, depth)
    src_x = np.asarray(d.frame(1.0))[..., 0].astype(float) * (w - 1) / 255   # 표본을 가져온 x 위치
    far_row, near_row = src_x[int(h * 0.85)], src_x[int(h * 0.15)]
    # 줌: 표본 폭이 1/1.12 로 좁아진다(1.12배 확대)
    span = far_row[w - 20] - far_row[20]
    assert abs(span / (w - 40) - 1 / 1.12) < 0.03
    # 가까운 곳은 먼 곳보다 약 4% 폭만큼 더 움직인다
    mid = slice(w // 3, 2 * w // 3)
    shift = float((near_row[mid] - far_row[mid]).mean())
    assert 0.03 * w < shift < 0.05 * w


def test_dolly_has_no_holes_at_edges():
    pic = Image.new("RGB", (240, 320), (200, 180, 160))
    depth = Image.fromarray(np.random.default_rng(0).integers(0, 255, (320, 240), dtype=np.uint8))
    d = effects.Dolly(pic, depth)
    for p in (0.0, 0.3, 0.7, 1.0):
        a = np.asarray(d.frame(p)).astype(int)
        assert a.shape == (320, 240, 3) and np.abs(a - [200, 180, 160]).max() <= 1


def test_dolly_frames_change_over_time():
    pic = Image.fromarray(np.random.default_rng(1).integers(0, 255, (200, 300, 3), dtype=np.uint8))
    d = effects.Dolly(pic, Image.new("L", (300, 200), 128))
    assert not np.array_equal(np.asarray(d.frame(0.4)), np.asarray(d.frame(0.8)))
