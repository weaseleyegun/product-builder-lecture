"""홍보 쇼츠용 사진 효과: 채우기 자르기, 부드러운 모자이크, 네온, 실루엣, 3D 줌(깊이 시차)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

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


class Dolly:
    """깊이 지도로 카메라가 다가가며 옆으로 살짝 움직이는 듯한 장면(3D 줌)을 만든다.

    p=0 은 사진 그대로, p=1 은 zoom 배 확대 + 가까운 곳(깊이 255)이 사진 폭의 shift 만큼 더 옆으로 밀린 모습.
    좌표 격자·깊이는 처음에 한 번만 만들고, 프레임마다 쌍선형 보간으로 다시 표본을 뽑는다(가장자리는 끝 값).
    확대가 옆 이동보다 커서 가장자리에 빈 곳이 생기지 않는다.
    """

    def __init__(self, pic: Image.Image, depth: Image.Image, zoom: float = 1.12, shift: float = 0.04):
        self.src = np.asarray(pic.convert("RGB"), dtype=np.float32)
        h, w = self.src.shape[:2]
        # 깊이 경계가 날카로우면 그림이 찢어져 보여서 살짝 흐리게 쓴다
        d = depth.convert("L").resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(max(1, w // 100)))
        self.depth = np.asarray(d, dtype=np.float32) / 255
        self.cx, self.cy = (w - 1) / 2, (h - 1) / 2
        self.dx = np.arange(w, dtype=np.float32) - self.cx   # 가로 격자(모든 줄 같음)
        self.dy = np.arange(h, dtype=np.float32) - self.cy   # 세로 격자(줄마다 하나)
        self.push = shift * w * self.depth                    # p=1 일 때 픽셀마다 옆 이동(가까울수록 큼)
        self.w, self.h, self.zoom = w, h, zoom

    def frame(self, p: float) -> Image.Image:
        p = min(1.0, max(0.0, float(p)))
        z = 1 + (self.zoom - 1) * p
        # 세로는 줄마다 같은 위치에서 가져오므로 줄 단위로 먼저 보간한다
        sy = np.clip(self.cy + self.dy / z, 0, self.h - 1)
        y0 = np.floor(sy).astype(np.int32)
        y1 = np.minimum(y0 + 1, self.h - 1)
        fy = (sy - y0)[:, None, None]
        rows = self.src[y0] * (1 - fy) + self.src[y1] * fy
        # 표본을 오른쪽에서 가져오면 그림은 왼쪽으로 움직인다(카메라가 오른쪽으로): 가까울수록 더 많이
        sx = np.clip(self.cx + self.dx / z + p * self.push, 0, self.w - 1)
        x0 = np.floor(sx).astype(np.int32)
        x1 = np.minimum(x0 + 1, self.w - 1)
        fx = (sx - x0)[..., None]
        left = np.take_along_axis(rows, x0[..., None], axis=1)
        right = np.take_along_axis(rows, x1[..., None], axis=1)
        out = left * (1 - fx) + right * fx
        return Image.fromarray(np.clip(out + 0.5, 0, 255).astype("uint8"))
