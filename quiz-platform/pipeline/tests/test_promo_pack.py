import io
import re
from datetime import date
from pathlib import Path

import httpx
from PIL import Image

from alias_pipeline.evidence.http import Http
from alias_pipeline.promo.assets import MAX_IMAGE_BYTES, fetch_images, play_url
from alias_pipeline.promo.copy import A_COPY, B_COPY, CM_COPY
from alias_pipeline.promo.pack import sync_pack, write_pack
from alias_pipeline.promo.pick import AItem, CmItem, PackPlan

TODAY = date(2026, 12, 17)
CREDIT = "이미지: Byrdyak, CC BY-SA 4.0, Wikimedia Commons (Three giraffes 01)"


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    return buf.getvalue()


def make_http(routes):
    def handler(req):
        r = routes.get(str(req.url))
        return r(req) if callable(r) else (r or httpx.Response(404))
    return Http(transport=httpx.MockTransport(handler), min_interval={})


def q(qid, quiz="quiz-1", slug=None, kind="song", answer="아이유 - 좋은 날", expl=None, vid="abcdefghijk"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": slug, "quiz_title": "t", "answer": answer,
            "explanation": expl, "video_id": vid, "options": None, "kind": kind, "play_count": 1,
            "prompt": "x", "artist": "아이유", "title": "좋은 날"}


def plan():
    return PackPlan(
        a=[AItem(format="emoji", questions=[q("1", "q1"), q("2", "q2"), q("3", "q3")]),
           AItem(format="mosaic", questions=[
               q("4", "q4", kind="photo", answer="기린", expl=f"정답은 기린입니다. {CREDIT}", vid="https://x/g.jpg"),
               q("5", "q5", kind="photo", answer="말", expl="정답은 말입니다."),
               q("6", "q6", kind="photo", answer="소", expl="정답은 소입니다.")])],
        b=[q("7", "q7", slug="iu-songs"), q("8", "q8", answer="BTS - 봄날")],
        cm=CmItem(ref="cm_kpop", questions=[q("9", "q9"), q("10", "q10"), q("11", "q11")]),
        short=["A year: 쓸 수 있는 문제가 3개 미만이라 건너뜀"])


FILES = {"A1": "A1.mp4", "A2": "A2.mp4", "B1": "B1.mp4", "B1b": "B1b.mp4", "community": "community.png"}


def pack_text(tmp_path, files=FILES, p=None, short=None):
    p = p or plan()
    path = write_pack(tmp_path / "20261217", p, files, TODAY, p.short if short is None else short)
    return path.read_text(encoding="utf-8")


def test_failed_image_is_reported_not_raised(tmp_path):
    big = httpx.Response(200, content=b"\x89PNG" + b"0" * (MAX_IMAGE_BYTES + 1))
    http = make_http({
        "https://x/ok.png": httpx.Response(200, content=png_bytes()),
        "https://x/missing.png": httpx.Response(404),
        "https://x/page.html": httpx.Response(200, content=b"<html>not an image</html>"),
        "https://x/big.png": big,
    })
    qs = [q("ok", vid="https://x/ok.png"), q("nf", vid="https://x/missing.png"),
          q("html", vid="https://x/page.html"), q("big", vid="https://x/big.png"), q("nourl", vid=None)]
    ok, failed = fetch_images(http, qs, tmp_path / "cache")
    assert list(ok) == ["ok"] and ok["ok"].exists()
    Image.open(ok["ok"]).verify()
    assert failed == ["nf", "html", "big", "nourl"]


def test_play_url_prefers_slug_and_adds_ref():
    assert play_url(q("1", "uuid-1", slug="iu-songs"), "yt_a") == "https://quiz-rank.com/quiz-play?id=iu-songs&ref=yt_a"
    assert play_url(q("1", "uuid-1"), "cm_kpop") == "https://quiz-rank.com/quiz-play?id=uuid-1&ref=cm_kpop"
    assert "id=a%20b%2Fc&" in play_url(q("1", "a b/c"), "yt_b")


def test_pack_md_has_each_video_section_and_links_with_ref(tmp_path):
    t = pack_text(tmp_path)
    assert t.count("ref=yt_a") == 2
    assert t.count("ref=cm_") == 1
    for h in ("## A1", "## A2", "## B1", "## 커뮤니티 글", "## 오늘 할 일", "## 부족 사유"):
        assert h in t
    assert "후렴" in t and "10초" in t and "예비 곡" in t
    assert "K-POP 팬 커뮤니티" in t and "홍보 규칙" in t


def test_pack_md_b_link_once_and_backup_has_own_link(tmp_path):
    t = pack_text(tmp_path)
    # B1 고정 댓글 + 예비 곡 링크 블록
    assert t.count("ref=yt_b") == 2
    t2 = pack_text(tmp_path, files={k: v for k, v in FILES.items() if k != "B1b"})
    assert t2.count("ref=yt_b") == 1 and "B1b.mp4" not in t2


def test_pack_md_skips_sections_for_missing_files(tmp_path):
    t = pack_text(tmp_path, files={"A1": "A1.mp4"})
    assert "## A1" in t and "## A2" not in t and "## B1" not in t
    assert "A2.mp4" not in t and "B1.mp4" not in t and "community.png" not in t
    assert "## 커뮤니티 글" in t and "만들지 못했어요" in t  # 글은 이미지 없이도 올릴 수 있다


def test_pack_md_quotes_photo_credit_from_explanation(tmp_path):
    t = pack_text(tmp_path)
    assert CREDIT in t
    assert "정답은 기린입니다." not in t


def test_titles_are_at_most_100_chars_and_hashtags_3_to_5(tmp_path):
    for c in [c for v in A_COPY.values() for c in v] + B_COPY:
        assert len(c["title"]) <= 100 and 3 <= len(c["tags"]) <= 5 and c["tags"][0] == "#Shorts"
    for v in A_COPY.values():
        assert len(v) >= 3
    assert len(B_COPY) >= 3 and all(len(v) >= 3 for v in CM_COPY.values())
    assert all(len(c["title"]) <= 100 for v in CM_COPY.values() for c in v)
    t = pack_text(tmp_path)
    tag_lines = [ln for ln in t.splitlines() if ln.startswith("#") and not ln.startswith(("# ", "## ", "### "))]
    assert len(tag_lines) == 3
    for ln in tag_lines:
        assert 3 <= len(ln.split()) <= 5


def test_copy_rotates_by_date_and_is_deterministic():
    from alias_pipeline.promo.copy import a_copy
    titles = {a_copy("emoji", date(2026, 12, d))["title"] for d in range(10, 13)}
    assert len(titles) == 3
    assert a_copy("emoji", TODAY) == a_copy("emoji", TODAY)


def test_pack_md_lists_shortages(tmp_path):
    t = pack_text(tmp_path)
    assert "A year: 쓸 수 있는 문제가 3개 미만이라 건너뜀" in t
    assert "## 부족 사유" not in pack_text(tmp_path, short=[])


def test_each_copyable_value_is_in_a_code_block(tmp_path):
    t = pack_text(tmp_path)
    assert t.count("```") % 2 == 0 and t.count("```") >= 2 * 14


def test_sync_copies_folder_and_survives_missing_root(tmp_path):
    day = tmp_path / "work" / "20261217"
    day.mkdir(parents=True)
    (day / "pack.md").write_text("v1", encoding="utf-8")
    root = tmp_path / "sync"
    root.mkdir()
    dest, reason = sync_pack(day, root)
    assert reason is None and Path(dest) == root / "20261217"
    (day / "pack.md").write_text("v2", encoding="utf-8")
    sync_pack(day, root)
    assert (root / "20261217" / "pack.md").read_text(encoding="utf-8") == "v2"
    assert sync_pack(day, None)[0] is None and sync_pack(day, None)[1]
    assert sync_pack(day, tmp_path / "nope") == (None, f"동기화 폴더가 없음: {tmp_path / 'nope'}")


def test_decompression_bomb_is_a_failed_fetch_not_an_exception(tmp_path, monkeypatch):
    http = make_http({"https://x/ok.png": httpx.Response(200, content=png_bytes())})

    def boom(*a, **k):
        raise Image.DecompressionBombError("too big")
    monkeypatch.setattr(Image, "open", boom)
    ok, failed = fetch_images(http, [q("bomb", vid="https://x/ok.png")], tmp_path / "cache")
    assert ok == {} and failed == ["bomb"]


def test_copy_matches_video_timing_and_has_no_operator_notes():
    from alias_pipeline.promo.render import A_QUESTION_SHOW
    emoji_text = " ".join(c["desc"] for c in A_COPY["emoji"])
    assert f"{A_QUESTION_SHOW}초" in emoji_text
    assert not any("올리면" in c["desc"] for c in B_COPY)


def test_cm_fallback_copy_and_fit_are_neutral(tmp_path):
    from alias_pipeline.promo.copy import CM_FALLBACK_COPY, cm_copy
    for c in CM_FALLBACK_COPY:
        assert "애니" not in c["title"] + c["body"] and "게임" not in c["title"] + c["body"]
    assert cm_copy("cm_anime", TODAY, fallback=True) in CM_FALLBACK_COPY
    p = plan().model_copy(update={"cm": CmItem(ref="cm_anime", fallback=True,
                                               questions=[q("9", "q9"), q("10", "q10"), q("11", "q11")])})
    t = pack_text(tmp_path, p=p)
    sec = t[t.index("## 커뮤니티 글"):].split("\n## ")[0]
    assert "애니" not in sec and "게임" not in sec and "ref=cm_anime" in sec


# --- 주제 문구 -----------------------------------------------------------------

SUBJECTS = ("idol", "group", "player", "star", "food", "place", "anime", "animal", "art")
WHAT = {"idol": "아이돌", "group": "그룹", "player": "축구", "star": "스타", "food": "음식", "place": "명소",
        "anime": "애니", "animal": "동물", "art": "명화"}


def _all_topic_copies():
    from alias_pipeline.promo.copy import a_copy
    out = []
    for i in range(6):
        d = date(2026, 12, 18 + i)
        for fmt in ("silhouette", "neon", "mosaic"):
            for sub in SUBJECTS:
                out.append((fmt, sub, a_copy(fmt, d, i % 2, subject=sub)))
        for fmt in ("emoji", "chosung", "year"):
            out.append((fmt, "kpop", a_copy(fmt, d, i % 2, subject="kpop")))
    return out


def test_topic_copy_names_the_topic_and_keeps_limits():
    for fmt, sub, c in _all_topic_copies():
        assert len(c["title"]) <= 100, c["title"]
        assert 3 <= len(c["tags"]) <= 5 and c["tags"][0] == "#Shorts", c["tags"]
        assert "{url}" in c["comment"]
        want = "K-POP" if sub == "kpop" else WHAT[sub]
        assert want in c["title"], (fmt, sub, c["title"])
        if sub != "anime":
            assert "캐릭터" not in c["title"] + c["desc"]
        if fmt == "neon":
            assert "또렷" not in c["desc"] and "선명" not in c["desc"]


def test_topic_copy_rotates_and_unknown_subject_keeps_old_copy():
    from alias_pipeline.promo.copy import a_copy
    titles = {a_copy("mosaic", date(2026, 12, d), subject="food")["title"] for d in range(10, 13)}
    assert len(titles) == 3
    assert a_copy("emoji", TODAY) == a_copy("emoji", TODAY, subject=None)


def test_pack_heading_and_copy_follow_the_topic(tmp_path):
    food = [q(str(i), f"qf{i}", kind="photo", answer="찜닭", expl="정답은 찜닭입니다.") for i in range(3)]
    for x in food:
        x["quiz_title"] = "한국 음식 사진 줌 인 퀴즈"
    p = PackPlan(a=[AItem(format="mosaic", questions=food, topic="food_photo")])
    t = pack_text(tmp_path, files={"A1": "A1.mp4"}, p=p, short=[])
    assert "## A1 · 음식 모자이크 사진 퀴즈 (`A1.mp4`" in t
    assert "#음식퀴즈" in t
