import json
from datetime import date, timedelta
from pathlib import Path

from alias_pipeline.promo.chosung import chosung
from alias_pipeline.promo.pick import (
    A_FORMATS, CM_REFS, PHOTO_FORMATS, REUSE_DAYS, PackPlan, eligible, load_deny, load_emoji_table, pick_pack,
)
from alias_pipeline.promo.topics import CELEB, TOPIC_FORMATS, topic_of
from alias_pipeline.promo.state import PromoState, load_state, save_state
from alias_pipeline.text import norm

TODAY = date(2026, 12, 17)
CONTENT = Path(__file__).resolve().parents[2] / "content" / "promo"


def song(qid, quiz, answer, play=1, title="노래 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": None,
            "play_count": play, "answer": answer, "question_text": None, "explanation": None,
            "video_id": "abcdefghijk", "options": None, "kind": "song"}


def year(qid, quiz, artist="소녀시대", title="Gee", y="2009", opts=("2007", "2009", "2010", "2012"),
         quiz_title="K-POP 발매 연도 맞추기"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": quiz_title, "reveal_mode": None,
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

EVEN = date(2026, 12, 18)   # ordinal 짝수: A1 연예인 사진, A2 = 주기 0번 칸(연예인 → K-POP 노래)
KPOP = "K-POP 히트곡 퀴즈"


def pic(qid, quiz, title, text="이 사진 속 K-POP 멤버는 누구일까요?"):
    return {**photo(qid, quiz, title), "question_text": text, "answer": f"정답{qid}"}


def themed_pool():
    """주제마다 넉넉히: 연예인 사진(퀴즈 3개), K-POP 노래·연도, 음식·명소·동물 사진, 주제 없는 노래(B 몫)."""
    pool = [pic(f"ci{i}", "qc_idol", "남자 아이돌 얼굴 블러 퀴즈") for i in range(4)]
    pool += [pic(f"cg{i}", "qc_group", "K-POP 그룹 사진 블러 퀴즈") for i in range(2)]
    pool += [pic(f"cp{i}", "qc_player", "축구 스타 얼굴 블러 퀴즈") for i in range(2)]
    pool += [song(f"k{i}", f"qk{i // 4}", f"가수{i} - {t}", title=KPOP) for i, t in enumerate(HANGUL_SONGS)]
    pool += [song(f"e{i}", "qke", f"{a} - {t}", title="4세대 걸그룹 노래 맞추기") for i, (a, t) in enumerate(EMOJI_SONGS)]
    pool += [year(f"y{i}", "qky", title=f"곡{i}") for i in range(4)]
    pool += [pic(f"f{i}", "qf", "한국 음식 사진 줌 인 퀴즈", "이 음식의 이름은?") for i in range(4)]
    pool += [pic(f"pl{i}", "qpl", "한국 명소 모자이크 퀴즈", "이곳은 어디일까요?") for i in range(4)]
    pool += [pic(f"an{i}", "qan", "동물 사진 모자이크 퀴즈", "이 동물의 이름은?") for i in range(4)]
    pool += [pic(f"ar{i}", "qar", "명화 일부 가리기 퀴즈", "이 작품의 제목은?") for i in range(4)]
    pool += [song(f"b{i}", f"qb{i}", f"비{i} - {t}", play=50) for i, t in enumerate(HANGUL_SONGS)]
    return pool


def days(n, start=EVEN):
    return [start + timedelta(days=i) for i in range(n)]


def test_each_a_video_has_one_topic_and_an_allowed_format():
    assert A_FORMATS == ("silhouette", "emoji", "neon", "chosung", "mosaic", "year")
    assert PHOTO_FORMATS == ("silhouette", "neon", "mosaic")
    for d in days(12):
        plan = pick_pack(themed_pool(), PromoState(), d, set(), set(), TABLE, None)
        assert len(plan.a) == 2, d
        assert plan.a[0].topic != plan.a[1].topic
        for it in plan.a:
            assert len(it.questions) == 3
            assert {topic_of(q) for q in it.questions} == {it.topic}, (d, it.topic)
            assert it.format in TOPIC_FORMATS[it.topic], (d, it.topic, it.format)


def test_a1_is_always_celebrity_and_celeb_photos_at_most_three_a_day():
    seen_a1 = set()
    for d in days(12):
        plan = pick_pack(themed_pool(), PromoState(), d, set(), set(), TABLE, None)
        assert plan.a[0].topic in CELEB
        seen_a1.add(plan.a[0].topic)
        celeb_photos = [q for it in plan.a for q in it.questions if topic_of(q) == "celeb_photo"]
        assert len(celeb_photos) <= 3
    assert seen_a1 == set(CELEB)   # 날마다 번갈아


def test_a2_follows_the_six_day_cycle():
    topics = [pick_pack(themed_pool(), PromoState(), d, set(), set(), TABLE, None).a[1].topic for d in days(6)]
    # 연예인 칸(0·2·4)은 늘 짝수 날: A1 이 연예인 사진이라 A2 는 K-POP 노래
    assert topics[0] == topics[2] == topics[4] == "kpop_song"
    assert topics[1] == "food_photo" and topics[3] == "place_photo"
    assert topics[5] in ("anime_photo", "animal_photo")


def test_prefers_three_from_the_quiz_with_most_questions():
    plan = pick_pack(themed_pool(), PromoState(), EVEN, set(), set(), TABLE, None)
    a1 = plan.a[0]
    assert a1.topic == "celeb_photo"
    assert {q["quiz_id"] for q in a1.questions} == {"qc_idol"}
    # 한 퀴즈로 모자라면 같은 주제의 다른 퀴즈로 채우고, 링크용 첫 문제는 가장 많이 나온 퀴즈
    used = {f"ci{i}": EVEN.isoformat() for i in range(3)}
    plan2 = pick_pack(themed_pool(), PromoState(used=used), EVEN, set(), set(), TABLE, None)
    qz = [q["quiz_id"] for q in plan2.a[0].questions]
    assert plan2.a[0].topic == "celeb_photo" and len(qz) == 3
    assert qz.count(qz[0]) == 2 and qz[0] in ("qc_group", "qc_player")


def test_topic_and_format_depend_only_on_the_date():
    for d in days(6):
        p1 = pick_pack(themed_pool(), PromoState(next_a=0), d, set(), set(), TABLE, None)
        p2 = pick_pack(themed_pool(), PromoState(next_a=12345, next_cm=0), d, set(), set(), TABLE, None)
        assert [(i.topic, i.format) for i in p1.a] == [(i.topic, i.format) for i in p2.a]


def test_formats_vary_inside_a_topic_across_days():
    celeb_days = [EVEN + timedelta(days=2 * i) for i in range(3)]
    fmts = {pick_pack(themed_pool(), PromoState(), d, set(), set(), TABLE, None).a[0].format for d in celeb_days}
    assert fmts == {"silhouette", "neon", "mosaic"}   # 연예인 사진 날(이틀에 한 번)마다 형식이 바뀐다
    for d in days(36):
        for it in pick_pack(themed_pool(), PromoState(), d, set(), set(), TABLE, None).a:
            if it.topic in ("place_photo", "food_photo", "art_photo"):
                assert it.format != "neon"


def test_a1_falls_back_to_other_celeb_and_notes_it():
    pool = [q for q in themed_pool() if topic_of(q) != "celeb_photo"]
    plan = pick_pack(pool, PromoState(), EVEN, set(), set(), TABLE, None)
    assert [i.topic for i in plan.a] == ["kpop_song", "food_photo"]
    assert "A1 주제 연예인 사진: 문제가 모자라 K-POP 노래로 대신" in plan.notes
    # A2 연예인 칸은 A1 이 안 쓴 연예인 사진 → 없어서 주기의 다음 칸(음식)
    assert "A2 주제 연예인 사진: 문제가 모자라 음식으로 대신" in plan.notes


def test_a2_falls_back_to_next_cycle_topic():
    d = EVEN + timedelta(days=1)   # A1 K-POP 노래, A2 음식 칸
    pool = [q for q in themed_pool() if topic_of(q) != "food_photo"]
    plan = pick_pack(pool, PromoState(), d, set(), set(), TABLE, None)
    assert [i.topic for i in plan.a] == ["kpop_song", "celeb_photo"]
    assert plan.notes == ["A2 주제 음식: 문제가 모자라 연예인 사진으로 대신"]


def test_no_topic_can_fill_is_a_shortage_not_an_error():
    pool = [song(f"b{i}", f"qb{i}", f"비{i} - {t}") for i, t in enumerate(HANGUL_SONGS)]
    plan = pick_pack(pool, PromoState(), EVEN, set(), set(), TABLE, None)
    assert plan.a == []
    assert any("A1" in s for s in plan.short) and any("A2" in s for s in plan.short)
    assert plan.b   # 주제 없는 노래는 B 몫으로 그대로 남는다


def test_used_questions_and_reserved_quiz_stay_out_of_a():
    used = {f"ci{i}": (EVEN - timedelta(days=10)).isoformat() for i in range(4)}
    plan = pick_pack(themed_pool(), PromoState(used=used), EVEN, set(), set(), TABLE, "qc_group")
    qids = {q["question_id"] for it in plan.a for q in it.questions}
    assert not qids & set(used)
    assert "qc_group" not in {q["quiz_id"] for it in plan.a for q in it.questions}


def test_year_format_only_with_year_questions():
    pool = [year(f"y{i}", "qky", title=f"곡{i}") for i in range(4)]
    for d in days(4):
        plan = pick_pack(pool, PromoState(), d, set(), set(), TABLE, None)
        assert [(i.topic, i.format) for i in plan.a] == [("kpop_song", "year")]


def test_chosung_format_excludes_songs_without_hangul_title():
    pool = [song("x1", "qx", "BTS - Dynamite", title=KPOP), song("x2", "qx", "가수 - Love 1", title=KPOP),
            song("x3", "qx", "정답에 대시가 없는 노래", title=KPOP), song("x4", "qx", "가수 - 아주 NICE", title=KPOP),
            song("x5", "qx", "가수 - You Are My Everything l 태양의 후예 OST", title=KPOP),
            song("k1", "qk", "가 - 벚꽃 엔딩", title=KPOP), song("k2", "qk", "나 - 좋은 날", title=KPOP),
            song("k3", "qk", "다 - 봄날 (Spring Day)", title=KPOP)]
    plan = pick_pack(pool, PromoState(), EVEN, set(), set(), [], None)
    chos = [i for i in plan.a if i.format == "chosung"]
    assert len(chos) == 1
    assert sorted(q["question_id"] for q in chos[0].questions) == ["k1", "k2", "k3"]
    prompts = {q["question_id"]: q["prompt"] for q in chos[0].questions}
    assert prompts["k1"] == "ㅂㄲ ㅇㄷ"
    assert prompts["k3"] == "ㅂㄴ"  # 괄호 속 영어 제목은 정답을 드러내므로 뺀다


def test_photo_prompt_keeps_quiz_text_or_uses_topic_text():
    pool = [{**pic(f"f{i}", "qf", "한국 음식 사진 줌 인 퀴즈"), "question_text": None} for i in range(3)]
    pool += [pic(f"ci{i}", "qc", "남자 아이돌 얼굴 블러 퀴즈") for i in range(3)]
    plan = pick_pack(pool, PromoState(), EVEN, set(), set(), TABLE, None)
    by = {it.topic: it for it in plan.a}
    assert all(q["prompt"] == "이 사진 속 K-POP 멤버는 누구일까요?" for q in by["celeb_photo"].questions)
    assert all(q["prompt"] == "이 음식의 이름은 무엇일까요?" for q in by["food_photo"].questions)


def test_odd_next_a_values_in_old_state_do_not_crash():
    for next_a in (-3, 0, 5, 10**9):
        plan = pick_pack(themed_pool(), PromoState(next_a=next_a), EVEN, set(), set(), TABLE, None)
        assert len(plan.a) == 2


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






def test_every_format_has_copy():
    from alias_pipeline.promo.copy import a_copy
    for fmt in A_FORMATS:
        c = a_copy(fmt, TODAY)
        assert c["title"] and "{url}" in c["comment"]


def test_same_theme_on_next_day_uses_least_recently_used_quiz():
    names = HANGUL_SONGS + ["가시", "거짓말", "눈의 꽃", "사랑했지만"]
    pool = [song(f"a{i}", "qa", f"가{i} - {t}", title=KPOP) for i, t in enumerate(names[:8])]
    pool += [song(f"b{i}", "qb", f"나{i} - {t}", title=KPOP) for i, t in enumerate(names[8:])]
    day1 = EVEN + timedelta(days=1)
    p1 = pick_pack(pool, PromoState(), day1, set(), set(), [], None)
    k1 = next(it for it in p1.a if it.topic == "kpop_song")
    q1 = {q["quiz_id"] for q in k1.questions}
    assert len(q1) == 1
    used = {q["question_id"]: day1.isoformat() for it in p1.a for q in it.questions}
    p2 = pick_pack(pool, PromoState(used=used), day1 + timedelta(days=1), set(), set(), [], None)
    k2 = next(it for it in p2.a if it.topic == "kpop_song")
    q2 = {q["quiz_id"] for q in k2.questions}
    assert len(q2) == 1 and q2 != q1   # 3문제 이상 남은 퀴즈가 둘이면 덜 최근에 쓴 퀴즈
