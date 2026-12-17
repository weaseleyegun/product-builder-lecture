"""운영자 본인 채널 업로드: pack.md 에서 제목·설명 꺼내기, 업로드 요청 모양."""
from pathlib import Path

import pytest

from alias_pipeline.promo.upload import SCOPES, parse_pack_item, upload_video

PACK = """# 오늘의 홍보 묶음 2026-12-17

## A1 · 이모지 퀴즈 (`A1.mp4`, 퀴즈랭크 메인 채널)

배경음악: x.mp3 (오디오 보관함 곡, 영상에 이미 들어 있어요)

제목
```
이모지 노래 퀴즈 3문제 🎤
```
설명
```
이모지로 노래를 맞혀요.

사진 출처
a (CC BY)
```
해시태그 (설명 맨 아래에 붙이기)
```
#Shorts #노래퀴즈 #이모지
```
고정 댓글 (올린 뒤 직접 달고 고정; Shorts 설명의 링크는 눌러지지 않아요)
```
전체 퀴즈: https://quiz-rank.com/quiz-play?id=1&ref=yt_a
```

## A2 · 초성 퀴즈 (`A2.mp4`, 퀴즈랭크 메인 채널)

제목
```
초성 퀴즈
```
설명
```
초성만 보고 맞혀요.
```
해시태그 (설명 맨 아래에 붙이기)
```
#Shorts #초성퀴즈
```
고정 댓글 (올린 뒤 직접 달고 고정; Shorts 설명의 링크는 눌러지지 않아요)
```
여기: https://quiz-rank.com/quiz-play?id=2&ref=yt_a
```
"""


def test_scope_is_upload_only():
    assert SCOPES == ["https://www.googleapis.com/auth/youtube.upload"]


def test_parse_pack_item_takes_title_description_tags_and_comment():
    it = parse_pack_item(PACK, "A1")
    assert it["file"] == "A1.mp4"
    assert it["title"] == "이모지 노래 퀴즈 3문제 🎤"
    assert it["description"] == "이모지로 노래를 맞혀요.\n\n사진 출처\na (CC BY)\n\n#Shorts #노래퀴즈 #이모지"
    assert it["tags"] == ["Shorts", "노래퀴즈", "이모지"]
    assert it["comment"].endswith("ref=yt_a")


def test_parse_pack_item_second_section_does_not_bleed():
    it = parse_pack_item(PACK, "A2")
    assert it["title"] == "초성 퀴즈"
    assert "이모지" not in it["description"]


def test_parse_pack_item_missing_item_raises():
    with pytest.raises(KeyError):
        parse_pack_item(PACK, "B1")


class FakeRequest:
    def __init__(self):
        self.n = 0

    def next_chunk(self):
        self.n += 1
        return (None, {"id": "vid123"}) if self.n >= 2 else (object(), None)


class FakeVideos:
    def __init__(self):
        self.kw = None

    def insert(self, **kw):
        self.kw = kw
        return FakeRequest()


class FakeService:
    def __init__(self):
        self.v = FakeVideos()

    def videos(self):
        return self.v


def test_upload_video_sends_public_short_with_metadata(tmp_path):
    f = tmp_path / "A1.mp4"
    f.write_bytes(b"00")
    svc = FakeService()
    vid = upload_video(svc, f, title="t" * 120, description="d", tags=["Shorts"])
    assert vid == "vid123"
    body = svc.v.kw["body"]
    assert svc.v.kw["part"] == "snippet,status"
    assert len(body["snippet"]["title"]) == 100          # 유튜브 제목 한도
    assert body["snippet"]["tags"] == ["Shorts"]
    assert body["status"]["privacyStatus"] == "public"
    assert body["status"]["selfDeclaredMadeForKids"] is False


def test_cli_default_privacy_is_public(monkeypatch, tmp_path):
    import alias_pipeline.promo.upload as up
    day = tmp_path / "20261217"
    day.mkdir()
    (day / "pack.md").write_text(PACK, encoding="utf-8")
    (day / "A1.mp4").write_bytes(b"00")
    seen = {}
    monkeypatch.setattr(up, "PROMO_DIR", tmp_path)
    monkeypatch.setattr(up, "load_service", lambda: "svc")
    monkeypatch.setattr(up, "upload_video", lambda svc, path, **kw: seen.update(kw) or "vid")
    assert up.main(["--day", "20261217", "--item", "A1"]) == 0
    assert seen["privacy"] == "public"


def test_upload_video_rejects_unknown_privacy(tmp_path):
    f = tmp_path / "A1.mp4"
    f.write_bytes(b"00")
    with pytest.raises(ValueError):
        upload_video(FakeService(), f, title="t", description="d", privacy="everyone")
