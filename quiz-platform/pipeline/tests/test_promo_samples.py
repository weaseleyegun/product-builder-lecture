"""샘플 렌더러(개발용 CLI): 네트워크·DB 없이 영상 7편을 만든다."""
import socket
from datetime import date
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from alias_pipeline.promo import samples
from alias_pipeline.promo.render import load_fonts

FONTS = load_fonts({})
pytestmark = pytest.mark.skipif(not (FONTS.text.exists() and FONTS.emoji.exists()), reason="fonts missing")
DAY = date(2026, 12, 17)


def make_photos(folder: Path, n: int = 3) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        im = Image.new("RGB", (640, 480), (40 + i * 60, 90, 160))
        ImageDraw.Draw(im).ellipse((160, 90, 480, 400), fill=(230, 200, 80))
        im.save(folder / f"p{i}.jpg")
    return folder


def circle_cutter(name, pic):
    m = Image.new("L", pic.size, 0)
    ImageDraw.Draw(m).ellipse((pic.width // 4, pic.height // 6, pic.width * 3 // 4, pic.height * 5 // 6), fill=255)
    return m


def test_samples_renders_all_without_network(tmp_path, monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("네트워크 연결 시도")
    monkeypatch.setattr(socket.socket, "connect", no_net)
    out = tmp_path / "out"
    res = samples.build_samples(out, make_photos(tmp_path / "ph"), today=DAY, get_cutter=lambda: None,
                                get_depth=lambda: None, progress=lambda s: None)
    names = sorted(p.name for p in out.glob("*.mp4"))
    assert names == sorted(["A_silhouette-as-mosaic.mp4", "A_neon.mp4", "A_mosaic.mp4", "A_emoji.mp4",
                            "A_chosung.mp4", "A_year.mp4", "B.mp4"])
    assert len(res) == 7 and all(s >= 0 for _, s in res)
    assert all((out / n).stat().st_size > 1000 for n in names)


def test_silhouette_uses_cutter_and_falls_back_on_bad_mask(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(samples, "render_a", lambda item, out, fonts, images, theme, hook, masks=None, depths=None:
                        calls.append((item.format, out.name, masks)) or samples.RenderResult(path=out, seconds=0.1, frames=1))
    monkeypatch.setattr(samples, "render_b", lambda song, out, fonts, theme:
                        samples.RenderResult(path=out, seconds=0.1, frames=1))
    ph = make_photos(tmp_path / "ph")
    samples.build_samples(tmp_path / "ok", ph, today=DAY, get_cutter=lambda: circle_cutter, get_depth=lambda: None,
                          progress=lambda s: None)
    fmt, name, masks = next(c for c in calls if c[0] == "silhouette")
    assert name == "A_silhouette.mp4" and masks and len(masks) == 3

    calls.clear()
    blank = lambda name, pic: Image.new("L", pic.size, 0)  # 쓸 수 없는 누끼
    samples.build_samples(tmp_path / "bad", ph, today=DAY, get_cutter=lambda: blank, get_depth=lambda: None,
                          progress=lambda s: None)
    assert ("mosaic", "A_silhouette-as-mosaic.mp4", None) in calls
    assert not any(c[0] == "silhouette" for c in calls)


def test_needs_photos(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit):
        samples.build_samples(tmp_path / "o", tmp_path / "empty", today=DAY, get_cutter=lambda: None)


def test_sample_types_by_file_name():
    assert samples.photo_kind(Path("kurumi.jpg")) == "anime"
    assert samples.photo_kind(Path("svt.png")) == "people"
    assert samples.photo_kind(Path("stone.jpg")) == "general"
    assert samples.photo_kind(Path("x.jpg"), {"x": "people"}) == "people"
    assert samples.parse_types("a=anime, b=people") == {"a": "anime", "b": "people"}
    with pytest.raises(SystemExit):
        samples.parse_types("a=robot")


def test_samples_use_type_picker_depth_and_print_winner(tmp_path, monkeypatch):
    calls, lines = [], []
    monkeypatch.setattr(samples, "render_a", lambda item, out, fonts, images, theme, hook, masks=None, depths=None:
                        calls.append((item.format, masks, depths)) or samples.RenderResult(path=out, seconds=0.1, frames=1))
    monkeypatch.setattr(samples, "render_b", lambda song, out, fonts, theme:
                        samples.RenderResult(path=out, seconds=0.1, frames=1))
    ph = tmp_path / "ph"
    ph.mkdir()
    for n in ("kurumi.jpg", "stone.jpg", "svt.png"):
        Image.new("RGB", (120, 90), (10, 120, 200)).save(ph / n)
    tried = []

    def cut(name, pic):
        tried.append(name)
        return circle_cutter(name, pic)
    dep = lambda pic: Image.new("L", pic.size, 100)
    samples.build_samples(tmp_path / "o", ph, today=DAY, get_cutter=lambda: cut, get_depth=lambda: dep,
                          progress=lines.append)
    assert tried.count("isnet-anime") == 1 and tried.count("u2net_human_seg") == 1
    sil = next(c for c in calls if c[0] == "silhouette")
    assert len(sil[1]) == 3 and len(sil[2]) == 3
    assert all(c[2] is None for c in calls if c[0] not in ("silhouette", "neon", "mosaic"))
    text = "\n".join(lines)
    assert "kurumi.jpg" in text and "isnet-general-use" in text and "birefnet-lite" in text
