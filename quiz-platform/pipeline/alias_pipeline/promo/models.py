"""누끼·깊이 모델: 퀴즈 종류별 후보 모델로 마스크를 만들어 점수로 고르고, 사진 깊이 지도를 만든다.

이 PC 에 이미 받아 둔 모델 파일만 쓴다. 파일이 없으면 그 모델은 건너뛰고 절대 내려받지 않는다.
- rembg 세션(~/.rembg/models): isnet-general-use, isnet-anime, u2net_human_seg
- ONNX 파일(PROMO_MODEL_DIR, 기본 ~/.quizrank-models): birefnet-lite, depth-anything-v2-small
bria-rmbg(1GB)와 u2net 은 쓰지 않는다.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

from .effects import cutout_ok

# (모델 이름, RGB 사진) -> 같은 크기 L 마스크. 모델이 없거나 실패하면 예외
ModelCut = Callable[[str, Image.Image], Image.Image]
# RGB 사진 -> 같은 크기 L 깊이 지도(밝을수록 가깝다)
DepthFn = Callable[[Image.Image], Image.Image]

BIREFNET = "birefnet-lite"
REMBG_MODELS = ("isnet-general-use", "isnet-anime", "u2net_human_seg")
CANDIDATES: dict[str, tuple[str, ...]] = {
    "anime": ("isnet-general-use", "isnet-anime"),
    "people": (BIREFNET, "u2net_human_seg", "isnet-general-use"),
    "general": (BIREFNET, "isnet-general-use"),
}
PEOPLE_WORDS = ("아이돌", "K-POP", "축구 스타", "얼굴")
BIREFNET_FILE = Path("birefnet-lite") / "model_fp16.onnx"
DEPTH_FILE = Path("depth-anything-v2-small") / "model_fp16.onnx"
BIREFNET_SIZE, DEPTH_SIZE = 1024, 518
_MEAN = np.array((0.485, 0.456, 0.406), np.float32)
_STD = np.array((0.229, 0.224, 0.225), np.float32)


def model_dir(value: str | Path | None) -> Path:
    """PROMO_MODEL_DIR 값(없으면 ~/.quizrank-models)."""
    return Path(value) if value else Path.home() / ".quizrank-models"


def quiz_type(title: str | None) -> str:
    """퀴즈 제목으로 사진 종류를 정한다: anime / people / general(동물·음식·명소·그림)."""
    t = str(title or "")
    if "애니" in t:
        return "anime"
    if any(w in t for w in PEOPLE_WORDS):
        return "people"
    return "general"


def mask_score(mask: Image.Image) -> float | None:
    """마스크 점수 = 또렷함 - 가장자리 닿음. 흰 비율이 0.05~0.85 밖이면 None(쓸 수 없음).

    또렷함: 30 미만 또는 225 초과인 픽셀 비율. 가장자리 닿음: 바깥 1px 테두리 중 127 초과 비율.
    """
    if not cutout_ok(mask):
        return None
    a = np.asarray(mask.convert("L"))
    crisp = float(((a < 30) | (a > 225)).mean())
    edge = np.concatenate([a[0], a[-1], a[1:-1, 0], a[1:-1, -1]])
    border = float((edge > 127).mean())
    return crisp - border


def best_mask(cut: ModelCut, pic: Image.Image, kind: str,
              report: dict[str, Any] | None = None) -> tuple[str, Image.Image] | None:
    """종류별 후보 모델을 차례로 돌려 점수가 가장 높은 (모델 이름, 원본 크기 마스크). 하나도 못 쓰면 None.

    없는 모델·실패한 모델은 건너뛴다. 점수가 같으면 앞 후보를 쓴다.
    report 를 넘기면 후보마다 점수(쓸 수 없으면 None, 실패면 오류 이름)를 적는다.
    """
    best: tuple[float, str, Image.Image] | None = None
    for name in CANDIDATES.get(kind, CANDIDATES["general"]):
        try:
            m = cut(name, pic).convert("L")
        except Exception as e:  # noqa: BLE001 — 파일 없음·onnx 오류 모두 건너뛴다
            if report is not None:
                report[name] = type(e).__name__
            continue
        if m.size != pic.size:
            m = m.resize(pic.size, Image.BILINEAR)
        sc = mask_score(m)
        if report is not None:
            report[name] = None if sc is None else round(sc, 3)
        if sc is not None and (best is None or sc > best[0]):
            best = (sc, name, m)
    return (best[1], best[2]) if best else None


# --- 모델 실행 -----------------------------------------------------------------

def _ort_session(path: Path):
    import onnxruntime as ort

    return ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])


def _imagenet(pic: Image.Image, size: int) -> np.ndarray:
    """정사각형으로 늘린 뒤 RGB/255 → ImageNet 정규화 → [1,3,size,size] float32(fp16 파일도 입력은 float32)."""
    x = np.asarray(pic.convert("RGB").resize((size, size), Image.BILINEAR), dtype=np.float32) / 255
    x = (x - _MEAN) / _STD
    return x.transpose(2, 0, 1)[None].astype(np.float32)


def _to_image(a: np.ndarray, size: tuple[int, int]) -> Image.Image:
    return Image.fromarray((np.clip(a, 0, 1) * 255).round().astype("uint8")).resize(size, Image.BILINEAR)


def _rembg_file(name: str) -> Path | None:
    """rembg 가 이미 받아 둔 모델 파일 경로. 없으면 None(new_session 은 없으면 내려받으므로 먼저 확인한다)."""
    from rembg.sessions import sessions_class

    for c in sessions_class:
        if c.name() == name:
            found = c.resolve_existing(f"{name}.onnx")
            return Path(found) if found else None
    return None


class ModelCutter:
    """ModelCut 구현. 세션은 처음 쓸 때 한 번만 열어 실행 내내 다시 쓴다(실패도 기억해 다시 열지 않는다)."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self._sessions: dict[str, Any] = {}

    def _session(self, name: str):
        if name not in self._sessions:
            try:
                self._sessions[name] = self._open(name)
            except Exception as e:  # noqa: BLE001
                self._sessions[name] = e
        s = self._sessions[name]
        if isinstance(s, Exception):
            raise s
        return s

    def _open(self, name: str):
        if name == BIREFNET:
            path = self.root / BIREFNET_FILE
            if not path.exists():
                raise FileNotFoundError(str(path))
            return _ort_session(path)
        if name not in REMBG_MODELS:
            raise ValueError(f"쓰지 않는 모델: {name}")
        if _rembg_file(name) is None:
            raise FileNotFoundError(f"rembg 모델 파일 없음: {name}")
        import rembg

        return rembg.new_session(name)

    def __call__(self, name: str, pic: Image.Image) -> Image.Image:
        if name != BIREFNET and name not in REMBG_MODELS:
            raise ValueError(f"쓰지 않는 모델: {name}")
        sess = self._session(name)
        pic = pic.convert("RGB")
        if name == BIREFNET:
            logits = np.squeeze(sess.run(["output_image"], {"input_image": _imagenet(pic, BIREFNET_SIZE)})[0])
            return _to_image(1 / (1 + np.exp(-logits.astype(np.float32))), pic.size)
        import rembg

        return rembg.remove(pic, session=sess, only_mask=True).convert("L").resize(pic.size)


def _importable(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:  # noqa: BLE001 — sys.modules 에 None 으로 막힌 경우 포함
        return False


def load_cutter(root: str | Path | None = None) -> ModelCutter | None:
    """누끼 함수. rembg 도 onnxruntime 도 없으면 None. 세션은 실제로 쓸 때 연다."""
    if not (_importable("rembg") or _importable("onnxruntime")):
        return None
    return ModelCutter(model_dir(root))


def people_model_present(root: str | Path | None = None) -> bool:
    """사람 후보 모델(CANDIDATES['people']) 파일이 하나라도 이 PC 에 있는지. 내려받지 않는다."""
    if not _importable("onnxruntime"):
        return False
    for name in CANDIDATES["people"]:
        try:
            if name == BIREFNET:
                if (model_dir(root) / BIREFNET_FILE).exists():
                    return True
            elif _importable("rembg") and _rembg_file(name) is not None:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def load_depth(root: str | Path | None = None) -> DepthFn | None:
    """Depth Anything V2 small 깊이 함수. 파일이나 onnxruntime 이 없으면 None."""
    path = model_dir(root) / DEPTH_FILE
    if not path.exists() or not _importable("onnxruntime"):
        return None
    sess = _ort_session(path)

    def depth(pic: Image.Image) -> Image.Image:
        pic = pic.convert("RGB")
        d = np.squeeze(sess.run(["predicted_depth"], {"pixel_values": _imagenet(pic, DEPTH_SIZE)})[0])
        d = d.astype(np.float32)
        d = (d - d.min()) / (float(d.max() - d.min()) + 1e-6)   # 상대 깊이(클수록 가깝다) → 0~1
        return _to_image(d, pic.size)

    return depth
