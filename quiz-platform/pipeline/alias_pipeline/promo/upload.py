"""운영자 본인 YouTube 채널에 홍보 묶음 영상을 올린다(A 채널용, 수동 실행).

- 범위는 youtube.upload 하나뿐이다. 댓글·채널 정보는 읽거나 쓰지 않는다(고정 댓글은 직접 단다).
- OAuth 클라이언트 파일과 토큰은 docs/private/youtube/ 에만 둔다(git 에 올라가지 않음). 값은 출력하지 않는다.
- 기본값은 public(바로 공개). 미리 확인하려면 --privacy private 또는 unlisted 를 붙인다.
  심사(감사) 없이도 공개 업로드가 된다(2026-12-17 확인). 업로드는 1회 1포인트, 하루 100회 별도 한도.

사용: python -m alias_pipeline.promo.upload --day 20261217 --item A1 [--privacy public|unlisted|private]
"""
import argparse
import re
import sys
from pathlib import Path
from typing import Any

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
PRIVACY = ("private", "unlisted", "public")
TITLE_MAX = 100
CATEGORY_ENTERTAINMENT = "24"

REPO = Path(__file__).resolve().parents[3]
YT_DIR = REPO / "docs" / "private" / "youtube"
PROMO_DIR = REPO / "docs" / "private" / "promo"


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
                 privacy: str = "public") -> str:
    """영상을 올리고 video id 를 돌려준다. 큰 파일도 끊어 올린다(resumable)."""
    if privacy not in PRIVACY:
        raise ValueError(f"privacy 는 {PRIVACY} 중 하나")
    from googleapiclient.http import MediaFileUpload

    body = {
        "snippet": {"title": title[:TITLE_MAX], "description": description[:5000],
                    "tags": tags or [], "categoryId": CATEGORY_ENTERTAINMENT},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(path), mimetype="video/mp4", chunksize=-1, resumable=True)
    req = service.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def load_service(yt_dir: Path = YT_DIR):
    """저장된 토큰을 쓰고, 없거나 만료되면 브라우저로 운영자 로그인을 받는다."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    secret, token = yt_dir / "client_secret.json", yt_dir / "token.json"
    creds = Credentials.from_authorized_user_file(str(token), SCOPES) if token.exists() else None
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:  # noqa: BLE001 — 테스트 모드 토큰은 7일이면 만료된다: 다시 로그인
            creds = None
    if not creds or not creds.valid:
        if not secret.exists():
            raise SystemExit(f"OAuth 클라이언트 파일이 없어요: {secret}")
        creds = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES).run_local_server(port=0)
        token.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m alias_pipeline.promo.upload")
    ap.add_argument("--day", required=True, help="묶음 날짜 YYYYMMDD")
    ap.add_argument("--item", required=True, help="A1, A2 처럼 pack.md 의 섹션 이름")
    ap.add_argument("--privacy", default="public", choices=PRIVACY)
    a = ap.parse_args(argv)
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
