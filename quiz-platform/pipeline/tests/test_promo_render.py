from pathlib import Path

import imageio.v2 as imageio
import numpy as np
import pytest
from PIL import Image

from alias_pipeline.promo.pick import AItem
from alias_pipeline.promo.render import (
    BG, H, W, a_answer_frame, a_question_frame, b_answer_frame, load_fonts, render_a, render_b, render_card,
)

FONTS = load_fonts({})
pytestmark = pytest.mark.skipif(not (FONTS.text.exists() and FONTS.emoji.exists()), reason="fonts missing")


def q(i, **kw):
    base = {"question_id": f"q{i}", "quiz_id": f"z{i}", "quiz_title": "t", "kind": "song",
            "answer": f"가수{i} - 곡{i}", "artist": f"가수{i}", "title": f"곡{i}", "video_id": "abcdefghijk",
            "explanation": None, "options": None}
    base.update(kw)
    return base


def item(fmt):
    prompts = {"emoji": "🎵🎶💃", "chosung": "ㅂㅊ ㅇㄷ", "year": ["2007", "2009", "2010", "2012"], "mosaic": "이 음식은?"}
    qs = []
    for i in range(3):
        extra = {"prompt": prompts[fmt]}
        if fmt == "year":
            extra.update(kind="year", answer="2009")
        if fmt == "mosaic":
            extra.update(kind="photo", answer="찜닭", video_id=f"https://x/{i}.jpg")
        qs.append(q(i, **extra))
    return AItem(format=fmt, questions=qs)


@pytest.fixture
def images(tmp_path):
    out = {}
    for i in range(3):
        p = tmp_path / f"{i}.png"
        arr = np.random.default_rng(i).integers(0, 255, (600, 800, 3), dtype=np.uint8)
        Image.fromarray(arr).save(p)
        out[f"https://x/{i}.jpg"] = p
    return out


def read(path):
    r = imageio.get_reader(str(path))
    meta = r.get_meta_data()
    frames = r.count_frames()
    return r, meta, frames


def test_render_a_makes_22_second_vertical_video(tmp_path, images):
    res = render_a(item("chosung"), tmp_path / "a.mp4", FONTS, images)
    r, meta, n = read(res.path)
    assert tuple(meta["size"]) == (1080, 1920)
    assert abs(n / meta["fps"] - 22) <= 0.1
    assert res.frames == 660
    r.close()


def test_render_b_makes_15_second_video(tmp_path):
    res = render_b(q(1, prompt=None), tmp_path / "b.mp4", FONTS)
    r, meta, n = read(res.path)
    assert tuple(meta["size"]) == (1080, 1920)
    assert abs(n / meta["fps"] - 15) <= 0.1
    r.close()


@pytest.mark.parametrize("fmt", ["emoji", "chosung", "year", "mosaic"])
def test_first_second_already_shows_the_question(tmp_path, images, fmt):
    res = render_a(item(fmt), tmp_path / f"{fmt}.mp4", FONTS, images)
    r = imageio.get_reader(str(res.path))
    frame = np.asarray(r.get_data(15))  # 0.5초
    r.close()
    bg = np.array(BG)
    differs = (np.abs(frame.astype(int) - bg).sum(axis=2) > 60).mean()
    assert differs > 0.02


def test_emoji_font_draws_color(tmp_path, images):
    res = render_a(item("emoji"), tmp_path / "e.mp4", FONTS, images)
    r = imageio.get_reader(str(res.path))
    frame = np.asarray(r.get_data(15)).astype(int)
    r.close()
    chroma = frame.max(axis=2) - frame.min(axis=2)
    # 이모지 영역(화면 가운데)에 색이 있는 픽셀(회색·흰색이 아님). 배지/남색 바탕은 제외하려고 이모지 줄만 본다
    band = chroma[800:1120]
    bg_chroma = int(max(BG) - min(BG))
    assert (band > bg_chroma + 60).sum() > 2000


def test_render_card_is_1080x1350_png(tmp_path, images):
    qs = [q(0, prompt="🎵🎶💃"), q(1, prompt="ㅂㅊ ㅇㄷ"),
          q(2, kind="photo", prompt="이 음식은?", video_id="https://x/2.jpg")]
    out = tmp_path / "c" / "community.png"
    render_card(qs, out, FONTS, images)
    with Image.open(out) as im:
        assert im.format == "PNG" and im.size == (1080, 1350)


def test_mosaic_blocks_get_finer(images):
    it = item("mosaic")
    a = np.asarray(a_question_frame("mosaic", it.questions[0], 0, 3, FONTS, images, block=64, countdown=4)).astype(int)
    b = np.asarray(a_question_frame("mosaic", it.questions[0], 0, 3, FONTS, images, block=8, countdown=1)).astype(int)
    # 블록이 작을수록 이웃 픽셀 차이가 커진다
    assert np.abs(np.diff(b[600:1400], axis=1)).mean() > np.abs(np.diff(a[600:1400], axis=1)).mean()


LONG = "아주 아주 긴 노래 제목 " * 12 + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 6


@pytest.mark.parametrize("fmt", ["chosung", "emoji", "year", "mosaic"])
def test_very_long_answer_stays_inside_frame(images, fmt):
    it = item(fmt)
    long_q = {**it.questions[0], "answer": LONG, "artist": LONG, "title": LONG}
    frames = [a_answer_frame(fmt, long_q, FONTS, images),
              a_question_frame(fmt, {**long_q, "prompt": LONG} if fmt in ("chosung", "mosaic") else long_q,
                               0, 3, FONTS, images, block=64, countdown=4)]
    if fmt == "chosung":
        frames.append(b_answer_frame(long_q, FONTS))
    for fr in frames:
        assert fr.size == (W, H)
        arr = np.asarray(fr).astype(int)
        side = np.concatenate([arr[:, :40], arr[:, W - 40:]], axis=1)
        assert (np.abs(side - np.array(BG)).sum(axis=2) == 0).all()  # 좌우 여백에 글자가 닿지 않는다
