import json
from datetime import date, timedelta
from pathlib import Path

from alias_pipeline.promo.chosung import chosung
from alias_pipeline.promo.pick import (
    A_FORMATS, CM_REFS, PHOTO_FORMATS, REUSE_DAYS, PackPlan, eligible, load_deny, load_emoji_table, pick_pack,
)
from alias_pipeline.promo.state import PromoState, load_state, save_state
from alias_pipeline.text import norm

TODAY = date(2026, 12, 17)
CONTENT = Path(__file__).resolve().parents[2] / "content" / "promo"


def song(qid, quiz, answer, play=1, title="노래 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": None,
            "play_count": play, "answer": answer, "question_text": None, "explanation": None,
            "video_id": "abcdefghijk", "options": None, "kind": "song"}


def year(qid, quiz, artist="소녀시대", title="Gee", y="2009", opts=("2007", "2009", "2010", "2012")):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": "발매 연도", "reveal_mode": None,
            "play_count": 1, "answer": y, "question_text": "이 곡이 발매된 해는?",
            "explanation": f"{artist} - {title}은(는) {y}년에 발매되었습니다.", "video_id": "abcdefghijk",
            "options": [{"text": o, "isCorrect": o == y} for o in opts], "kind": "year"}


def photo(qid, quiz, title="한국 음식 사진 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": "zoom",
            "play_count": 1, "answer": "찜닭", "question_text": "이 음식의 이름은?",
            "explanation": "정답은 찜닭입니다. 이미지: X, CC BY 2.0", "video_id": "https://x/storage/v1/object/public/a.jpg",
            "options": None, "kind": "photo"}


def text_q(qid, quiz, title="애니 캐릭터 출신 작품 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": None,
            "play_count": 1, "answer": "원피스", "question_text": "루피가 나오는 작품은?", "explanation": None,
            "video_id": None, "options": None, "kind": "other"}


HANGUL_SONGS = ["벚꽃 엔딩", "좋은 날", "밤편지", "사건의 지평선", "아무노래", "라일락", "다시 만난 세계", "하루하루"]
EMOJI_SONGS = [("트와이스", "Fancy"), ("뉴진스", "Hype Boy"), ("아이브", "LOVE DIVE"), ("에스파", "Next Level")]
TABLE = [{"artist": a, "title": t, "emoji": "🎵🎶💃"} for a, t in EMOJI_SONGS]


def big_pool():
    pool, n = [], 0
    for i, t in enumerate(HANGUL_SONGS):
        pool.append(song(f"h{i}", f"qh{i}", f"가수{i} - {t}", play=10 + i))
    for i, (a, t) in enumerate(EMOJI_SONGS):
        pool.append(song(f"e{i}", f"qe{i}", f"{a} - {t}", play=5))
    for i in range(4):
        pool.append(year(f"y{i}", f"qy{i}", title=f"곡{i}"))
        pool.append(photo(f"p{i}", f"qp{i}"))
    return pool


def all_qs(plan: PackPlan):
    out = [q for item in plan.a for q in item.questions] + list(plan.b)
    if plan.cm:
        out += plan.cm.questions
    return out


# --- chosung ---------------------------------------------------------------

def test_chosung_converts_hangul_and_skips_english():
    assert chosung("벚꽃 엔딩") == "ㅂㄲ ㅇㄷ"
    assert chosung("Dynamite") is None
    assert chosung("Love 1") is None
    assert chosung("아주 NICE") == "ㅇㅈ NICE"
    assert chosung("맛") is None


# --- state -----------------------------------------------------------------

def test_state_round_trips_and_defaults(tmp_path):
    p = tmp_path / "auto" / "promo_state.json"
    st = load_state(p)
    assert st == PromoState(used={}, next_a=0, next_cm=0, last_success_day=None)
    st.used["q1"] = "2026-12-01"
    st.next_a = 2
    save_state(p, st)
    assert load_state(p) == st
    assert json.loads(p.read_text(encoding="utf-8"))["used"] == {"q1": "2026-12-01"}


# --- eligible --------------------------------------------------------------

def test_eligible_drops_used_within_60_days_but_not_61():
    assert REUSE_DAYS == 60
    pool = [song("a", "qa", "가 - 벚꽃 엔딩"), song("b", "qb", "나 - 좋은 날"), song("c", "qc", "다 - 밤편지")]
    st = PromoState(used={"a": (TODAY - timedelta(days=60)).isoformat(),
                          "b": (TODAY - timedelta(days=61)).isoformat()})
    ids = [q["question_id"] for q in eligible(pool, st, TODAY, set(), set())]
    assert ids == ["b", "c"]


def test_eligible_drops_suspects_and_denied_artists():
    pool = [song("a", "qa", "가 - 벚꽃 엔딩"), song("b", "qb", "MC 몽 - 서커스"),
            year("c", "qc", artist="MC몽", title="서커스"), song("d", "qd", "라 - 밤편지")]
    ids = [q["question_id"] for q in eligible(pool, PromoState(), TODAY, {"a"}, {"MC몽"})]
    assert ids == ["d"]


# --- pick_pack -------------------------------------------------------------

def test_pick_rotates_a_formats_and_advances_two():
    plan = pick_pack(big_pool(), PromoState(next_a=5), TODAY, set(), set(), TABLE, None)
    assert A_FORMATS == ("silhouette", "emoji", "neon", "chosung", "mosaic", "year")
    assert PHOTO_FORMATS == ("silhouette", "neon", "mosaic")
    assert [i.format for i in plan.a] == ["year", "silhouette"]
    assert all(len(i.questions) == 3 for i in plan.a)
    assert plan.next_a == 7
    plan0 = pick_pack(big_pool(), PromoState(next_a=0), TODAY, set(), set(), TABLE, None)
    assert [i.format for i in plan0.a] == ["silhouette", "emoji"]
    assert plan0.short == []


def test_lead_format_differs_next_day_when_formats_were_skipped():
    # 노래 문제가 없어 emoji·chosung 을 못 만드는 날: 첫날은 silhouette 이 첫 자리
    pool = [photo(f"p{i}", f"qp{i}") for i in range(12)] + [year(f"y{i}", f"qy{i}", title=f"곡{i}") for i in range(12)]
    day1 = pick_pack(pool, PromoState(next_a=0), TODAY, set(), set(), TABLE, None)
    assert [i.format for i in day1.a] == ["silhouette", "neon"]
    used = {q["question_id"]: TODAY.isoformat() for i in day1.a for q in i.questions}
    day2 = pick_pack(pool, PromoState(next_a=day1.next_a, used=used), TODAY + timedelta(days=1),
                     set(), set(), TABLE, None)
    assert day2.a and day2.a[0].format != day1.a[0].format


def test_pick_skips_exhausted_format_and_notes_short():
    used = {f"e{i}": (TODAY - timedelta(days=3)).isoformat() for i in range(len(EMOJI_SONGS))}
    plan = pick_pack(big_pool(), PromoState(next_a=0, used=used), TODAY, set(), set(), TABLE, None)
    assert [i.format for i in plan.a] == ["silhouette", "chosung"]  # 사진이 4장뿐이라 neon 은 못 만든다
    assert any("emoji" in s for s in plan.short)


def test_pick_never_takes_two_questions_from_one_quiz_in_a_pack():
    pool = []
    for i, t in enumerate(HANGUL_SONGS):  # 두 문제씩 같은 퀴즈에
        pool.append(song(f"h{i}", f"quiz{i // 2}", f"가수{i} - {t}"))
    for i, (a, t) in enumerate(EMOJI_SONGS):
        pool.append(song(f"e{i}", f"quizE{i // 2}", f"{a} - {t}"))
    for i in range(6):
        pool.append(photo(f"p{i}", f"quizP{i // 3}"))
        pool.append(year(f"y{i}", f"quizY{i % 2}", title=f"곡{i}"))
    for next_a in range(6):
        plan = pick_pack(pool, PromoState(next_a=next_a), TODAY, set(), set(), TABLE, None)
        # 항목(영상·B 곡·커뮤니티)끼리는 퀴즈가 겹치지 않고, 연도 영상만 안에서 한 퀴즈를 여러 번 쓸 수 있다
        groups = [{q["quiz_id"] for q in i.questions} for i in plan.a] + [{q["quiz_id"]} for q in plan.b]
        groups += [{q["quiz_id"] for q in plan.cm.questions}] if plan.cm else []
        flat = [x for g in groups for x in g]
        assert len(flat) == len(set(flat)), (next_a, groups)
        for i in plan.a:
            if i.format != "year":
                assert len({q["quiz_id"] for q in i.questions}) == 3
        if plan.cm:
            assert len({q["quiz_id"] for q in plan.cm.questions}) == 3
        ids = [q["question_id"] for q in all_qs(plan)]
        assert len(ids) == len(set(ids))


def test_year_video_may_use_one_quiz_for_all_three():
    used = {"y9": (TODAY - timedelta(days=10)).isoformat()}
    pool = [year(f"y{i}", "qyear", title=f"곡{i}") for i in range(4)] + [year("y9", "qyear", title="곡9")]
    pool += [song(f"h{i}", f"qh{i}", f"가수{i} - {t}") for i, t in enumerate(HANGUL_SONGS)]
    pool += [song("same", "qyear", "가수 - 같은 퀴즈 노래")]  # 같은 퀴즈의 노래는 다른 항목에 못 들어간다
    plan = pick_pack(pool, PromoState(next_a=5, used=used), TODAY, set(), set(), [], None)
    item = plan.a[0]
    assert item.format == "year"
    assert {q["quiz_id"] for q in item.questions} == {"qyear"}
    assert len({q["question_id"] for q in item.questions}) == 3
    assert "y9" not in {q["question_id"] for q in item.questions}  # 60일 규칙은 문제마다 그대로
    others = [q for i in plan.a[1:] for q in i.questions] + list(plan.b) + (plan.cm.questions if plan.cm else [])
    assert "qyear" not in {q["quiz_id"] for q in others}  # 묶음의 다른 항목은 그 퀴즈를 쓰지 않는다


def test_non_year_formats_never_take_two_questions_from_one_quiz():
    pool = [song(f"h{i}", "oneQuiz", f"가수{i} - {t}") for i, t in enumerate(HANGUL_SONGS)]
    pool += [song(f"e{i}", "oneQuizE", f"{a} - {t}") for i, (a, t) in enumerate(EMOJI_SONGS)]
    pool += [photo(f"p{i}", "onePhotoQuiz") for i in range(6)]
    for next_a in range(6):
        plan = pick_pack(pool, PromoState(next_a=next_a), TODAY, set(), set(), TABLE, None)
        assert plan.a == [], (next_a, plan.a)


def test_chosung_format_excludes_songs_without_hangul_title():
    pool = [song("x1", "qx1", "BTS - Dynamite"), song("x2", "qx2", "가수 - Love 1"),
            song("x3", "qx3", "정답에 대시가 없는 노래"), song("x4", "qx4", "가수 - 아주 NICE"),
            song("x5", "qx5", "가수 - You Are My Everything l 태양의 후예 OST"),
            song("k1", "qk1", "가 - 벚꽃 엔딩"), song("k2", "qk2", "나 - 좋은 날"), song("k3", "qk3", "다 - 봄날 (Spring Day)")]
    plan = pick_pack(pool, PromoState(next_a=3), TODAY, set(), set(), [], None)
    chos = [i for i in plan.a if i.format == "chosung"]
    assert len(chos) == 1
    assert sorted(q["question_id"] for q in chos[0].questions) == ["k1", "k2", "k3"]
    prompts = {q["question_id"]: q["prompt"] for q in chos[0].questions}
    assert prompts["k1"] == "ㅂㄲ ㅇㄷ"
    assert prompts["k3"] == "ㅂㄴ"  # 괄호 속 영어 제목은 정답을 드러내므로 뺀다
    assert all(q["prompt"].strip() for q in chos[0].questions)


def test_year_prompt_uses_the_question_options():
    pool = [year("y0", "q0", artist="소녀시대", title="Gee", opts=("2010", "2009", "2007", "2012")),
            year("y1", "q1", title="A"), year("y2", "q2", title="B"),
            year("bad1", "q3", opts=("2009", "2010", "2011")),  # 보기가 4개가 아님
            {**year("bad2", "q4"), "explanation": "발매 연도는 2009년입니다."}]  # 해설을 읽을 수 없음
    plan = pick_pack(pool, PromoState(next_a=5), TODAY, set(), set(), [], None)
    item = plan.a[0]
    assert item.format == "year"
    by = {q["question_id"]: q for q in item.questions}
    assert set(by) == {"y0", "y1", "y2"}
    assert by["y0"]["prompt"] == ["2010", "2009", "2007", "2012"]
    assert (by["y0"]["artist"], by["y0"]["title"]) == ("소녀시대", "Gee")


def test_b_prefers_todays_p5_quiz_then_emoji_table():
    pool = [song("pop", "qpop", "가 - 벚꽃 엔딩", play=999), song("emo", "qemo", "트와이스 - Fancy", play=1),
            song("p5", "qp5", "나 - 좋은 날", play=0), song("p5b", "qp5", "다 - 밤편지", play=0)]
    plan = pick_pack(pool, PromoState(), TODAY, set(), set(), TABLE, "qp5")
    assert [q["question_id"] for q in plan.b][0] in {"p5", "p5b"}
    assert plan.b[1]["question_id"] == "emo"  # 같은 퀴즈는 한 번만, 다음은 이모지 표
    assert (plan.b[1]["artist"], plan.b[1]["title"]) == ("트와이스", "Fancy")
    plan2 = pick_pack(pool, PromoState(), TODAY, set(), set(), [], None)
    assert [q["question_id"] for q in plan2.b][0] == "pop"  # 그다음은 play_count


def test_cm_alternates_and_anime_falls_back_to_photo():
    assert CM_REFS == ("cm_kpop", "cm_anime")
    # A(초성 3 + 사진 3)와 B(2곡)가 먼저 가져가도 커뮤니티 몫이 남는 크기
    pool = [song(f"s{i}", f"qs{i}", f"가{i} - {t}") for i, t in enumerate(HANGUL_SONGS)]
    pool += [photo(f"p{i}", f"qp{i}") for i in range(6)]
    kp = pick_pack(pool, PromoState(next_a=3, next_cm=0), TODAY, set(), set(), [], None)
    assert kp.cm.ref == "cm_kpop" and kp.next_cm == 1
    assert all(q["kind"] == "song" and q["prompt"] for q in kp.cm.questions)
    an = pick_pack(pool, PromoState(next_a=3, next_cm=1), TODAY, set(), set(), [], None)
    assert an.cm.ref == "cm_anime" and an.next_cm == 2
    assert [q["kind"] for q in an.cm.questions] == ["photo"] * 3
    pool += [text_q(f"t{i}", f"qt{i}") for i in range(3)]
    an2 = pick_pack(pool, PromoState(next_a=3, next_cm=1), TODAY, set(), set(), [], None)
    assert {q["question_id"] for q in an2.cm.questions} == {"t0", "t1", "t2"}
    assert all(q["prompt"] == "루피가 나오는 작품은?" for q in an2.cm.questions)


def test_pick_pack_does_not_change_state_or_pool():
    pool = big_pool()
    before = json.dumps(pool, ensure_ascii=False, sort_keys=True)
    st = PromoState(next_a=1, next_cm=1)
    pick_pack(pool, st, TODAY, set(), set(), TABLE, None)
    assert st == PromoState(next_a=1, next_cm=1)
    assert json.dumps(pool, ensure_ascii=False, sort_keys=True) == before


def test_empty_pool_notes_every_shortage():
    plan = pick_pack([], PromoState(), TODAY, set(), set(), TABLE, None)
    assert plan.a == [] and plan.b == [] and plan.cm is None
    assert plan.short


# --- content files ---------------------------------------------------------

BAD_CODEPOINTS = {0x200D, 0xFE0F, 0x20E3} | set(range(0x1F3FB, 0x1F400)) | set(range(0x1F1E6, 0x1F200))


def test_emoji_table_and_deny_list_are_well_formed():
    table = load_emoji_table(CONTENT / "emoji_songs.json")
    assert 140 <= len(table) <= 170
    keys = set()
    for row in table:
        assert set(row) == {"artist", "title", "emoji"}
        e = row["emoji"]
        assert 2 <= len(e) <= 5, row
        assert not any(ord(c) in BAD_CODEPOINTS or ord(c) < 0x2000 for c in e), row
        assert norm(row["title"]) not in norm(e)
        keys.add((norm(row["artist"]), norm(row["title"])))
    assert len(keys) == len(table)
    emojis = [row["emoji"] for row in table]
    assert len(set(emojis)) == len(emojis)  # 같은 문제에 정답이 둘이면 안 된다
    for i, x in enumerate(emojis):  # 거의 같은 것도 안 된다(이모지 2개 이상 겹침)
        for y in emojis[i + 1:]:
            assert len(set(x) & set(y)) < 2, (x, y)
    deny = load_deny(CONTENT / "deny_artists.json")
    assert deny and all(isinstance(d, str) and d.strip() for d in deny)
    assert not {k[0] for k in keys} & {norm(d) for d in deny}


def test_cm_fallback_flag_only_when_anime_titles_run_short():
    pool = [song(f"s{i}", f"qs{i}", f"가{i} - {t}") for i, t in enumerate(HANGUL_SONGS)]
    pool += [photo(f"p{i}", f"qp{i}") for i in range(6)]
    kp = pick_pack(pool, PromoState(next_a=3, next_cm=0), TODAY, set(), set(), [], None)
    assert kp.cm.fallback is False
    an = pick_pack(pool, PromoState(next_a=3, next_cm=1), TODAY, set(), set(), [], None)
    assert an.cm.fallback is True
    pool += [text_q(f"t{i}", f"qt{i}") for i in range(3)]
    an2 = pick_pack(pool, PromoState(next_a=3, next_cm=1), TODAY, set(), set(), [], None)
    assert an2.cm.fallback is False


def test_old_next_a_values_still_work():
    for next_a in range(6):
        plan = pick_pack(big_pool(), PromoState(next_a=next_a), TODAY, set(), set(), TABLE, None)
        assert len(plan.a) == 2, next_a


def test_day_is_one_photo_one_text():
    pool = big_pool() + [photo(f"px{i}", f"qpx{i}") for i in range(8)] + \
        [year(f"yx{i}", f"qyx{i}", title=f"곡x{i}") for i in range(6)]
    for next_a in (0, 2, 4):
        plan = pick_pack(pool, PromoState(next_a=next_a), TODAY, set(), set(), TABLE, None)
        kinds = sorted(i.format in PHOTO_FORMATS for i in plan.a)
        assert kinds == [False, True], (next_a, [i.format for i in plan.a])


def test_every_format_has_copy():
    from alias_pipeline.promo.copy import a_copy
    for fmt in A_FORMATS:
        c = a_copy(fmt, TODAY)
        assert c["title"] and "{url}" in c["comment"]
