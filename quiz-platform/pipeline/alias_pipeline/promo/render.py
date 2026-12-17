"""홍보용 세로 영상(소리 없음)과 커뮤니티 카드 그림 만들기.

영상은 30fps 로 프레임마다 장면을 시각 t 에 맞춰 그린다(theme 키트 + effects 사진 효과).
움직이지 않는 층(테마 배경+제목, 틀 속 사진)은 한 번만 만들어 두고 프레임마다 복사한 뒤 움직이는 부분만 얹는다.
프레임은 제너레이터로 한 장씩 imageio-ffmpeg(libx264)에 흘려 보낸다(660장을 한꺼번에 들고 있지 않음).
커뮤니티 카드는 예전 모습(남색 바탕 + 노란 강조) 그대로다.
"""
import hashlib
import math
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable, Mapping

import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

from .effects import Dolly, cover, mosaic_block, neon, pixelate, silhouette
from .hooks import BOTTOMS, Hook
from .pick import PHOTO_FORMATS

W, H = 1080, 1920
CARD_W, CARD_H = 1080, 1350
FPS = 30
MARGIN = 70  # 글이 들어가는 좌우 여백

A_Q_SEC, A_ANSWER_SEC, END_SEC = 6, 2, 2
B_COUNT_SEC, B_ANSWER_SEC = 10, 3
A_QUESTION_SHOW = A_Q_SEC - A_ANSWER_SEC  # 문제 4초(남은 초 4→1), 정답 2초

# 커뮤니티 카드 색(카드 모습은 바꾸지 않는다)
BG = (15, 16, 32)
PANEL = (30, 32, 62)
ACCENT = (255, 210, 63)
VIOLET = (124, 92, 255)
WHITE = (255, 255, 255)
SOFT = (190, 194, 225)

SITE_TEXT = "quiz-rank.com"
OUTRO_TEXT = "전체 퀴즈는 quiz-rank.com"
END_QUESTION_TEXT = "몇 개 맞혔어요? 댓글로"
B_QUESTION_TEXT = "이 노래 제목은?"

DEFAULT_FONT = "C:/Windows/Fonts/malgunbd.ttf"
DEFAULT_EMOJI_FONT = "C:/Windows/Fonts/seguiemj.ttf"
DEFAULT_DISPLAY_FONT = "C:/Users/main/AppData/Local/Microsoft/Windows/Fonts/Pretendard-Black.otf"


@dataclass(frozen=True)
class Fonts:
    text: Path
    emoji: Path
    display: Path  # 제목용 굵은 글꼴


class RenderResult(BaseModel):
    path: Path
    seconds: float
    frames: int


def load_fonts(env: Mapping[str, str]) -> Fonts:
    text = Path(env.get("PROMO_FONT") or DEFAULT_FONT)
    display = Path(env.get("PROMO_DISPLAY_FONT") or DEFAULT_DISPLAY_FONT)
    if not display.exists():
        display = text  # 제목 글꼴이 없으면 본문 글꼴로 대신한다
    return Fonts(text=text, emoji=Path(env.get("PROMO_EMOJI_FONT") or DEFAULT_EMOJI_FONT),
                 display=display)


# --- 글자 그리기 ---------------------------------------------------------------

@lru_cache(maxsize=256)
def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    """단어 단위로 줄을 나누고, 한 단어가 너무 길면 글자 단위로 자른다."""
    lines: list[str] = []
    cur = ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if font.getlength(trial) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
            cur = ""
        for ch in word:
            if font.getlength(cur + ch) <= max_w:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines or [""]


def fit_lines(text: str, font_path: Path, max_w: int, max_h: int, size: int, min_size: int = 34):
    """max_w x max_h 안에 들어가는 가장 큰 글자 크기로 줄바꿈. 끝까지 안 들어가면 말줄임."""
    text = " ".join(str(text).split())
    while True:
        font = _font(font_path, size)
        lines = _wrap(text, font, max_w)
        line_h = int(size * 1.3)
        if len(lines) * line_h <= max_h or size <= min_size:
            break
        size -= 4
    max_lines = max(1, max_h // line_h)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and font.getlength(last + "…") > max_w:
            last = last[:-1]
        lines[-1] = last + "…"
    return font, lines, line_h


def draw_block(img: Image.Image, text: str, fonts: Fonts, cy: int, max_h: int, size: int,
               fill=WHITE, max_w: int | None = None, min_size: int = 34) -> None:
    """글을 가로 가운데, 세로로 cy 가 가운데가 되게 그린다."""
    d = ImageDraw.Draw(img)
    max_w = max_w or (img.width - 2 * MARGIN)
    font, lines, line_h = fit_lines(text, fonts.text, max_w, max_h, size, min_size)
    y = cy - len(lines) * line_h // 2
    for ln in lines:
        d.text((img.width // 2, y + line_h // 2), ln, font=font, fill=fill, anchor="mm")
        y += line_h


def stroked_block(img: Image.Image, text: str, font_path: Path, cy: int, max_h: int, size: int, fill,
                  max_w: int | None = None, stroke: int = 10, min_size: int = 34, shadow: bool = True) -> None:
    """굵은 테두리 글자를 여러 줄로. 테두리 두께까지 max_w 안에 들어가게 줄바꿈·축소한다."""
    from .theme import stroked_text

    max_w = max_w or (img.width - 2 * MARGIN)
    font, lines, line_h = fit_lines(text, font_path, max_w - 2 * stroke - 8, max_h, size, min_size)
    y = cy - len(lines) * line_h // 2
    for ln in lines:
        stroked_text(img, (img.width // 2, y + line_h // 2), ln, font, fill, stroke=stroke, shadow=shadow)
        y += line_h


def draw_emoji(img: Image.Image, text: str, fonts: Fonts, cy: int, size: int, max_w: int | None = None) -> None:
    """컬러 이모지(COLR 글꼴)를 RGBA 층에 그려 붙인다."""
    max_w = max_w or (img.width - 2 * MARGIN)
    while size > 40 and _font(fonts.emoji, size).getlength(text) > max_w:
        size -= 6
    font = _font(fonts.emoji, size)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((img.width // 2, cy), text, font=font, anchor="mm", embedded_color=True)
    img.paste(layer, (0, 0), layer)


def _is_emoji(s: str) -> bool:
    return any(ord(c) >= 0x1F000 or 0x2600 <= ord(c) < 0x2C00 for c in s)


def _load_photo(path: Path, box: int) -> Image.Image:
    im = Image.open(path).convert("RGB")
    im.thumbnail((box, box), Image.LANCZOS)
    return im


# --- 움직임 곡선 ------------------------------------------------------------------

def _ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def _ease_back(x: float) -> float:
    """0→1 로 가며 살짝 넘쳤다가 돌아온다(도장 튀어나오기)."""
    x = min(1.0, max(0.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def shake_offset(t: float, dur: float = A_QUESTION_SHOW) -> int:
    """마지막 3초 동안 사진 틀의 가로 흔들림(px). 끝으로 갈수록 조금 세지고 |값| ≤ 8."""
    if t < dur - 3:
        return 0
    amp = 3 + 5 * min(1.0, (t - (dur - 3)) / 3)
    return int(round(max(-8.0, min(8.0, amp * math.sin(2 * math.pi * 4 * t)))))


REVEALS = ("shake", "fade", "zoom3d")
FADE_SEC = 0.8  # fade: 문제 그림이 정답 사진으로 서서히 바뀌는 시간
FADE_MOSAIC_END = 22  # fade·zoom3d 의 모자이크는 끝까지 굵게 남겨 두었다가 정답에서 풀린다
ZOOM_DISSOLVE_SEC = 0.3  # zoom3d: 문제 그림이 사진으로 빠르게 바뀌는 시간(그 뒤로 카메라가 움직임)
ZOOM_SCALE, ZOOM_SHIFT = 1.12, 0.04  # zoom3d 끝 배율, 가장 가까운 곳의 옆 이동(사진 폭 비율)
CALM = ("fade", "zoom3d")  # 문제 화면에서 흔들지 않는 방식


def reveal_styles(questions: list[dict], has_depth: list[bool] | None = None) -> list[str]:
    """문제마다 정답 공개 방식을 정한다: shake(마지막 3초 흔들림+번쩍) / fade(흔들림 없이 서서히 풀림)
    / zoom3d(깊이 지도로 카메라가 다가가는 3D 줌, 깊이 지도가 있는 문제만).

    한 영상 안에서는 번갈아 나와 반드시 섞이고, 시작 방식은 첫 문제 id 로 정해져 다시 만들어도 같다.
    깊이 지도가 하나도 없으면 예전과 똑같이 shake/fade 만 번갈아 쓴다.
    """
    has = list(has_depth or [False] * len(questions))
    cycle = REVEALS if any(has) else REVEALS[:2]
    seed = str(questions[0].get("question_id") if questions else "")
    start = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16) % len(cycle)
    styles = [cycle[(start + i) % len(cycle)] for i in range(len(questions))]
    for i, st in enumerate(styles):
        if st != "zoom3d" or has[i]:
            continue
        # 깊이 지도가 없는 칸: 깊이 있는 다른 칸과 바꾸고, 그럴 칸이 없으면 덜 쓰인 shake/fade 로
        j = next((j for j, h in enumerate(has) if h and styles[j] != "zoom3d"), None)
        if j is not None:
            styles[i], styles[j] = styles[j], "zoom3d"
        else:
            styles[i] = min(("shake", "fade"), key=styles.count)
    return styles


def _pop(t: float) -> float:
    """초가 바뀐 직후 약 6프레임 동안 1→0(숫자가 커졌다 돌아옴)."""
    n = (t - math.floor(t + 1e-9)) * FPS
    return max(0.0, 1 - n / 6)


def _seconds_left(total: float, t: float) -> int:
    return max(1, math.ceil(round(total - t, 6)))


# --- 층 캐시 -------------------------------------------------------------------
# 같은 문제의 정적 층은 프레임마다 다시 만들지 않는다. 한 편 렌더 시작 때 비워 메모리를 묶어 둔다.

_cache: dict = {}
_CACHE_MAX = 48


def _cached(key, make: Callable):
    if key not in _cache:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[key] = make()
    return _cache[key]


def _theme():
    from . import theme  # theme 이 render 를 import 하므로 여기서 늦게 가져온다

    return theme


BAR_COLORS = {"blue": (60, 230, 90), "purple": (255, 226, 40), "pink": (0, 230, 180)}
NEON_COLORS = {"blue": (255, 230, 60), "purple": (0, 255, 180), "pink": (0, 255, 180)}
INK_PANEL = (16, 16, 30)
LIGHT_PANEL = (248, 246, 255)
GREEN = (40, 200, 90)
RED = (235, 30, 60)
DARK_PILL = (20, 20, 30)
PHOTO_RADIUS = 52  # theme.photo_frame 의 사진 모서리 둥글기와 같다

QUESTION_TEXT = {"emoji": "이 이모지가 뜻하는 노래는?", "chosung": "초성으로 노래 제목 맞히기",
                 "year": "이 곡이 발매된 해는?"}


def _box() -> tuple[int, int, int, int]:
    return _theme().PHOTO_BOX


def _box_size() -> tuple[int, int]:
    x0, y0, x1, y1 = _box()
    return x1 - x0, y1 - y0


def _bg(theme: str) -> Image.Image:
    return _cached(("bg", theme), lambda: _theme().background(theme))


def _chrome() -> tuple[Image.Image, tuple[int, int], Image.Image]:
    """틀(그림자+흰 테두리) RGBA 조각, 그 위치, 사진 자리 둥근 마스크."""
    def make():
        bw, bh = _box_size()
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        _theme().photo_frame(layer, Image.new("RGB", (bw, bh), INK_PANEL))
        bbox = layer.getbbox()
        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw, bh), PHOTO_RADIUS, fill=255)
        return layer.crop(bbox), (bbox[0], bbox[1]), mask
    return _cached(("chrome",), make)


def _paste_framed(img: Image.Image, content: Image.Image, off: int = 0) -> None:
    chrome, (cx, cy), mask = _chrome()
    img.paste(chrome, (cx + off, cy), chrome)
    x0, y0, _, _ = _box()
    img.paste(content, (x0 + off, y0), mask)


def _photo(images: dict[str, Path], q: dict) -> Image.Image:
    path = images[q["video_id"]]

    def make():
        bw, bh = _box_size()
        with Image.open(path) as im:
            return cover(im.convert("RGB"), bw, bh)
    return _cached(("photo", str(path)), make)


def _silhouette(images, q, mask: Image.Image, fonts: Fonts) -> Image.Image:
    path = images[q["video_id"]]

    def make():
        bw, bh = _box_size()
        with Image.open(path) as im:
            pic = im.convert("RGB")
        m = mask.convert("L").resize(pic.size)
        # 원본에서 오린 마스크를 사진과 같은 방식으로 잘라 틀에 맞춘다
        return silhouette(cover(pic, bw, bh), cover(m, bw, bh), fonts.display)
    return _cached(("sil", str(path), id(mask), str(fonts.display)), make)


def _neon(images, q, theme: str, phase_k: int) -> Image.Image:
    color = NEON_COLORS.get(theme, (0, 255, 180))
    return _cached(("neon", str(images[q["video_id"]]), theme, phase_k),
                   lambda: neon(_photo(images, q), color, phase_k / 10))


def _panel() -> Image.Image:
    return Image.new("RGB", _box_size(), INK_PANEL)


def _year_panel(q: dict, fonts: Fonts, reveal: bool) -> Image.Image:
    img = _panel()
    bw, _ = _box_size()
    stroked_block(img, f"{q.get('artist', '')} - {q.get('title', '')}", fonts.display, 150, 220, 68, WHITE,
                  max_w=bw - 60, stroke=6, min_size=30, shadow=False)
    d = ImageDraw.Draw(img)
    answer = str(q.get("answer") or "")
    tw, th, gap = 360, 230, 40
    left = (bw - 2 * tw - gap) // 2
    for i, opt in enumerate(q.get("prompt") or []):
        col, row = i % 2, i // 2
        x0, y0 = left + col * (tw + gap), 330 + row * (th + gap)
        fill, outline = (40, 42, 80), WHITE
        if reveal:
            fill, outline = ((GREEN, WHITE) if str(opt) == answer else ((30, 30, 44), (90, 90, 110)))
        d.rounded_rectangle((x0, y0, x0 + tw, y0 + th), radius=36, fill=fill, outline=outline, width=6)
        f = _theme().fit_font(fonts.display, str(opt), 96, tw - 40)
        d.text((x0 + tw // 2, y0 + th // 2), str(opt), font=f, fill=WHITE, anchor="mm")
    return img


def _text_content(fmt: str, q: dict, fonts: Fonts, reveal: bool) -> Image.Image:
    """사진 없는 형식의 틀 속 그림(이모지·초성·보기 4개)."""
    def make():
        bw, bh = _box_size()
        if fmt == "year":
            return _year_panel(q, fonts, reveal)
        if fmt == "emoji":  # 검은 음표 이모지도 보이도록 밝은 판
            img = Image.new("RGB", (bw, bh), LIGHT_PANEL)
            draw_emoji(img, str(q.get("prompt") or ""), fonts, bh // 2, 260, max_w=bw - 80)
        else:  # chosung
            img = _panel()
            stroked_block(img, str(q.get("prompt") or ""), fonts.display, bh // 2, bh - 120, 190,
                          _theme().YELLOW, max_w=bw - 60, stroke=8, min_size=40, shadow=False)
        return img
    return _cached(("text", fmt, q.get("question_id"), str(q.get("prompt")), str(q.get("answer")), reveal,
                    str(fonts.display)), make)


def _question_text(fmt: str, q: dict) -> str:
    return QUESTION_TEXT.get(fmt) or str(q.get("prompt") or q.get("question_text") or "이 사진은?")


def _q_base(fmt: str, q: dict, idx: int, count: int, fonts: Fonts, theme: str, hook: Hook | None) -> Image.Image:
    """배경 + 제목(첫 문제는 자극 문구, 나머지는 문제 문구) + 알약 + 아래 안내 줄."""
    def make():
        th = _theme()
        img = _bg(theme).copy()
        if hook is not None:
            th.hook_title(img, fonts, hook.line1, hook.line2, hook.pill, hook.pill_color)
            bottom = hook.bottom
        else:
            stroked_block(img, _question_text(fmt, q), fonts.display, 270, 300, 100, WHITE, min_size=40)
            th.pill(img, fonts, f"{idx + 1}/{count}", DARK_PILL)
            bottom = BOTTOMS.get(fmt, "")
        if bottom:
            th.bottom_line(img, fonts, bottom)
        return img
    key = ("qbase", fmt, q.get("question_id"), str(q.get("prompt")), idx, count, theme,
           hook.model_dump_json() if hook else None, str(fonts.display))
    return _cached(key, make)


def _a_base(theme: str) -> Image.Image:
    return _bg(theme)


def _stamp(fonts: Fonts) -> Image.Image:
    """"정답!" 도장(RGBA, 살짝 기울임)."""
    def make():
        f = _font(fonts.display, 130)
        text = "정답!"
        tw = int(f.getlength(text))
        w, h = tw + 120, 210
        img = Image.new("RGBA", (w + 30, h + 30), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((12, 16, w + 12, h + 16), 40, fill=(0, 0, 0, 255))
        d.rounded_rectangle((0, 0, w, h), 40, fill=RED + (255,), outline=WHITE + (255,), width=10)
        d.text((w // 2, h // 2), text, font=f, fill=WHITE + (255,), anchor="mm",
               stroke_width=4, stroke_fill=(120, 0, 20, 255))
        return img.rotate(6, expand=True, resample=Image.BICUBIC)
    return _cached(("stamp", str(fonts.display)), make)


def _paste_stamp(img: Image.Image, fonts: Fonts, t: float, cy: int = 300) -> None:
    s = _ease_back(t / 0.3)
    if s < 0.05:
        return
    st = _stamp(fonts)
    if abs(s - 1) > 0.01:
        st = st.resize((max(1, int(st.width * s)), max(1, int(st.height * s))), Image.BILINEAR)
    img.paste(st, (W // 2 - st.width // 2, cy - st.height // 2), st)


BAND_CY, BAND_H = 1645, 300


def _band(text: str, fonts: Fonts) -> Image.Image:
    """정답 글자 줄(RGBA, 가로 전체). 아래에서 올라오도록 위치만 바꿔 붙인다."""
    def make():
        layer = Image.new("RGBA", (W, BAND_H + 60), (0, 0, 0, 0))
        stroked_block(layer, text, fonts.display, (BAND_H + 60) // 2, BAND_H, 120, _theme().YELLOW, min_size=36)
        return layer
    return _cached(("band", text, str(fonts.display)), make)


def _paste_band(img: Image.Image, text: str, fonts: Fonts, t: float) -> None:
    rise = int(round(240 * (1 - _ease_out(t / 0.35))))
    layer = _band(text, fonts)
    img.paste(layer, (0, BAND_CY - layer.height // 2 + rise), layer)


# --- 장면 ----------------------------------------------------------------------

def _answer_text(q: dict) -> str:
    return str(q.get("answer") or "")


def _need_mask(fmt: str, mask: Image.Image | None) -> None:
    if fmt == "silhouette" and mask is None:
        raise ValueError("silhouette 문제에 오려 낸 마스크가 없음")


def _question_content(fmt: str, q: dict, fonts: Fonts, images: dict[str, Path], theme: str, t: float,
                      mask: Image.Image | None, style: str = "shake") -> Image.Image:
    if fmt == "mosaic":
        end = FADE_MOSAIC_END if style in CALM else 6
        return pixelate(_photo(images, q), mosaic_block(t, A_QUESTION_SHOW, end))
    if fmt == "silhouette":
        return _silhouette(images, q, mask, fonts)
    if fmt == "neon":
        return _neon(images, q, theme, int(t * 10) % 10)
    return _text_content(fmt, q, fonts, reveal=False)


def a_question_frame(fmt: str, q: dict, idx: int, count: int, fonts: Fonts, images: dict[str, Path],
                     theme: str, t: float, hook: Hook | None, mask: Image.Image | None = None,
                     style: str = "shake") -> Image.Image:
    """문제 화면 한 장. t 는 문제 안 경과 초(0~4). hook 은 첫 문제에만 넘긴다."""
    _need_mask(fmt, mask)
    img = _q_base(fmt, q, idx, count, fonts, theme, hook).copy()
    content = _question_content(fmt, q, fonts, images, theme, t, mask, style)
    _paste_framed(img, content, shake_offset(t) if style == "shake" else 0)
    th = _theme()
    th.number_badge(img, fonts, idx + 1)
    th.progress_bar(img, fonts, 1 - t / A_QUESTION_SHOW, _seconds_left(A_QUESTION_SHOW, t),
                    BAR_COLORS.get(theme, th.YELLOW), _pop(t))
    return img


def _dolly(images, q, depth: Image.Image) -> Dolly:
    path = images[q["video_id"]]

    def make():
        bw, bh = _box_size()
        with Image.open(path) as im:
            size = im.size
        # 원본에서 만든 깊이 지도를 사진과 같은 방식으로 잘라 틀에 맞춘다
        d = cover(depth.convert("L").resize(size, Image.BILINEAR), bw, bh)
        return Dolly(_photo(images, q), d, ZOOM_SCALE, ZOOM_SHIFT)
    return _cached(("dolly", str(path), id(depth)), make)


def _zoom3d_content(fmt, q, fonts, images, theme, t, mask, depth) -> Image.Image:
    """zoom3d 정답 그림: 0.3초 동안 마지막 문제 그림이 사진으로 빠르게 바뀌고, 2초 내내 카메라가 다가간다."""
    p = 0.5 - 0.5 * math.cos(math.pi * min(1.0, t / A_ANSWER_SEC))   # 천천히 시작해 천천히 멈춤
    moving = _dolly(images, q, depth).frame(p)
    if t >= ZOOM_DISSOLVE_SEC:
        return moving
    last = _question_content(fmt, q, fonts, images, theme, A_QUESTION_SHOW - 1 / FPS, mask, "zoom3d")
    return Image.blend(last.convert("RGB"), moving, _ease_out(t / ZOOM_DISSOLVE_SEC))


def a_answer_frame(fmt: str, q: dict, fonts: Fonts, images: dict[str, Path], theme: str, t: float,
                   mask: Image.Image | None = None, style: str = "shake",
                   depth: Image.Image | None = None) -> Image.Image:
    """정답 화면 한 장. t 는 0~2. "정답!" 도장이 튀어나오고 정답 글자가 아래에서 올라온다.

    style="fade" 면 번쩍 대신 마지막 문제 그림(모자이크·실루엣·네온·힌트)이 정답으로 서서히 풀린다.
    style="zoom3d" 면 문제 그림이 빠르게 사진으로 바뀐 뒤 깊이 지도(depth)로 3D 줌을 한다(사진 형식만).
    깊이 지도가 없거나 글자 형식이면 fade 로 그린다.
    """
    img = _a_base(theme).copy()
    if style == "zoom3d" and (depth is None or fmt not in PHOTO_FORMATS):
        style = "fade"
    if style == "zoom3d":
        content = _zoom3d_content(fmt, q, fonts, images, theme, t, mask, depth)
    elif style == "fade":
        final = _photo(images, q) if fmt in PHOTO_FORMATS else _text_content(fmt, q, fonts, reveal=True)
        if t < FADE_SEC:
            last = _question_content(fmt, q, fonts, images, theme, A_QUESTION_SHOW - 1 / FPS, mask, style)
            k = _ease_out(t / FADE_SEC)
            content = Image.blend(last.convert("RGB"), final.convert("RGB").resize(last.size), k)
        else:
            content = final
    elif fmt in PHOTO_FORMATS:
        photo = _photo(images, q)
        if fmt == "silhouette":
            f = int(round(t * FPS))
            content = Image.blend(Image.new("RGB", photo.size, WHITE), photo, f / 4) if f < 4 else photo
        elif fmt == "neon":
            a = t / 0.5
            content = Image.blend(_neon(images, q, theme, 0), photo, a) if a < 1 else photo
        else:
            content = photo
    else:
        content = _text_content(fmt, q, fonts, reveal=True)
    _paste_framed(img, content)
    _paste_stamp(img, fonts, t)
    _paste_band(img, f"{_answer_text(q)}년" if fmt == "year" else _answer_text(q), fonts, t)
    return img


def end_question_frame(fonts: Fonts, theme: str = "blue") -> Image.Image:
    img = _bg(theme).copy()
    stroked_block(img, END_QUESTION_TEXT, fonts.display, H // 2, 600, 130, _theme().YELLOW, stroke=12)
    return img


def outro_frame(fonts: Fonts, theme: str = "blue") -> Image.Image:
    img = _bg(theme).copy()
    stroked_block(img, OUTRO_TEXT, fonts.display, H // 2 - 40, 500, 110, WHITE, stroke=12)
    ImageDraw.Draw(img).rounded_rectangle((MARGIN + 200, H // 2 + 200, W - MARGIN - 200, H // 2 + 222), 11,
                                          fill=_theme().YELLOW)
    return img


B_TITLE = ("노래 듣고", B_QUESTION_TEXT)
B_PILL = "찐팬만 아는 문제"
B_BOTTOM = "몇 초 만에 맞혔어요?"
EQ_BARS = 11


def _b_base(fonts: Fonts, theme: str) -> Image.Image:
    def make():
        th = _theme()
        img = _bg(theme).copy()
        th.hook_title(img, fonts, B_TITLE[0], B_TITLE[1], B_PILL, RED)
        th.bottom_line(img, fonts, B_BOTTOM)
        return img
    return _cached(("bbase", theme, str(fonts.display)), make)


def _eq_panel(fonts: Fonts) -> Image.Image:
    def make():
        img = _panel()
        draw_emoji(img, "🎧", fonts, 130, 130)
        return img
    return _cached(("eqpanel", str(fonts.emoji)), make)


def _equalizer(fonts: Fonts, theme: str, t: float) -> Image.Image:
    """소리 분석 없이 시간에 따라 움직이는 가짜 소리 막대."""
    img = _eq_panel(fonts).copy()
    d = ImageDraw.Draw(img)
    bw, bh = _box_size()
    bar_w, gap = 50, 22
    left = (bw - EQ_BARS * bar_w - (EQ_BARS - 1) * gap) // 2
    cy = bh // 2 + 70
    glow = _theme().THEMES[theme].glow
    for i in range(EQ_BARS):
        a = 0.5 + 0.5 * math.sin(2 * math.pi * (1.3 + 0.17 * i) * t + i * 1.7)
        b = 0.6 + 0.4 * math.sin(2 * math.pi * 0.45 * t + i * 0.9)
        half = int(30 + 260 * a * b)
        x0 = left + i * (bar_w + gap)
        d.rounded_rectangle((x0, cy - half, x0 + bar_w, cy + half), 25,
                            fill=_theme().YELLOW if i % 2 == 0 else glow)
    return img


def b_question_frame(fonts: Fonts, theme: str, t: float) -> Image.Image:
    """B 문제 화면 한 장. t 는 0~10."""
    img = _b_base(fonts, theme).copy()
    _paste_framed(img, _equalizer(fonts, theme, t), shake_offset(t, B_COUNT_SEC))
    th = _theme()
    th.progress_bar(img, fonts, 1 - t / B_COUNT_SEC, _seconds_left(B_COUNT_SEC, t),
                    BAR_COLORS.get(theme, th.YELLOW), _pop(t))
    return img


def _b_answer_panel(song: dict, fonts: Fonts) -> Image.Image:
    def make():
        img = _eq_panel(fonts).copy()
        bw, bh = _box_size()
        stroked_block(img, str(song.get("artist") or ""), fonts.display, bh // 2 + 40, bh - 300, 110, WHITE,
                      max_w=bw - 60, stroke=8, min_size=34, shadow=False)
        return img
    return _cached(("banswer", str(song.get("artist")), str(fonts.display), str(fonts.emoji)), make)


def b_answer_frame(song: dict, fonts: Fonts, theme: str = "pink", t: float = 1.0) -> Image.Image:
    """B 정답 화면 한 장. 틀 속에 가수, 아래에서 곡 제목이 올라온다."""
    img = _bg(theme).copy()
    _paste_framed(img, _b_answer_panel(song, fonts))
    _paste_stamp(img, fonts, t)
    _paste_band(img, str(song.get("title") or song.get("answer") or ""), fonts, t)
    return img


# --- 인코딩 --------------------------------------------------------------------

def _encode(frames: Iterable[Image.Image], out: Path) -> RenderResult:
    """프레임을 한 장씩 받아 mp4 로 쓴다(스트리밍). 바로 앞과 같은 그림 객체면 배열을 다시 만들지 않는다."""
    t0 = time.perf_counter()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    writer = imageio.get_writer(str(out), fps=FPS, codec="libx264", pixelformat="yuv420p", macro_block_size=8,
                                output_params=["-preset", "veryfast", "-movflags", "+faststart"])
    last, arr = None, None
    try:
        for im in frames:
            if im is not last:
                arr = np.asarray(im if im.mode == "RGB" else im.convert("RGB"))
                last = im
            writer.append_data(arr)
            total += 1
    finally:
        writer.close()
    return RenderResult(path=out, seconds=round(time.perf_counter() - t0, 2), frames=total)


def _hold(img: Image.Image, seconds: int):
    for _ in range(seconds * FPS):
        yield img


def render_a(item, out: Path, fonts: Fonts, images: dict[str, Path], theme: str, hook: Hook,
             masks: dict[str, Image.Image] | None = None,
             depths: dict[str, Image.Image] | None = None) -> RenderResult:
    """A 영상 22초: 문제(4초)+정답(2초) x3 → 끝 질문 2초 → 아웃트로 2초. masks·depths 키는 video_id.

    depths(사진 형식만)에 깊이 지도가 있는 문제는 정답 공개에 3D 줌(zoom3d)이 섞일 수 있다.
    """
    fmt, qs = item.format, item.questions
    masks = masks or {}
    qmasks = [masks.get(q.get("video_id")) for q in qs]
    for m in qmasks:  # 인코딩을 시작하기 전에 확인해 반쯤 쓴 파일을 만들지 않는다
        _need_mask(fmt, m)
    depths = depths or {}
    qdepths = [depths.get(q.get("video_id")) if fmt in PHOTO_FORMATS else None for q in qs]
    _cache.clear()
    styles = reveal_styles(qs, [d is not None for d in qdepths])

    def frames():
        for i, (q, m, st, dp) in enumerate(zip(qs, qmasks, styles, qdepths)):
            for f in range(A_QUESTION_SHOW * FPS):
                yield a_question_frame(fmt, q, i, len(qs), fonts, images, theme, f / FPS,
                                       hook if i == 0 else None, m, st)
            for f in range(A_ANSWER_SEC * FPS):
                yield a_answer_frame(fmt, q, fonts, images, theme, f / FPS, m, st, dp)
        yield from _hold(end_question_frame(fonts, theme), END_SEC)
        yield from _hold(outro_frame(fonts, theme), END_SEC)  # 첫 화면과 같은 테마 → 반복 재생이 이어짐

    try:
        return _encode(frames(), out)
    finally:
        _cache.clear()


def render_b(song: dict, out: Path, fonts: Fonts, theme: str) -> RenderResult:
    """B 영상 15초: 소리 막대 10초 → 정답 3초 → 아웃트로 2초."""
    _cache.clear()

    def frames():
        for f in range(B_COUNT_SEC * FPS):
            yield b_question_frame(fonts, theme, f / FPS)
        for f in range(B_ANSWER_SEC * FPS):
            yield b_answer_frame(song, fonts, theme, f / FPS)
        yield from _hold(outro_frame(fonts, theme), END_SEC)

    try:
        return _encode(frames(), out)
    finally:
        _cache.clear()


# --- 커뮤니티 카드 -----------------------------------------------------------------

def render_card(questions: list[dict], out_png: Path, fonts: Fonts, images: dict[str, Path]) -> None:
    """1080x1350, 문제 3개(정답 없음)."""
    img = Image.new("RGB", (CARD_W, CARD_H), BG)
    d = ImageDraw.Draw(img)
    d.text((CARD_W // 2, 100), "퀴즈 3문제, 몇 개 맞혀요?", font=_font(fonts.text, 64), fill=ACCENT, anchor="mm")
    row_h, top = 340, 190
    for i, q in enumerate(questions[:3]):
        y0 = top + i * (row_h + 15)
        d.rounded_rectangle((MARGIN // 2, y0, CARD_W - MARGIN // 2, y0 + row_h), radius=36, fill=PANEL)
        d.ellipse((MARGIN, y0 + 25, MARGIN + 80, y0 + 105), fill=VIOLET)
        d.text((MARGIN + 40, y0 + 65), str(i + 1), font=_font(fonts.text, 54), fill=WHITE, anchor="mm")
        prompt = str(q.get("prompt") or "")
        photo_path = images.get(q.get("video_id") or "")
        if photo_path and q.get("kind") == "photo":
            ph = pixelate(_load_photo(photo_path, 300), 12)
            img.paste(ph, (MARGIN + 110, y0 + (row_h - ph.height) // 2 + 20))
            area = Image.new("RGB", (CARD_W - 2 * MARGIN - 110 - 330, row_h), PANEL)
            draw_block(area, prompt or "이 사진은?", fonts, row_h // 2, row_h - 40, 60, WHITE, max_w=area.width - 20)
            img.paste(area, (MARGIN + 110 + 330, y0))
        elif _is_emoji(prompt):
            draw_block(img, "이 이모지가 뜻하는 노래는?", fonts, y0 + 105, 90, 46, SOFT)
            draw_emoji(img, prompt, fonts, y0 + 235, 140)
        elif q.get("kind") == "song":
            draw_block(img, "초성으로 노래 제목 맞히기", fonts, y0 + 105, 90, 46, SOFT)
            draw_block(img, prompt, fonts, y0 + 245, 190, 100, ACCENT, min_size=44)
        else:
            draw_block(img, prompt, fonts, y0 + row_h // 2 + 30, row_h - 140, 64, WHITE, min_size=40)
    d.text((CARD_W // 2, CARD_H - 50), "정답은 quiz-rank.com", font=_font(fonts.text, 42), fill=SOFT, anchor="mm")
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, "PNG")
