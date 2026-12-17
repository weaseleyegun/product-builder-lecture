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


# --- 예약 공개와 자동 업로드 ----------------------------------------------------------
from datetime import datetime, timedelta, timezone

from alias_pipeline.promo.upload import LoginNeeded, auto_upload, load_service, publish_time

KST = timezone(timedelta(hours=9))


def test_upload_with_publish_at_is_private_until_scheduled_time(tmp_path):
    f = tmp_path / "A1.mp4"
    f.write_bytes(b"00")
    svc = FakeService()
    when = datetime(2026, 12, 18, 12, 0, tzinfo=KST)
    upload_video(svc, f, title="t", description="d", publish_at=when)
    status = svc.v.kw["body"]["status"]
    assert status["privacyStatus"] == "private"
    assert status["publishAt"] == "2026-12-18T03:00:00Z"


def test_publish_time_is_today_slot_or_none_when_passed():
    now = datetime(2026, 12, 18, 4, 0, tzinfo=KST)
    assert publish_time(now, 12) == datetime(2026, 12, 18, 12, 0, tzinfo=KST)
    assert publish_time(datetime(2026, 12, 18, 11, 55, tzinfo=KST), 12) is None   # 10분 안이면 바로 공개
    assert publish_time(datetime(2026, 12, 18, 20, 0, tzinfo=KST), 19) is None


def test_load_service_without_token_raises_login_needed_when_not_interactive(tmp_path):
    (tmp_path / "client_secret.json").write_text("{}", encoding="utf-8")
    with pytest.raises(LoginNeeded):
        load_service(tmp_path, interactive=False)


def _day(tmp_path):
    d = tmp_path / "20261217"
    d.mkdir()
    (d / "pack.md").write_text(PACK, encoding="utf-8")
    (d / "A1.mp4").write_bytes(b"00")
    (d / "A2.mp4").write_bytes(b"00")
    return d


def test_auto_upload_schedules_each_item_and_records_it(tmp_path):
    d = _day(tmp_path)
    calls = []

    def up(svc, path, **kw):
        calls.append((path.name, kw))
        return f"vid-{path.stem}"

    now = datetime(2026, 12, 17, 4, 0, tzinfo=KST)
    res = auto_upload(d, ["A1", "A2"], now, lambda: "svc", uploader=up)
    assert [r["name"] for r in res] == ["A1", "A2"] and all(r["ok"] for r in res)
    assert calls[0][1]["publish_at"] == datetime(2026, 12, 17, 12, 0, tzinfo=KST)
    assert calls[1][1]["publish_at"] == datetime(2026, 12, 17, 19, 0, tzinfo=KST)
    assert calls[0][1]["title"] == "이모지 노래 퀴즈 3문제 🎤"
    assert res[0]["url"] == "https://youtu.be/vid-A1"
    assert res[0]["comment"].endswith("ref=yt_a")
    # 다시 돌려도 같은 날 같은 영상은 또 올리지 않는다
    again = auto_upload(d, ["A1", "A2"], now, lambda: "svc", uploader=up)
    assert len(calls) == 2 and all(r.get("skipped") for r in again)


def test_auto_upload_after_slot_publishes_now(tmp_path):
    d = _day(tmp_path)
    seen = {}
    auto_upload(d, ["A1"], datetime(2026, 12, 17, 15, 0, tzinfo=KST), lambda: "svc",
                uploader=lambda svc, path, **kw: seen.update(kw) or "v")
    assert seen["publish_at"] is None and seen["privacy"] == "public"


def test_auto_upload_login_needed_stops_without_uploading(tmp_path):
    d = _day(tmp_path)

    def factory():
        raise LoginNeeded("token missing")

    res = auto_upload(d, ["A1", "A2"], datetime(2026, 12, 17, 4, 0, tzinfo=KST), factory,
                      uploader=lambda *a, **k: pytest.fail("should not upload"))
    assert [r["login_needed"] for r in res] == [True, True]


def test_auto_upload_one_failure_does_not_stop_the_other(tmp_path):
    d = _day(tmp_path)

    def up(svc, path, **kw):
        if path.name == "A1.mp4":
            raise RuntimeError("quota")
        return "v2"

    res = auto_upload(d, ["A1", "A2"], datetime(2026, 12, 17, 4, 0, tzinfo=KST), lambda: "svc", uploader=up)
    assert res[0]["ok"] is False and "quota" in res[0]["error"]
    assert res[1]["ok"] is True
    # 실패한 A1 은 기록되지 않아 다음에 다시 시도된다
    again = auto_upload(d, ["A1"], datetime(2026, 12, 17, 4, 0, tzinfo=KST), lambda: "svc",
                        uploader=lambda *a, **k: "v1")
    assert again[0]["ok"] is True
