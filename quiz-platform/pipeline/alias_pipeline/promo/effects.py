"""홍보 쇼츠용 사진 효과: 채우기 자르기, 부드러운 모자이크, 네온, 실루엣."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# RGB 사진 -> 같은 크기 L 마스크(255 = 주인공)
Cutter = Callable[[Image.Image], Image.Image]

_INK = (12, 10, 20)


def cover(pic: Image.Image, w: int, h: int) -> Image.Image:
    """비율을 유지해 확대한 뒤 가운데를 잘라 정확히 w x h 로 만든다."""
    r = max(w / pic.width, h / pic.height)
    big = pic.resize((int(pic.width * r) + 1, int(pic.height * r) + 1), Image.LANCZOS)
    left, top = (big.width - w) // 2, (big.height - h) // 2
    return big.crop((left, top, left + w, top + h))


def pixelate(im: Image.Image, block: int) -> Image.Image:
    w, h = im.size
    small = im.resize((max(1, w // block), max(1, h // block)), Image.BOX)
    return small.resize((w, h), Image.NEAREST)


def mosaic_block(t: float, dur: float, end: int = 6) -> int:
    """모자이크 블록 크기. t=0 에서 64, t=dur 에서 end(기본 6), 그 사이는 부드럽게 감소."""
    x = 0.0 if dur <= 0 else min(1.0, max(0.0, t / dur))
    eased = 1 - (1 - x) ** 2  # 처음에 빨리 풀리고 끝에 천천히
    return int(round(64 + (end - 64) * eased))


def neon(pic: Image.Image, color: tuple, phase: float = 0.0) -> Image.Image:
    """어두운 바탕 위에 윤곽선만 네온으로 빛나게 한다. phase 로 밝기가 약하게 깜빡인다."""
    g = pic.convert("L").filter(ImageFilter.GaussianBlur(1.2))
    edge = g.filter(ImageFilter.FIND_EDGES)
    edge = edge.point(lambda v: 255 if v > 22 else 0).filter(ImageFilter.MaxFilter(3))
    glow = edge.filter(ImageFilter.GaussianBlur(6))
    flicker = 0.9 + 0.1 * float(np.sin(phase * 2 * np.pi))
    base = Image.new("RGB", pic.size, (6, 6, 14))
    tint = Image.new("RGB", pic.size, tuple(int(c * flicker) for c in color))
    mask = ImageChops.lighter(glow.point(lambda v: min(255, v * 2)), edge)
    out = Image.composite(tint, base, mask)
    white = Image.new("RGB", pic.size, (255, 255, 255))
    return Image.composite(white, out, edge.point(lambda v: int(120 * flicker) if v else 0))


CUTTER_MODEL = "isnet-general-use"  # 약 170MB, 애니 그림도 잘 자름. rembg 기본값(bria-rmbg)은 1GB라 쓰지 않는다


def load_cutter() -> Cutter | None:
    """rembg 가 있으면 누끼 마스크 함수를, 없으면 None 을 돌려준다."""
    try:
        import rembg

        session = rembg.new_session(CUTTER_MODEL)
    except Exception:  # 미설치 포함 모든 import 단계 실패
        return None

    def cutter(pic: Image.Image) -> Image.Image:
        return rembg.remove(pic.convert("RGB"), session=session, only_mask=True).convert("L")

    return cutter


def cutout_ok(mask: Image.Image) -> bool:
    """마스크의 흰 픽셀 비율이 0.05 이상 0.85 이하일 때만 쓸 만한 누끼로 본다."""
    a = np.asarray(mask.convert("L"))
    ratio = float((a > 127).mean())
    return 0.05 <= ratio <= 0.85


def silhouette(pic: Image.Image, mask: Image.Image, font_path: Path) -> Image.Image:
    """주인공을 어두운 실루엣으로 칠하고 바탕은 노랑->주황 그라데이션, 위에 큰 ? 를 얹는다.

    font_path 는 호출한 쪽이 정한 제목 글꼴(fonts.display)이다.
    """
    w, h = pic.size
    y = np.linspace(0, 1, h)[:, None, None]
    grad = np.array((255, 240, 150)) * (1 - y) + np.array((255, 140, 60)) * y
    bg = Image.fromarray((grad * np.ones((1, w, 1))).astype("uint8"))
    ink = Image.new("RGB", (w, h), _INK)
    # 반투명 값을 그대로 쓰면 얼굴·옷 윤곽이 비친다: 단색으로 자르고 가장자리만 살짝 부드럽게
    m = mask.convert("L").resize((w, h)).point(lambda v: 255 if v > 127 else 0)
    m = m.filter(ImageFilter.GaussianBlur(1))
    out = Image.composite(ink, bg, m)
    font = ImageFont.truetype(str(font_path), 150)
    ImageDraw.Draw(out).text((w // 2, int(h * 0.14)), "?", font=font, fill=_INK, anchor="mm")
    return out
