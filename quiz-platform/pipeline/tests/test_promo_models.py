"""누끼·깊이 모델 고르기: 문제 종류 → 후보 모델, 마스크 점수, 지연 로딩(가짜 모델로만 시험한다)."""
import sys
import types

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from alias_pipeline.promo import models
from alias_pipeline.promo.models import CANDIDATES, best_mask, mask_score, quiz_type

S = (200, 240)  # 마스크 크기(w, h)


@pytest.mark.parametrize("title,kind", [
    ("애니 캐릭터 실루엣 퀴즈", "anime"), ("인기 애니 명장면", "anime"),
    ("4세대 아이돌 얼굴 퀴즈", "people"), ("K-POP 아이돌 사진", "people"), ("축구 스타 맞히기", "people"),
    ("연예인 얼굴 퀴즈", "people"), ("한국 음식 사진 퀴즈", "general"), ("세계 랜드마크", "general"),
    ("", "general"), (None, "general"),
])
def test_quiz_type_from_title(title, kind):
    assert quiz_type(title) == kind


def test_candidates_table_and_forbidden_models():
    assert CANDIDATES == {"anime": ("isnet-general-use", "isnet-anime"),
                          "people": ("birefnet-lite", "u2net_human_seg", "isnet-general-use"),
                          "general": ("birefnet-lite", "isnet-general-use")}
    used = {m for c in CANDIDATES.values() for m in c}
    assert not used & {"bria-rmbg", "u2net"}


# --- 가짜 마스크: 측정한 실제 모델의 버릇을 흉내 낸다 ---------------------------------

def blob(soft: float = 0.0, box=(50, 40, 150, 239)) -> Image.Image:
    """가운데 주인공(아래 가장자리에 닿음). soft 가 크면 가장자리가 흐릿한 중간값이 많다."""
    m = Image.new("L", S, 0)
    ImageDraw.Draw(m).ellipse(box, fill=255)
    return m.filter(ImageFilter.GaussianBlur(soft)) if soft else m


def centered(soft: float = 0.0) -> Image.Image:
    return blob(soft, (50, 40, 150, 200))  # 가장자리에 닿지 않는 캐릭터


def full_frame() -> Image.Image:
    """isnet-anime 가 애니 그림에서 보인 버릇: 화면 거의 전체를 주인공으로 본다."""
    m = Image.new("L", S, 255)
    ImageDraw.Draw(m).rectangle((0, 0, 199, 10), fill=0)
    return m


def white_bg_as_subject() -> Image.Image:
    """birefnet-lite 가 애니 그림에서 보인 버릇: 흰 바탕까지 주인공으로 보고 가장자리에 닿는다."""
    m = Image.new("L", S, 255)
    ImageDraw.Draw(m).rectangle((0, 120, 199, 239), fill=0)
    ImageDraw.Draw(m).ellipse((50, 40, 150, 200), fill=255)
    return m


def cut_from(table: dict):
    calls = []

    def cut(name, pic):
        calls.append(name)
        v = table[name]
        if isinstance(v, Exception):
            raise v
        return v
    cut.calls = calls
    return cut


PIC = Image.new("RGB", S, (90, 120, 160))


def test_score_rejects_bad_ratio_and_penalizes_border():
    assert mask_score(Image.new("L", S, 0)) is None
    assert mask_score(full_frame()) is None
    clean = mask_score(centered())
    assert clean is not None and clean > 0.95
    assert mask_score(white_bg_as_subject()) < clean - 0.3
    assert mask_score(blob(soft=6)) < mask_score(blob())


def test_anime_like_picks_isnet_general():
    cut = cut_from({"isnet-general-use": centered(soft=1), "isnet-anime": full_frame(),
                    "birefnet-lite": white_bg_as_subject()})
    name, m = best_mask(cut, PIC, "anime")
    assert name == "isnet-general-use" and cut.calls == ["isnet-general-use", "isnet-anime"]
    # 애니 후보에 birefnet 은 없지만, 있더라도 가장자리 벌점으로 진다
    assert mask_score(white_bg_as_subject()) < mask_score(centered(soft=1))


@pytest.mark.parametrize("kind", ["people", "general"])
def test_people_and_general_pick_birefnet(kind):
    cut = cut_from({"birefnet-lite": blob(), "u2net_human_seg": blob(soft=5), "isnet-general-use": blob(soft=3)})
    name, m = best_mask(cut, PIC, kind)
    assert name == "birefnet-lite"
    assert cut.calls == list(CANDIDATES[kind])


def test_missing_or_raising_model_is_skipped():
    cut = cut_from({"birefnet-lite": FileNotFoundError("no file"), "u2net_human_seg": RuntimeError("onnx"),
                    "isnet-general-use": blob(soft=2)})
    assert best_mask(cut, PIC, "people")[0] == "isnet-general-use"


def test_none_pass_returns_none_and_report_lists_every_candidate():
    cut = cut_from({"birefnet-lite": RuntimeError("x"), "isnet-general-use": Image.new("L", S, 0)})
    report: dict = {}
    assert best_mask(cut, PIC, "general", report) is None
    assert set(report) == {"birefnet-lite", "isnet-general-use"}


def test_mask_is_resized_to_the_original_photo():
    small = centered().resize((50, 60))
    name, m = best_mask(cut_from({"isnet-general-use": small, "isnet-anime": full_frame()}), PIC, "anime")
    assert m.size == PIC.size and m.mode == "L"


# --- 지연 로딩과 "내려받지 않기" -------------------------------------------------

@pytest.fixture
def fake_rembg(monkeypatch, tmp_path):
    seen = []

    def remove(pic, session=None, only_mask=False):
        assert only_mask
        return Image.new("L", pic.size, 128)
    mod = types.SimpleNamespace(new_session=lambda name, *a, **k: seen.append(name) or object(), remove=remove)
    monkeypatch.setitem(sys.modules, "rembg", mod)
    have = {"isnet-general-use", "isnet-anime"}
    monkeypatch.setattr(models, "_rembg_file", lambda name: tmp_path / f"{name}.onnx" if name in have else None)
    return seen


def test_rembg_sessions_load_lazily_once(fake_rembg, tmp_path):
    cut = models.ModelCutter(tmp_path)
    assert fake_rembg == []
    for _ in range(3):
        assert cut("isnet-anime", PIC).size == PIC.size
    assert fake_rembg == ["isnet-anime"]


def test_missing_rembg_file_never_calls_new_session(fake_rembg, tmp_path):
    cut = models.ModelCutter(tmp_path)
    with pytest.raises(FileNotFoundError):
        cut("u2net_human_seg", PIC)
    with pytest.raises(FileNotFoundError):
        cut("u2net_human_seg", PIC)
    assert fake_rembg == []


@pytest.mark.parametrize("name", ["u2net", "bria-rmbg", "whatever"])
def test_forbidden_models_refused(fake_rembg, tmp_path, name):
    with pytest.raises(ValueError):
        models.ModelCutter(tmp_path)(name, PIC)
    assert fake_rembg == []


class FakeOrt:
    def __init__(self, out):
        self.out, self.feeds, self.wanted = out, [], []

    def run(self, names, feeds):
        self.wanted.append(names)
        self.feeds.append(feeds)
        return [self.out]


def test_birefnet_uses_float32_1024_and_sigmoid(monkeypatch, tmp_path):
    f = tmp_path / "birefnet-lite" / "model_fp16.onnx"
    f.parent.mkdir()
    f.write_bytes(b"x")
    logits = np.full((1, 1, 1024, 1024), -8, np.float32)
    logits[..., 300:700, 300:700] = 8
    sess = FakeOrt(logits)
    opened = []
    monkeypatch.setattr(models, "_ort_session", lambda p: opened.append(p) or sess)
    cut = models.ModelCutter(tmp_path)
    pic = Image.new("RGB", (400, 300), (255, 0, 0))
    m = cut("birefnet-lite", pic)
    cut("birefnet-lite", pic)
    assert opened == [f]
    x = sess.feeds[0]["input_image"]
    assert x.dtype == np.float32 and x.shape == (1, 3, 1024, 1024)
    assert abs(float(x[0, 0, 0, 0]) - (1 - 0.485) / 0.229) < 1e-3   # 빨강 채널 ImageNet 정규화
    assert sess.wanted[0] == ["output_image"]
    a = np.asarray(m)
    assert m.size == (400, 300) and a[150, 200] > 250 and a[5, 5] < 5


def test_birefnet_missing_file_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "_ort_session", lambda p: pytest.fail("열면 안 됨"))
    with pytest.raises(FileNotFoundError):
        models.ModelCutter(tmp_path)("birefnet-lite", PIC)


def test_depth_normalizes_and_resizes(monkeypatch, tmp_path):
    f = tmp_path / "depth-anything-v2-small" / "model_fp16.onnx"
    f.parent.mkdir()
    f.write_bytes(b"x")
    out = np.tile(np.linspace(3, 9, 518, dtype=np.float32), (1, 518, 1))   # 오른쪽이 가깝다
    sess = FakeOrt(out)
    monkeypatch.setattr(models, "_ort_session", lambda p: sess)
    depth = models.load_depth(tmp_path)
    d = depth(Image.new("RGB", (300, 200)))
    x = sess.feeds[0]["pixel_values"]
    assert x.dtype == np.float32 and x.shape == (1, 3, 518, 518)
    assert sess.wanted[0] == ["predicted_depth"]
    a = np.asarray(d)
    assert d.size == (300, 200) and d.mode == "L" and a[:, 0].max() < 5 and a[:, -1].min() > 250


def test_depth_none_when_file_missing(tmp_path):
    assert models.load_depth(tmp_path) is None


def test_load_cutter_none_without_any_runtime(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "rembg", None)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    assert models.load_cutter(tmp_path) is None
    assert models.load_depth(tmp_path) is None


def test_default_model_dir(monkeypatch):
    assert models.model_dir(None).name == ".quizrank-models"
    assert str(models.model_dir("D:/m")).replace("\\", "/") == "D:/m"
