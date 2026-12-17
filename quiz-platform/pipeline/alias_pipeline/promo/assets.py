"""홍보 묶음에 쓸 사진 내려받기와 링크 만들기."""
import io
import re
from pathlib import Path
from urllib.parse import quote

from PIL import Image, UnidentifiedImageError

from alias_pipeline.evidence.http import Http, SourceUnavailable

MAX_IMAGE_BYTES = 10 * 1024 * 1024
SITE = "https://quiz-rank.com"
_EXT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif"}


def play_url(q: dict, ref: str) -> str:
    """`https://quiz-rank.com/quiz-play?id=<slug 또는 id>&ref=<ref>`. slug 가 있으면 slug 를 쓴다."""
    ident = q.get("quiz_slug") or q.get("quiz_id") or ""
    return f"{SITE}/quiz-play?id={quote(str(ident), safe='')}&ref={ref}"


def _open_checked(data: bytes) -> str | None:
    """Pillow 로 열리면 저장 확장자, 아니면 None."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format
            im.verify()
        return _EXT.get(fmt or "")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None


def _safe(qid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", qid)


def fetch_images(http: Http, questions: list[dict], cache_dir: Path) -> tuple[dict[str, Path], list[str]]:
    """사진 문제의 이미지(`video_id` 가 주소)를 `cache_dir` 에 받는다.

    반환: (question_id → 파일, 실패한 question_id 목록). 실패는 예외 대신 목록에 담는다:
    주소 없음, 오류 응답(404 등), 10MB 초과, Pillow 로 열리지 않는 본문. 받아 둔 파일이 있으면 다시 받지 않는다."""
    cache_dir = Path(cache_dir)
    ok: dict[str, Path] = {}
    failed: list[str] = []
    for q in questions:
        qid = q.get("question_id")
        if not qid:
            continue
        url = str(q.get("video_id") or "")
        if not url.startswith(("http://", "https://")):
            failed.append(qid)
            continue
        cached = next((f for f in sorted(cache_dir.glob(_safe(qid) + ".*")) if not f.name.endswith(".mask.png")),
                      None) if cache_dir.exists() else None   # 누끼 마스크 캐시는 사진이 아니다
        if cached and _open_checked(cached.read_bytes()):
            ok[qid] = cached
            continue
        try:
            data = http.get_bytes("promo_photo", url, MAX_IMAGE_BYTES)
        except SourceUnavailable:
            failed.append(qid)
            continue
        ext = _open_checked(data)
        if ext is None:
            failed.append(qid)
            continue
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / f"{_safe(qid)}.{ext}"
        path.write_bytes(data)
        ok[qid] = path
    return ok, failed
