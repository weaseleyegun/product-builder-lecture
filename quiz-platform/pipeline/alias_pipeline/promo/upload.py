"""운영자 본인 YouTube 채널(퀴즈랭크 Quiz-Rank)에 홍보 묶음 A 영상을 올린다. 수동 실행과 매일 자동 업로드에 쓴다.

- 범위는 youtube.upload 하나뿐이다. 댓글·채널 정보는 읽거나 쓰지 않는다(고정 댓글은 직접 단다).
- OAuth 클라이언트 파일과 토큰은 docs/private/youtube/ 에만 둔다(git 에 올라가지 않음). 값은 출력하지 않는다.
- 기본값은 public(바로 공개). 미리 확인하려면 --privacy private 또는 unlisted 를 붙인다.
  심사(감사) 없이도 공개 업로드가 된다(2026-12-17 확인). 업로드는 1회 1포인트, 하루 100회 별도 한도.

- 자동 업로드(auto_upload): 04:00 묶음 직후 A1 은 12:00, A2 는 19:00 에 공개되도록 예약한다(publishAt).
  이미 그 시각이 지났으면 바로 공개. 올린 것은 그날 폴더의 uploads.json 에 적어 두 번 올리지 않는다.
  서비스 안에서는 브라우저 로그인을 띄우지 않는다(LoginNeeded → 알림).

사용: python -m alias_pipeline.promo.upload --day 20261217 --item A1 [--privacy public|unlisted|private]
      python -m alias_pipeline.promo.upload --login   (로그인만 다시 하기)
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
PRIVACY = ("private", "unlisted", "public")
TITLE_MAX = 100
CATEGORY_ENTERTAINMENT = "24"

REPO = Path(__file__).resolve().parents[3]
YT_DIR = REPO / "docs" / "private" / "youtube"
PROMO_DIR = REPO / "docs" / "private" / "promo"
SLOTS = {"A1": 12, "A2": 19}   # 자동 업로드 공개 시각(운영 PC 시간대)
SLOT_MARGIN = timedelta(minutes=10)
RECORD = "uploads.json"


class LoginNeeded(RuntimeError):
    """저장된 로그인이 없거나 끊겼다. 운영자가 --login 으로 다시 로그인해야 한다."""


def _block_after(section: str, label: str) -> str:
    m = re.search(rf"^{re.escape(label)}[^\n]*\n```\n(.*?)\n```", section, re.M | re.S)
    if not m:
        raise KeyError(label)
    return m.group(1).strip()


def parse_pack_item(pack_md: str, item: str) -> dict[str, Any]:
    """pack.md 의 `## <item> · ...` 섹션에서 파일 이름·제목·설명(+해시태그)·태그·고정 댓글을 꺼낸다."""
    m = re.search(rf"^## {re.escape(item)} · [^\n]*\(`([^`]+)`[^\n]*\n(.*?)(?=^## |\Z)", pack_md, re.M | re.S)
    if not m:
        raise KeyError(item)
    filename, section = m.group(1), m.group(2)
    tags_line = _block_after(section, "해시태그")
    return {
        "file": filename,
        "title": _block_after(section, "제목"),
        "description": _block_after(section, "설명") + "\n\n" + tags_line,
        "tags": [t.lstrip("#") for t in tags_line.split() if t.startswith("#")],
        "comment": _block_after(section, "고정 댓글"),
    }


def upload_video(service, path: Path, *, title: str, description: str, tags: list[str] | None = None,
                 privacy: str = "public", publish_at: datetime | None = None) -> str:
    """영상을 올리고 video id 를 돌려준다. 큰 파일도 끊어 올린다(resumable).
    publish_at 을 주면 그 시각까지 비공개로 두었다가 유튜브가 공개로 바꾼다(예약 공개)."""
    if privacy not in PRIVACY:
        raise ValueError(f"privacy 는 {PRIVACY} 중 하나")
    from googleapiclient.http import MediaFileUpload

    status: dict[str, Any] = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if publish_at is not None:
        status["privacyStatus"] = "private"   # 예약 공개는 private + publishAt 이어야 한다
        status["publishAt"] = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {
        "snippet": {"title": title[:TITLE_MAX], "description": description[:5000],
                    "tags": tags or [], "categoryId": CATEGORY_ENTERTAINMENT},
        "status": status,
    }
    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=-1, resumable=True)
    req = service.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def load_service(yt_dir: Path = YT_DIR, *, interactive: bool = True):
    """저장된 토큰을 쓰고, 만료됐으면 새로 고친다. 그래도 안 되면 interactive 일 때만 브라우저 로그인을 띄우고,
    아니면 LoginNeeded 를 던진다(자동 실행은 사람이 없다)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    secret, token = yt_dir / "client_secret.json", yt_dir / "token.json"
    creds = Credentials.from_authorized_user_file(str(token), SCOPES) if token.exists() else None
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            token.write_text(creds.to_json(), encoding="utf-8")
        except Exception:  # noqa: BLE001 — 권한을 철회했거나 오래된 토큰: 다시 로그인
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            raise LoginNeeded("저장된 유튜브 로그인이 없거나 끊겼어요")
        if not secret.exists():
            raise SystemExit(f"OAuth 클라이언트 파일이 없어요: {secret}")
        from google_auth_oauthlib.flow import InstalledAppFlow
        creds = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES).run_local_server(port=0)
        token.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def publish_time(now: datetime, hour: int) -> datetime | None:
    """오늘 hour 시 정각. 이미 지났거나 10분 안이면 None(바로 공개)."""
    slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    return slot if slot - now > SLOT_MARGIN else None


def _load_record(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def auto_upload(day_dir: Path, names: list[str], now: datetime, service_factory: Callable[[], Any], *,
                uploader: Callable[..., str] = upload_video, scrub: Callable[[str], str] = lambda t: t) -> list[dict]:
    """그날 묶음의 A 영상들을 예약 공개로 올린다. 항목마다 결과 dict 를 돌려주고 예외는 던지지 않는다.
    결과: name, ok, url, publish_at(ISO 또는 None=바로 공개), comment / skipped / login_needed, error"""
    day_dir = Path(day_dir)
    record_path = day_dir / RECORD
    record = _load_record(record_path)
    out: list[dict] = []
    todo = [n for n in names if n not in record]
    out += [dict(record[n], name=n, ok=True, skipped=True) for n in names if n in record]
    if not todo:
        return out
    try:
        service = service_factory()
    except LoginNeeded as e:
        return out + [{"name": n, "ok": False, "login_needed": True, "error": str(e)} for n in todo]
    except Exception as e:  # noqa: BLE001
        return out + [{"name": n, "ok": False, "error": scrub(f"{type(e).__name__}: {e}")[:300]} for n in todo]
    pack = (day_dir / "pack.md").read_text(encoding="utf-8")
    for n in todo:
        try:
            it = parse_pack_item(pack, n)
            when = publish_time(now, SLOTS.get(n, 12))
            vid = uploader(service, day_dir / it["file"], title=it["title"], description=it["description"],
                           tags=it["tags"], privacy="public", publish_at=when)
            r = {"url": f"https://youtu.be/{vid}", "publish_at": when.isoformat() if when else None,
                 "comment": it["comment"]}
            record[n] = r
            record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            out.append(dict(r, name=n, ok=True))
        except Exception as e:  # noqa: BLE001 — 한 영상이 실패해도 다음 영상은 올린다
            out.append({"name": n, "ok": False, "error": scrub(f"{type(e).__name__}: {e}")[:300]})
    order = {n: i for i, n in enumerate(names)}
    return sorted(out, key=lambda r: order.get(r["name"], 99))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m alias_pipeline.promo.upload")
    ap.add_argument("--day", help="묶음 날짜 YYYYMMDD")
    ap.add_argument("--item", help="A1, A2 처럼 pack.md 의 섹션 이름")
    ap.add_argument("--privacy", default="public", choices=PRIVACY)
    ap.add_argument("--login", action="store_true", help="업로드 없이 로그인만 다시 한다")
    a = ap.parse_args(argv)
    if a.login:
        load_service()
        print("유튜브 로그인을 저장했어요.")
        return 0
    if not (a.day and a.item):
        ap.error("--day 와 --item 이 필요해요 (로그인만 하려면 --login)")
    day_dir = PROMO_DIR / a.day
    it = parse_pack_item((day_dir / "pack.md").read_text(encoding="utf-8"), a.item)
    vid = upload_video(load_service(), day_dir / it["file"], title=it["title"],
                       description=it["description"], tags=it["tags"], privacy=a.privacy)
    print(f"올림: https://youtu.be/{vid} ({a.privacy})")
    print("고정 댓글로 달 내용:")
    print(it["comment"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
