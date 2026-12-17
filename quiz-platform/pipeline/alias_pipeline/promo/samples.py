"""개발용 샘플 렌더러(업로드·네트워크·DB·상태 파일 없음).

python -m alias_pipeline.promo.samples --out <폴더> --photos <그림 폴더> [--date YYYY-MM-DD]
    [--types kurumi=anime,svt=people]

--photos 의 그림 파일 3장으로 가짜 사진 문제를 만들어 A 영상 6편(silhouette·neon·mosaic·emoji·chosung·year)과
B 영상 1편을 렌더한다. 운영과 같은 코드(load_fonts·theme_for·hook_for·render_a·render_b·누끼 고르기·깊이 지도)를 쓴다.
사진 종류(anime·people·general)는 --types(파일 이름 앞부분=종류)로 정하고, 없으면 파일 이름에 든 낱말
(_KIND_WORDS: kurumi·anime → anime, svt·idol·people → people)로, 그것도 없으면 general 로 정한다.
종류에 맞는 퀴즈 제목을 붙여 운영과 똑같이 quiz_type → 후보 모델 → 점수로 누끼를 고르고, 사진마다 이긴 모델을 출력한다.
누끼를 쓸 수 없으면 silhouette 는 모자이크로 대신하고 파일 이름에 그렇게 적는다.
"""
import argparse
import os
import sys
import time
from datetime import date
from pathlib import Path
from typing import Callable

from PIL import Image

from .models import CANDIDATES, best_mask, load_cutter, load_depth, quiz_type
from .hooks import hook_for
from .pick import AItem
from .render import RenderResult, load_fonts, render_a, render_b
from .theme import theme_for

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}
FORMATS = ("silhouette", "neon", "mosaic", "emoji", "chosung", "year")

_KIND_WORDS = (("kurumi", "anime"), ("anime", "anime"), ("svt", "people"), ("idol", "people"),
               ("people", "people"))
_KIND_TITLE = {"anime": "애니 캐릭터 사진 퀴즈", "people": "아이돌 얼굴 사진 퀴즈", "general": "사진 퀴즈"}
_PHOTO_NAMES = (("치킨", "이 음식은?"), ("돌탑", "이 물건은?"), ("쿠루미", "이 캐릭터는?"))
_SONGS = (("아이유", "좋은 날", "🌞🎉📅", "ㅈㅇ ㄴ", ["2010", "2011", "2012", "2013"], "2010"),
          ("BTS", "봄날", "🌸🌤️❄️", "ㅂㄴ", ["2016", "2017", "2018", "2019"], "2017"),
          ("싸이", "강남스타일", "🐴🕶️🏙️", "ㄱㄴㅅㅌㅇ", ["2011", "2012", "2013", "2014"], "2012"))


def _list_photos(folder: Path) -> list[Path]:
    return sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in PHOTO_EXT)


def parse_types(text: str | None) -> dict[str, str]:
    """"kurumi=anime,svt=people" → {"kurumi": "anime", "svt": "people"}. 모르는 종류면 끝낸다."""
    out = {}
    for part in (text or "").split(","):
        if not part.strip():
            continue
        name, _, kind = part.partition("=")
        kind = kind.strip()
        if kind not in CANDIDATES:
            raise SystemExit(f"모르는 사진 종류: {kind!r} (anime·people·general 중 하나)")
        out[name.strip().lower()] = kind
    return out


def photo_kind(path: Path, types: dict[str, str] | None = None) -> str:
    stem = Path(path).stem.lower()
    for name, kind in (types or {}).items():
        if stem.startswith(name):
            return kind
    return next((kind for word, kind in _KIND_WORDS if word in stem), "general")


def _photo_questions(photos: list[Path], types: dict[str, str] | None = None) -> list[dict]:
    qs = []
    for i, (ans, prompt) in enumerate(_PHOTO_NAMES):
        path = photos[i % len(photos)]
        title = _KIND_TITLE[photo_kind(path, types)]
        qs.append({"question_id": f"s-photo-{i}", "quiz_id": "sample", "quiz_title": title, "kind": "photo",
                   "answer": ans, "prompt": prompt, "video_id": f"{path}#{i}", "explanation": None, "options": None,
                   "_path": path})
    return qs


def _text_questions(fmt: str) -> list[dict]:
    qs = []
    for i, (artist, title, emoji, cho, years, ans_year) in enumerate(_SONGS):
        prompt = {"emoji": emoji, "chosung": cho, "year": years}[fmt]
        qs.append({"question_id": f"s-{fmt}-{i}", "quiz_id": "sample", "quiz_title": "샘플",
                   "kind": "year" if fmt == "year" else "song",
                   "answer": ans_year if fmt == "year" else f"{artist} - {title}",
                   "artist": artist, "title": title, "prompt": prompt, "video_id": None,
                   "explanation": None, "options": None})
    return qs


def _masks(qs: list[dict], cutter, progress: Callable[[str], None]) -> dict[str, Image.Image] | None:
    """문제마다 누끼 마스크(video_id 키). 하나라도 못 쓰면 None(운영 run.py 와 같은 규칙).
    사진마다 종류, 후보 점수, 이긴 모델, 걸린 시간을 출력한다."""
    if cutter is None:
        return None
    masks = {}
    for q in qs:
        kind = quiz_type(q["quiz_title"])
        report: dict = {}
        t0 = time.perf_counter()
        try:
            with Image.open(q["_path"]) as im:
                got = best_mask(cutter, im.convert("RGB"), kind, report)
        except Exception:  # noqa: BLE001
            got = None
        sec = time.perf_counter() - t0
        progress(f"누끼 {q['_path'].name}({kind}): {got[0] if got else '없음'} 선택, "
                 f"점수 {report}, {sec:.1f}초")
        if got is None:
            return None
        masks[q["video_id"]] = got[1]
    return masks


def _depths(qs: list[dict], depth, progress: Callable[[str], None]) -> dict[str, Image.Image]:
    """사진마다 깊이 지도(video_id 키). 못 만든 사진은 빠진다(그 문제는 3D 줌 없음)."""
    out: dict[str, Image.Image] = {}
    if depth is None:
        return out
    for q in qs:
        t0 = time.perf_counter()
        try:
            with Image.open(q["_path"]) as im:
                out[q["video_id"]] = depth(im.convert("RGB")).convert("L")
        except Exception as e:  # noqa: BLE001
            progress(f"깊이 {q['_path'].name}: 실패({type(e).__name__})")
            continue
        progress(f"깊이 {q['_path'].name}: {time.perf_counter() - t0:.1f}초")
    return out


def build_samples(out: Path, photos: Path, today: date | None = None,
                  get_cutter: Callable = load_cutter, get_depth: Callable = load_depth,
                  progress: Callable[[str], None] = print,
                  types: dict[str, str] | None = None) -> list[tuple[str, float]]:
    """샘플 7편을 out 에 렌더하고 [(파일 이름, 렌더 초)] 를 돌려준다."""
    files = _list_photos(photos)
    if not files:
        raise SystemExit(f"그림 파일이 없어요: {photos}")
    today = today or date.today()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    fonts = load_fonts(os.environ)
    ptxt = _photo_questions(files, types)
    images = {q["video_id"]: q["_path"] for q in ptxt}
    model_dir = os.environ.get("PROMO_MODEL_DIR")
    try:
        cutter = get_cutter(model_dir) if model_dir else get_cutter()
    except Exception:  # noqa: BLE001
        cutter = None
    try:
        depth_fn = get_depth(model_dir) if model_dir else get_depth()
    except Exception:  # noqa: BLE001
        depth_fn = None
    depths = _depths(ptxt, depth_fn, progress)

    results: list[tuple[str, float]] = []

    def done(name: str, r: RenderResult) -> None:
        results.append((name, r.seconds))
        progress(f"{name}: {r.seconds:.1f}초 ({r.frames}프레임)")

    for k, fmt in enumerate(FORMATS):
        slot = k % 2   # A1/A2 처럼 테마·문구를 두 칸으로 돌린다
        qs = ptxt if fmt in ("silhouette", "neon", "mosaic") else _text_questions(fmt)
        masks, name, use = None, f"A_{fmt}.mp4", fmt
        if fmt == "silhouette":
            masks = _masks(qs, cutter, progress)
            if masks is None:
                use, name = "mosaic", "A_silhouette-as-mosaic.mp4"
                progress("silhouette: 누끼를 쓸 수 없어 모자이크로 대신해요")
        item = AItem(format=use, questions=qs)
        done(name, render_a(item, out / name, fonts, images, theme_for(today, slot),
                            hook_for(use, today, slot, None), masks,
                            depths=depths if fmt in ("silhouette", "neon", "mosaic") else None))

    artist, title = _SONGS[0][0], _SONGS[0][1]
    song = {"artist": artist, "title": title, "answer": f"{artist} - {title}", "prompt": "이 노래 제목은?"}
    done("B.mp4", render_b(song, out / "B.mp4", fonts, theme_for(today, 2)))
    return results


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="쇼츠 샘플 영상 렌더(업로드 없음)")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--photos", required=True, type=Path)
    ap.add_argument("--date", type=date.fromisoformat, default=None, help="테마·문구를 정할 날짜(기본 오늘)")
    ap.add_argument("--types", default=None,
                    help="사진 종류: 파일이름앞부분=anime|people|general, 쉼표로 여럿 (기본: 파일 이름 낱말로 추정)")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    res = build_samples(a.out, a.photos, a.date, types=parse_types(a.types))
    print(f"합계 {sum(s for _, s in res):.1f}초 (전체 {time.perf_counter() - t0:.1f}초), 폴더: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
