"""쇼츠 시각 개편용 그리기 키트: 날짜별 색 테마, 배경, 제목·배지·사진틀·진행 막대.

모든 그리기 함수는 받은 img 를 제자리에서 고친다. 좌표는 1080x1920 세로 화면 기준.
"""
from dataclasses import dataclass
from datetime import date

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .render import Fonts, _font

W, H = 1080, 1920
WHITE = (255, 255, 255)
YELLOW = (255, 226, 40)
INK = (15, 15, 22)
OUTLINE = (10, 10, 20)

PHOTO_BOX = (110, 590, 970, 1450)
FRAME_BORDER = 22


@dataclass(frozen=True)
class Theme:
    top: tuple
    bottom: tuple
    glow: tuple


THEMES: dict[str, Theme] = {
    "blue": Theme((24, 64, 255), (12, 20, 120), (90, 160, 255)),
    "purple": Theme((168, 85, 247), (88, 28, 135), (236, 170, 255)),
    "pink": Theme((255, 64, 160), (120, 16, 90), (255, 170, 220)),
}
_ORDER = ("blue", "purple", "pink")


def theme_for(today: date, slot: int) -> str:
    """slot 0=A1, 1=A2, 2=B. 날마다 한 칸씩 돌고 같은 날 슬롯끼리는 서로 다르다."""
    return _ORDER[(today.toordinal() + slot) % 3]


_bg_cache: dict[str, Image.Image] = {}


def _side_text(img: Image.Image, fonts: Fonts) -> None:
    f = _font(fonts.display, 40)
    for x, rot in ((40, 90), (W - 40, 270)):
        t = Image.new("RGBA", (700, 70), (0, 0, 0, 0))
        ImageDraw.Draw(t).text((350, 35), "QUIZ-RANK.COM", font=f, fill=(255, 255, 255, 200), anchor="mm")
        t = t.rotate(rot, expand=True)
        img.paste(t, (x - t.width // 2, 1060 - t.height // 2), t)


def background(theme: str) -> Image.Image:
    """그라데이션 + 가운데 빛 + 사선 줄무늬 + 양옆 세로 글자. 테마별로 한 번만 만든다."""
    if theme in _bg_cache:
        return _bg_cache[theme].copy()
    th = THEMES[theme]
    y = np.linspace(0, 1, H)[:, None, None]
    arr = (np.array(th.top) * (1 - y) + np.array(th.bottom) * y) * np.ones((1, W, 1))
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.47) / H) ** 2)
    arr = arr + np.array(th.glow)[None, None, :] * np.clip(0.55 - d * 1.4, 0, 1)[..., None] * 0.6
    img = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))
    stripes = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(stripes)
    for x in range(-H, W, 90):
        sd.line([(x, H), (x + H, 0)], fill=22, width=30)
    img = Image.composite(Image.new("RGB", (W, H), WHITE), img, stripes)
    # 세로 글자는 표시 글꼴이 필요하므로 기본 글꼴 경로로 그린다
    from .render import load_fonts
    _side_text(img, load_fonts({}))
    _bg_cache[theme] = img
    return img.copy()


def stroked_text(img: Image.Image, xy, text: str, font: ImageFont.FreeTypeFont, fill,
                 stroke: int = 12, shadow: bool = True, anchor: str = "mm") -> None:
    """굵은 테두리(+그림자) 글자."""
    d = ImageDraw.Draw(img)
    if shadow:
        d.text((xy[0] + 8, xy[1] + 10), text, font=font, fill=(0, 0, 0), anchor=anchor,
               stroke_width=stroke, stroke_fill=(0, 0, 0))
    d.text(xy, text, font=font, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=OUTLINE)


TEXT_MAX_W = W - 2 * 80  # 큰 글자 한 줄의 최대 너비(테두리·그림자는 이 밖으로 조금 더 나간다)


def fit_font(path, text: str, size: int, max_w: int = TEXT_MAX_W, min_size: int = 30) -> ImageFont.FreeTypeFont:
    """한 줄이 max_w 안에 들어가도록 글자 크기를 줄인다(min_size 아래로는 줄이지 않음)."""
    font = _font(path, size)
    while size > min_size and font.getlength(text) > max_w:
        size -= 4
        font = _font(path, size)
    return font


def pill(img: Image.Image, fonts: Fonts, text: str, color, cy: int = 480) -> None:
    """그림자 있는 알약 모양 문구(흰 테두리)."""
    d = ImageDraw.Draw(img)
    f = fit_font(fonts.display, text, 62, TEXT_MAX_W - 90)
    w = int(f.getlength(text)) + 90
    d.rounded_rectangle((W // 2 - w // 2 + 6, cy - 50 + 8, W // 2 + w // 2 + 6, cy + 50 + 8), 30, fill=(0, 0, 0))
    d.rounded_rectangle((W // 2 - w // 2, cy - 50, W // 2 + w // 2, cy + 50), 30,
                        fill=color, outline=WHITE, width=6)
    d.text((W // 2, cy), text, font=f, fill=WHITE, anchor="mm")


def hook_title(img: Image.Image, fonts: Fonts, line1: str, line2: str, pill_text: str, pill_color) -> None:
    """흰 윗줄 + 노란 아랫줄 + 알약 모양 문구. 긴 줄은 화면 너비에 맞게 글자를 줄인다."""
    stroked_text(img, (W // 2, 190), line1, fit_font(fonts.display, line1, 118), WHITE)
    stroked_text(img, (W // 2, 330), line2, fit_font(fonts.display, line2, 140), YELLOW)
    pill(img, fonts, pill_text, pill_color)


def number_badge(img: Image.Image, fonts: Fonts, n: int) -> None:
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((58, 528 + 8, 198, 668 + 8), 28, fill=(0, 0, 0))
    d.rounded_rectangle((50, 528, 190, 668), 28, fill=INK, outline=WHITE, width=5)
    d.text((120, 596), f"{n:02d}", font=_font(fonts.display, 84), fill=WHITE, anchor="mm")


def _cover(pic: Image.Image, w: int, h: int) -> Image.Image:
    r = max(w / pic.width, h / pic.height)
    pic = pic.resize((int(pic.width * r) + 1, int(pic.height * r) + 1), Image.LANCZOS)
    left, top = (pic.width - w) // 2, (pic.height - h) // 2
    return pic.crop((left, top, left + w, top + h))


def photo_frame(img: Image.Image, pic: Image.Image, offset_x: int = 0) -> None:
    """흰 테두리 둥근 사진틀. offset_x 로 가로로 밀어 등장·퇴장 움직임에 쓴다."""
    x0, y0, x1, y1 = PHOTO_BOX
    x0 += offset_x
    x1 += offset_x
    w, h = x1 - x0, y1 - y0
    pic = _cover(pic.convert("RGB"), w, h)
    b = FRAME_BORDER
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0 - b + 10, y0 - b + 14, x1 + b + 10, y1 + b + 14), 70, fill=(0, 0, 0))
    d.rounded_rectangle((x0 - b, y0 - b, x1 + b, y1 + b), 70, fill=WHITE)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w, h), 52, fill=255)
    img.paste(pic, (x0, y0), mask)


def progress_bar(img: Image.Image, fonts: Fonts, frac: float, seconds_left: int, color,
                 pop: float = 0.0) -> None:
    """남은 시간 막대. frac 은 남은 비율(0~1), pop(0~1)은 숫자 동그라미가 커졌다 줄어드는 정도."""
    frac = max(0.0, min(1.0, frac))
    d = ImageDraw.Draw(img)
    x0, x1, cy = 150, 930, 1580
    d.rounded_rectangle((x0, cy - 30 + 8, x1, cy + 30 + 8), 30, fill=(0, 0, 0))
    d.rounded_rectangle((x0, cy - 30, x1, cy + 30), 30, fill=WHITE)
    hx = x0 + 8 + int((x1 - x0 - 16) * frac)
    if hx > x0 + 8:
        d.rounded_rectangle((x0 + 8, cy - 22, hx, cy + 22), 22, fill=color)
    r = int(62 * (1 + 0.25 * pop))
    d.ellipse((hx - r, cy - r, hx + r, cy + r), fill=INK, outline=WHITE, width=7)
    d.text((hx, cy), str(seconds_left), font=_font(fonts.display, int(78 * (1 + 0.25 * pop))),
           fill=YELLOW, anchor="mm")


def bottom_line(img: Image.Image, fonts: Fonts, text: str) -> None:
    stroked_text(img, (W // 2, 1760), text, fit_font(fonts.display, text, 64), WHITE, stroke=9, shadow=False)
