from datetime import date
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
import pytest
from PIL import Image, ImageDraw

from alias_pipeline.promo import render
from alias_pipeline.promo.hooks import Hook, hook_for
from alias_pipeline.promo.pick import AItem
from alias_pipeline.promo.render import (
    H, W, _encode, a_answer_frame, a_question_frame, b_answer_frame, load_fonts, render_a, render_b, render_card,
    shake_offset,
)
from alias_pipeline.promo.theme import PHOTO_BOX, background

FONTS = load_fonts({})
pytestmark = pytest.mark.skipif(not (FONTS.text.exists() and FONTS.emoji.exists()), reason="fonts missing")
DAY = date(2026, 12, 17)
THEME = "blue"


def q(i, **kw):
    base = {"question_id": f"q{i}", "quiz_id": f"z{i}", "quiz_title": "t", "kind": "song",
            "answer": f"가수{i} - 곡{i}", "artist": f"가수{i}", "title": f"곡{i}", "video_id": "abcdefghijk",
            "explanation": None, "options": None}
    base.update(kw)
    return base


PHOTO_FMTS = ("mosaic", "silhouette", "neon")


def item(fmt):
    prompts = {"emoji": "🎵🎶💃", "chosung": "ㅂㅊ ㅇㄷ", "year": ["2007", "2009", "2010", "2012"],
               "mosaic": "이 음식은?", "silhouette": "이 캐릭터는?", "neon": "이 캐릭터는?"}
    qs = []
    for i in range(3):
        extra = {"prompt": prompts[fmt]}
        if fmt == "year":
            extra.update(kind="year", answer="2009")
        if fmt in PHOTO_FMTS:
            extra.update(kind="photo", answer="찜닭", video_id=f"https://x/{i}.jpg")
        qs.append(q(i, **extra))
    return AItem(format=fmt, questions=qs)


def hook(fmt="chosung"):
    return hook_for(fmt, DAY, 0, None)


def circle_mask(size=(800, 600)) -> Image.Image:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).ellipse((200, 100, 600, 560), fill=255)
    return m


MASKS = {f"https://x/{i}.jpg": circle_mask() for i in range(3)}


@pytest.fixture
def images(tmp_path):
    out = {}
    for i in range(3):
        p = tmp_path / f"{i}.png"
        arr = np.random.default_rng(i).integers(0, 255, (600, 800, 3), dtype=np.uint8)
        Image.fromarray(arr).save(p)
        out[f"https://x/{i}.jpg"] = p
    return out


@pytest.fixture
def color_images(tmp_path):
    """아주 채도가 높은 사진(빨강·초록·파랑 띠)."""
    out = {}
    arr = np.zeros((600, 800, 3), dtype=np.uint8)
    for k in range(8):
        arr[:, k * 100:(k + 1) * 100, k % 3] = 255
    for i in range(3):
        p = tmp_path / f"c{i}.png"
        Image.fromarray(arr).save(p)
        out[f"https://x/{i}.jpg"] = p
    return out


def read(path):
    r = imageio.get_reader(str(path))
    meta = r.get_meta_data()
    frames = r.count_frames()
    return r, meta, frames


def chroma(img: Image.Image, box=PHOTO_BOX) -> float:
    a = np.asarray(img.crop(box)).astype(int)
    return float((a.max(axis=2) - a.min(axis=2)).mean())


def _differs_from_bg(frame: np.ndarray) -> float:
    bg = np.asarray(background(THEME)).astype(int)
    return float((np.abs(frame.astype(int) - bg).sum(axis=2) > 60).mean())


def test_render_a_makes_22_second_vertical_video(tmp_path, images):
    res = render_a(item("mosaic"), tmp_path / "a.mp4", FONTS, images, THEME, hook("mosaic"))
    r, meta, n = read(res.path)
    assert tuple(meta["size"]) == (1080, 1920)
    assert abs(n / meta["fps"] - 22) <= 0.1
    assert res.frames == 660
    frame = np.asarray(r.get_data(15))  # 0.5초에 이미 문제가 보인다
    r.close()
    assert _differs_from_bg(frame) > 0.02


def test_render_b_makes_15_second_video(tmp_path):
    res = render_b(q(1, prompt=None), tmp_path / "b.mp4", FONTS, "pink")
    r, meta, n = read(res.path)
    assert tuple(meta["size"]) == (1080, 1920)
    assert abs(n / meta["fps"] - 15) <= 0.1
    assert res.frames == 450
    r.close()


@pytest.mark.parametrize("fmt", ["emoji", "chosung", "year", "mosaic", "neon"])
def test_first_second_already_shows_the_question(images, fmt):
    """영상 인코딩은 위 테스트 하나로 보고, 형식별로는 0.5초 프레임 함수 결과를 본다(테스트 시간 절약)."""
    fr = a_question_frame(fmt, item(fmt).questions[0], 0, 3, FONTS, images, THEME, 0.5, hook(fmt))
    assert _differs_from_bg(np.asarray(fr)) > 0.02


def test_silhouette_without_mask_is_an_error(tmp_path, images):
    with pytest.raises(ValueError):
        render_a(item("silhouette"), tmp_path / "s.mp4", FONTS, images, THEME, hook("silhouette"))


def test_emoji_font_draws_color(images):
    it = item("emoji")
    fr = np.asarray(a_question_frame("emoji", it.questions[0], 0, 3, FONTS, images, THEME, 0.5, hook("emoji")))
    fr = fr.astype(int)
    x0, y0, x1, y1 = PHOTO_BOX
    band = (fr.max(axis=2) - fr.min(axis=2))[y0 + 200:y1 - 200, x0:x1]
    # 틀 속(어두운 판) 이모지 자리에 색이 강한 픽셀이 많다
    assert (band > 120).sum() > 2000


def test_render_card_is_1080x1350_png(tmp_path, images):
    qs = [q(0, prompt="🎵🎶💃"), q(1, prompt="ㅂㅊ ㅇㄷ"),
          q(2, kind="photo", prompt="이 음식은?", video_id="https://x/2.jpg")]
    out = tmp_path / "c" / "community.png"
    render_card(qs, out, FONTS, images)
    with Image.open(out) as im:
        assert im.format == "PNG" and im.size == (1080, 1350)


def test_mosaic_blocks_get_finer(images):
    it = item("mosaic")
    a = np.asarray(a_question_frame("mosaic", it.questions[0], 0, 3, FONTS, images, THEME, 0.0, hook("mosaic")))
    b = np.asarray(a_question_frame("mosaic", it.questions[0], 0, 3, FONTS, images, THEME, 3.9, hook("mosaic")))
    x0, y0, x1, y1 = PHOTO_BOX
    a, b = a[y0 + 60:y1 - 60, x0 + 60:x1 - 60].astype(int), b[y0 + 60:y1 - 60, x0 + 60:x1 - 60].astype(int)
    # 블록이 작을수록 이웃 픽셀 차이가 커진다
    assert np.abs(np.diff(b, axis=1)).mean() > np.abs(np.diff(a, axis=1)).mean()


@pytest.mark.parametrize("fmt", ["chosung", "mosaic", "neon", "year"])
def test_frames_actually_move(images, fmt):
    qq = item(fmt).questions[0]
    a = np.asarray(a_question_frame(fmt, qq, 0, 3, FONTS, images, THEME, 0.1, hook(fmt))).astype(int)
    b = np.asarray(a_question_frame(fmt, qq, 0, 3, FONTS, images, THEME, 2.9, hook(fmt))).astype(int)
    assert (np.abs(a - b).sum(axis=2) > 30).mean() > 0.005


def test_hook_only_on_first_question(tmp_path, images, monkeypatch):
    seen: list[tuple[int, bool]] = []
    blank = Image.new("RGB", (W, H))

    def spy(fmt, qq, idx, count, fonts, imgs, theme, t, hk, mask=None, style="shake"):
        seen.append((idx, hk is not None))
        return blank  # 그리기는 다른 테스트가 본다(여기선 호출만 기록해 빠르게)

    monkeypatch.setattr(render, "a_question_frame", spy)
    monkeypatch.setattr(render, "a_answer_frame", lambda *a, **k: blank)
    render_a(item("chosung"), tmp_path / "h.mp4", FONTS, images, THEME, hook())
    assert {i for i, has in seen if has} == {0}
    assert {i for i, has in seen if not has} == {1, 2}
    assert len(seen) == 3 * 4 * 30


def test_later_questions_show_progress_pill_not_hook(images):
    it = item("chosung")
    hk = Hook(line1="가나다", line2="라마바", pill="찐팬만 아는 문제", pill_color=(235, 30, 60), bottom="x")
    first = a_question_frame("chosung", it.questions[1], 1, 3, FONTS, images, THEME, 0.5, hk)
    later = a_question_frame("chosung", it.questions[1], 1, 3, FONTS, images, THEME, 0.5, None)
    top = (slice(100, 560), slice(0, W))
    assert (np.abs(np.asarray(first)[top].astype(int) - np.asarray(later)[top].astype(int)).sum(axis=2) > 60).mean() > 0.01


def test_shake_stays_within_8px():
    offs = [shake_offset(f / 30) for f in range(4 * 30)]
    assert all(abs(o) <= 8 for o in offs)
    assert all(o == 0 for o in offs[:30])          # 첫 1초는 가만히
    assert any(o != 0 for o in offs[30:])          # 마지막 3초는 흔들림


def test_silhouette_question_is_dark_and_answer_reveals_color(color_images):
    qq = item("silhouette").questions[0]
    mask = MASKS[qq["video_id"]]
    qf = a_question_frame("silhouette", qq, 0, 3, FONTS, color_images, THEME, 0.5, hook("silhouette"), mask)
    flash = a_answer_frame("silhouette", qq, FONTS, color_images, THEME, 0.0, mask)
    af = a_answer_frame("silhouette", qq, FONTS, color_images, THEME, 1.0, mask)
    assert chroma(af) > chroma(qf) + 20
    x0, y0, x1, y1 = PHOTO_BOX
    assert np.asarray(flash.crop((x0 + 100, y0 + 100, x1 - 100, y1 - 100))).mean() > 200  # 흰 번쩍


def test_neon_answer_fades_to_original(color_images):
    qq = item("neon").questions[0]
    start = a_answer_frame("neon", qq, FONTS, color_images, "pink", 0.0)
    end = a_answer_frame("neon", qq, FONTS, color_images, "pink", 1.0)
    assert chroma(end) > chroma(start) + 20


def test_answer_text_rises(images):
    qq = item("chosung").questions[0]
    early = np.asarray(a_answer_frame("chosung", qq, FONTS, images, THEME, 0.05)).astype(int)
    late = np.asarray(a_answer_frame("chosung", qq, FONTS, images, THEME, 1.5)).astype(int)
    assert (np.abs(early[1480:1900] - late[1480:1900]).sum(axis=2) > 60).mean() > 0.01


def test_encode_streams_without_list(tmp_path):
    def gen():
        img = background("purple")
        for _ in range(12):
            yield img

    res = _encode(gen(), tmp_path / "g.mp4")
    assert res.frames == 12
    r, meta, n = read(res.path)
    assert n == 12
    r.close()


LONG = "아주 아주 긴 노래 제목 " * 12 + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 6


def _sides_untouched(fr: Image.Image, theme: str) -> bool:
    arr = np.asarray(fr).astype(int)
    bg = np.asarray(background(theme)).astype(int)
    cols = np.r_[0:40, W - 40:W]
    return bool((np.abs(arr[:, cols] - bg[:, cols]).sum(axis=2) == 0).all())


@pytest.mark.parametrize("fmt", ["chosung", "emoji", "year", "mosaic", "neon"])
def test_very_long_answer_stays_inside_frame(images, fmt):
    it = item(fmt)
    long_q = {**it.questions[0], "answer": LONG, "artist": LONG, "title": LONG}
    if fmt in ("chosung", "mosaic", "neon"):
        long_q["prompt"] = LONG
    long_hook = Hook(line1=LONG[:30], line2=LONG[:30], pill=LONG[:40], pill_color=(235, 30, 60), bottom=LONG[:40])
    frames = [a_answer_frame(fmt, long_q, FONTS, images, THEME, 1.0),
              a_question_frame(fmt, long_q, 0, 3, FONTS, images, THEME, 0.0, long_hook),
              a_question_frame(fmt, long_q, 1, 3, FONTS, images, THEME, 3.5, None)]
    if fmt == "chosung":
        frames.append(b_answer_frame(long_q, FONTS, THEME, 1.0))
    for fr in frames:
        assert fr.size == (W, H)
        assert _sides_untouched(fr, THEME)  # 좌우 여백에 글자가 닿지 않는다


def _detail(img: Image.Image) -> float:
    a = np.asarray(img.crop(PHOTO_BOX).convert("L")).astype(int)
    return float(np.abs(np.diff(a, axis=1)).mean())


def test_reveal_styles_mix_within_one_video():
    qs = item("mosaic").questions
    styles = render.reveal_styles(qs)
    assert len(styles) == 3 and set(styles) == {"shake", "fade"}
    assert render.reveal_styles(qs) == styles  # 같은 문제면 늘 같은 순서(다시 만들어도 같은 영상)


def test_fade_style_question_does_not_shake(images):
    qq = item("chosung").questions[0]
    a = a_question_frame("chosung", qq, 0, 3, FONTS, images, THEME, 3.5, None, style="fade").crop(PHOTO_BOX)
    b = a_question_frame("chosung", qq, 0, 3, FONTS, images, THEME, 3.9, None, style="fade").crop(PHOTO_BOX)
    assert np.array_equal(np.asarray(a), np.asarray(b))
    s = a_question_frame("chosung", qq, 0, 3, FONTS, images, THEME, 3.9, None, style="shake").crop(PHOTO_BOX)
    assert not np.array_equal(np.asarray(a), np.asarray(s))


def test_fade_style_mosaic_dissolves_into_photo(images):
    qq = item("mosaic").questions[0]
    d = [_detail(a_answer_frame("mosaic", qq, FONTS, images, THEME, t, style="fade")) for t in (0.0, 0.3, 1.0)]
    assert d[0] < d[1] < d[2]


def test_fade_style_silhouette_has_no_white_flash(color_images):
    qq = item("silhouette").questions[0]
    mask = MASKS[qq["video_id"]]
    f0 = a_answer_frame("silhouette", qq, FONTS, color_images, THEME, 0.0, mask, style="fade")
    x0, y0, x1, y1 = PHOTO_BOX
    assert np.asarray(f0.crop((x0 + 100, y0 + 100, x1 - 100, y1 - 100))).mean() < 200


def test_fade_style_mosaic_stays_blurry_until_the_answer(images):
    """fade 는 모자이크를 끝까지 굵게 남겨 두었다가 정답에서 한 번에 풀어야 풀리는 맛이 있다."""
    qq = item("mosaic").questions[0]

    def detail(style):
        c = render._question_content("mosaic", qq, FONTS, images, THEME, 3.9, None, style)
        a = np.asarray(c.convert("L")).astype(int)
        return float(np.abs(np.diff(a, axis=1)).mean())

    assert detail("fade") < detail("shake") * 0.6


# --- 3D 줌(깊이 시차) 공개 ----------------------------------------------------------

def depth_map(size=(800, 600)) -> Image.Image:
    """가운데 원이 가깝다(255), 바깥이 멀다."""
    d = Image.new("L", size, 40)
    ImageDraw.Draw(d).ellipse((250, 150, 550, 450), fill=255)
    return d


DEPTHS = {f"https://x/{i}.jpg": depth_map() for i in range(3)}


def test_reveal_styles_without_depth_are_unchanged():
    qs = item("mosaic").questions
    assert render.reveal_styles(qs, [False] * 3) == render.reveal_styles(qs)
    assert "zoom3d" not in render.reveal_styles(qs, [False] * 3)


def test_reveal_styles_mix_all_three_with_depth():
    qs = item("mosaic").questions
    styles = render.reveal_styles(qs, [True] * 3)
    assert sorted(styles) == ["fade", "shake", "zoom3d"]
    assert render.reveal_styles(qs, [True] * 3) == styles


@pytest.mark.parametrize("has", [[True, False, False], [False, True, False], [False, False, True],
                                 [True, True, False]])
def test_zoom3d_only_where_depth_exists_and_styles_still_mix(has):
    for n in range(12):   # 여러 첫 문제 id(시작 방식이 달라짐)
        qs = [q(i, question_id=f"x{n}-{i}") for i in range(3)]
        styles = render.reveal_styles(qs, has)
        assert {"shake", "fade"} <= set(styles), styles
        for st, h in zip(styles, has):
            assert st != "zoom3d" or h
        assert "zoom3d" in styles   # 깊이가 하나라도 있으면 3D 줌이 한 번은 나온다


def test_zoom3d_question_does_not_shake(images):
    qq = item("silhouette").questions[0]
    m = MASKS[qq["video_id"]]
    a = a_question_frame("silhouette", qq, 0, 3, FONTS, images, THEME, 3.5, None, m, style="zoom3d")
    b = a_question_frame("silhouette", qq, 0, 3, FONTS, images, THEME, 3.9, None, m, style="zoom3d")
    assert np.array_equal(np.asarray(a.crop(PHOTO_BOX)), np.asarray(b.crop(PHOTO_BOX)))


def test_zoom3d_mosaic_keeps_coarse_floor(images):
    qq = item("mosaic").questions[0]
    a = render._question_content("mosaic", qq, FONTS, images, THEME, 3.9, None, "zoom3d")
    b = render._question_content("mosaic", qq, FONTS, images, THEME, 3.9, None, "fade")
    assert np.array_equal(np.asarray(a), np.asarray(b))


def test_zoom3d_answer_dissolves_then_moves(images):
    qq = item("mosaic").questions[0]
    dep = DEPTHS[qq["video_id"]]

    def box(t):
        f = a_answer_frame("mosaic", qq, FONTS, images, THEME, t, style="zoom3d", depth=dep)
        return np.asarray(f.crop(PHOTO_BOX)).astype(int)
    d = [float(np.abs(np.diff(box(t).mean(axis=2), axis=1)).mean()) for t in (0.0, 0.15, 0.4)]
    assert d[0] < d[1] and d[0] * 2 < d[2]   # 0.3초 안에 모자이크가 사진으로 풀린다
    f04, f10, f19 = box(0.4), box(1.0), box(1.9)
    assert np.abs(f04 - f10).mean() > 1 and np.abs(f10 - f19).mean() > 1   # 계속 움직인다
    # 끝 무렵 사진은 확대되어 있다: 원본 사진의 같은 자리와 다르다
    photo = np.asarray(render._photo(images, qq)).astype(int)
    inner = (slice(60, -60), slice(60, -60))
    assert np.abs(f19[inner] - photo[inner]).mean() > 10


def test_zoom3d_without_depth_falls_back_to_fade(images):
    qq = item("mosaic").questions[0]
    a = a_answer_frame("mosaic", qq, FONTS, images, THEME, 1.2, style="zoom3d", depth=None)
    b = a_answer_frame("mosaic", qq, FONTS, images, THEME, 1.2, style="fade")
    assert np.array_equal(np.asarray(a), np.asarray(b))


def _short_render(monkeypatch):
    """프레임 함수 호출만 보면 되므로 짧게 만들고 인코딩은 건너뛴다(테스트 시간 절약)."""
    monkeypatch.setattr(render, "A_QUESTION_SHOW", 1)
    monkeypatch.setattr(render, "A_ANSWER_SEC", 1)
    monkeypatch.setattr(render, "END_SEC", 0)
    monkeypatch.setattr(render, "_encode", lambda frames, out: [None for _ in frames])


def test_render_a_passes_depths_to_answer_frames(tmp_path, images, monkeypatch):
    seen = []
    real = render.a_answer_frame

    def spy(fmt, qq, fonts, imgs, theme, t, mask=None, style="shake", depth=None):
        seen.append((qq["video_id"], style, depth is not None))
        return real(fmt, qq, fonts, imgs, theme, t, mask, style, depth)
    monkeypatch.setattr(render, "a_answer_frame", spy)
    _short_render(monkeypatch)
    it = item("mosaic")
    only = {it.questions[1]["video_id"]: DEPTHS[it.questions[1]["video_id"]]}
    render_a(it, tmp_path / "z.mp4", FONTS, images, THEME, hook("mosaic"), None, only)
    styles = {vid: st for vid, st, _ in seen}
    assert styles[it.questions[1]["video_id"]] == "zoom3d"
    assert all(has for vid, st, has in seen if st == "zoom3d")
    assert {st for _, st, _ in seen} == {"shake", "fade", "zoom3d"}


def test_text_formats_never_zoom(tmp_path, images, monkeypatch):
    seen = []
    real = render.a_answer_frame

    def spy(fmt, qq, fonts, imgs, theme, t, mask=None, style="shake", depth=None):
        seen.append(style)
        return real(fmt, qq, fonts, imgs, theme, t, mask, style, depth)
    monkeypatch.setattr(render, "a_answer_frame", spy)
    _short_render(monkeypatch)
    it = item("chosung")
    render_a(it, tmp_path / "c.mp4", FONTS, images, THEME, hook(), None,
             {qq["video_id"]: depth_map() for qq in it.questions})
    assert "zoom3d" not in seen
