"""홍보용 세로 영상(소리 없음)과 커뮤니티 카드 그림 만들기.

Pillow 로 장면을 그리고 imageio-ffmpeg(libx264)로 인코딩한다. 같은 장면은 한 번만 그려 재사용한다.
팔레트: 어두운 남색 바탕 + 노란 강조 + 보라 보조 + 흰 글씨(휴대폰에서 대비가 큼).
"""
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

W, H = 1080, 1920
CARD_W, CARD_H = 1080, 1350
FPS = 30
MARGIN = 70  # 글이 들어가는 좌우 여백

A_Q_SEC, A_ANSWER_SEC, END_SEC = 6, 2, 2
B_COUNT_SEC, B_ANSWER_SEC = 10, 3
A_QUESTION_SHOW = A_Q_SEC - A_ANSWER_SEC  # 문제 4초(카운트다운 4→1), 정답 2초
MOSAIC_BLOCKS = (64, 32, 16, 8)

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


def _base() -> Image.Image:
    return Image.new("RGB", (W, H), BG)


def _footer(img: Image.Image, fonts: Fonts) -> None:
    ImageDraw.Draw(img).text((img.width // 2, img.height - 70), SITE_TEXT, font=_font(fonts.text, 40),
                             fill=SOFT, anchor="mm")


def _badge(img: Image.Image, fonts: Fonts, text: str, cy: int = 190) -> None:
    d = ImageDraw.Draw(img)
    font = _font(fonts.text, 54)
    w = int(font.getlength(text)) + 90
    d.rounded_rectangle((img.width // 2 - w // 2, cy - 48, img.width // 2 + w // 2, cy + 48), radius=48, fill=VIOLET)
    d.text((img.width // 2, cy), text, font=font, fill=WHITE, anchor="mm")


def _countdown(img: Image.Image, fonts: Fonts, n: int, cy: int = 1620) -> None:
    d = ImageDraw.Draw(img)
    d.ellipse((img.width // 2 - 110, cy - 110, img.width // 2 + 110, cy + 110), outline=ACCENT, width=14)
    d.text((img.width // 2, cy - 6), str(n), font=_font(fonts.text, 150), fill=ACCENT, anchor="mm")


# --- 사진 --------------------------------------------------------------------

def _load_photo(path: Path, box: int) -> Image.Image:
    im = Image.open(path).convert("RGB")
    im.thumbnail((box, box), Image.LANCZOS)
    return im


def pixelate(im: Image.Image, block: int) -> Image.Image:
    w, h = im.size
    small = im.resize((max(1, w // block), max(1, h // block)), Image.BOX)
    return small.resize((w, h), Image.NEAREST)


def _paste_center(img: Image.Image, photo: Image.Image, cy: int) -> None:
    img.paste(photo, ((img.width - photo.width) // 2, cy - photo.height // 2))


# --- 장면 ----------------------------------------------------------------------

def _answer_text(q: dict) -> str:
    return str(q.get("answer") or "")


def a_question_frame(fmt: str, q: dict, idx: int, count: int, fonts: Fonts, images: dict[str, Path],
                     block: int | None = None, countdown: int | None = None) -> Image.Image:
    img = _base()
    _badge(img, fonts, f"Q{idx + 1} / {count}")
    prompt = q.get("prompt")
    if fmt == "emoji":
        draw_block(img, "이 이모지가 뜻하는 노래는?", fonts, 440, 220, 76, WHITE)
        draw_emoji(img, str(prompt), fonts, 960, 300)
    elif fmt == "chosung":
        draw_block(img, "초성으로 노래 제목 맞히기", fonts, 440, 220, 76, WHITE)
        draw_block(img, str(prompt), fonts, 960, 700, 170, ACCENT, min_size=60)
    elif fmt == "year":
        draw_block(img, "이 곡이 발매된 해는?", fonts, 380, 140, 76, WHITE)
        draw_block(img, f"{q.get('artist', '')} - {q.get('title', '')}", fonts, 560, 260, 84, ACCENT, min_size=44)
        d = ImageDraw.Draw(img)
        font = _font(fonts.text, 90)
        for i, opt in enumerate(prompt or []):
            col, row = i % 2, i // 2
            x0 = MARGIN + col * 470
            y0 = 800 + row * 280
            d.rounded_rectangle((x0, y0, x0 + 470 - 30, y0 + 230), radius=36, fill=PANEL, outline=VIOLET, width=6)
            d.text((x0 + 220, y0 + 115), str(opt), font=font, fill=WHITE, anchor="mm")
    else:  # mosaic
        draw_block(img, str(prompt or "이 사진은?"), fonts, 380, 200, 76, WHITE)
        photo = _load_photo(images[q["video_id"]], 940)
        _paste_center(img, pixelate(photo, block or MOSAIC_BLOCKS[0]), 1010)
    if countdown is not None:
        _countdown(img, fonts, countdown)
    _footer(img, fonts)
    return img


def a_answer_frame(fmt: str, q: dict, fonts: Fonts, images: dict[str, Path]) -> Image.Image:
    img = _base()
    _badge(img, fonts, "정답")
    if fmt == "mosaic":
        photo = _load_photo(images[q["video_id"]], 900)
        _paste_center(img, photo, 760)
        draw_block(img, _answer_text(q), fonts, 1500, 300, 120, ACCENT, min_size=50)
    elif fmt == "year":
        draw_block(img, f"{_answer_text(q)}년", fonts, 700, 300, 230, ACCENT)
        draw_block(img, f"{q.get('artist', '')} - {q.get('title', '')}", fonts, 1100, 360, 84, WHITE, min_size=44)
    else:
        if fmt == "emoji":
            draw_emoji(img, str(q.get("prompt")), fonts, 560, 200)
        else:
            draw_block(img, str(q.get("prompt")), fonts, 560, 260, 130, SOFT, min_size=50)
        draw_block(img, _answer_text(q), fonts, 1100, 600, 110, ACCENT, min_size=44)
    _footer(img, fonts)
    return img


def end_question_frame(fonts: Fonts) -> Image.Image:
    img = _base()
    draw_block(img, END_QUESTION_TEXT, fonts, H // 2, 600, 110, ACCENT)
    _footer(img, fonts)
    return img


def outro_frame(fonts: Fonts) -> Image.Image:
    img = _base()
    draw_block(img, OUTRO_TEXT, fonts, H // 2, 600, 100, WHITE)
    ImageDraw.Draw(img).rectangle((MARGIN + 200, H // 2 + 160, W - MARGIN - 200, H // 2 + 176), fill=ACCENT)
    return img


def b_question_frame(fonts: Fonts, countdown: int) -> Image.Image:
    img = _base()
    draw_block(img, B_QUESTION_TEXT, fonts, 620, 300, 130, WHITE)
    draw_emoji(img, "🎧", fonts, 1000, 220)
    _countdown(img, fonts, countdown, 1500)
    _footer(img, fonts)
    return img


def b_answer_frame(song: dict, fonts: Fonts) -> Image.Image:
    img = _base()
    _badge(img, fonts, "정답")
    draw_block(img, str(song.get("artist") or ""), fonts, 700, 260, 90, SOFT, min_size=44)
    draw_block(img, str(song.get("title") or song.get("answer") or ""), fonts, 1020, 560, 130, ACCENT, min_size=48)
    _footer(img, fonts)
    return img


# --- 인코딩 --------------------------------------------------------------------

def _encode(schedule: list[tuple[Image.Image, int]], out: Path) -> RenderResult:
    """(그림, 프레임 수) 목록을 mp4 로. 같은 그림은 배열을 한 번만 만든다."""
    t0 = time.perf_counter()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    writer = imageio.get_writer(str(out), fps=FPS, codec="libx264", pixelformat="yuv420p", macro_block_size=8,
                                output_params=["-preset", "veryfast", "-movflags", "+faststart"])
    try:
        for im, n in schedule:
            arr = np.asarray(im.convert("RGB"))
            for _ in range(n):
                writer.append_data(arr)
            total += n
    finally:
        writer.close()
    return RenderResult(path=out, seconds=round(time.perf_counter() - t0, 2), frames=total)


def render_a(item, out: Path, fonts: Fonts, images: dict[str, Path]) -> RenderResult:
    fmt, qs = item.format, item.questions
    sched: list[tuple[Image.Image, int]] = []
    for i, q in enumerate(qs):
        for s in range(A_QUESTION_SHOW):  # 1초마다 카운트다운(모자이크는 블록도 같이 풀림)
            block = MOSAIC_BLOCKS[min(s, len(MOSAIC_BLOCKS) - 1)] if fmt == "mosaic" else None
            sched.append((a_question_frame(fmt, q, i, len(qs), fonts, images, block, A_QUESTION_SHOW - s), FPS))
        sched.append((a_answer_frame(fmt, q, fonts, images), A_ANSWER_SEC * FPS))
    sched.append((end_question_frame(fonts), END_SEC * FPS))
    sched.append((outro_frame(fonts), END_SEC * FPS))
    return _encode(sched, out)


def render_b(song: dict, out: Path, fonts: Fonts) -> RenderResult:
    sched = [(b_question_frame(fonts, B_COUNT_SEC - s), FPS) for s in range(B_COUNT_SEC)]
    sched.append((b_answer_frame(song, fonts), B_ANSWER_SEC * FPS))
    sched.append((outro_frame(fonts), END_SEC * FPS))
    return _encode(sched, out)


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
