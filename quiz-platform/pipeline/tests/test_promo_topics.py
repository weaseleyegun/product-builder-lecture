from datetime import date, timedelta

from alias_pipeline.promo.topics import (
    TOPIC_FORMATS, TOPICS, a1_topics, a2_topics, format_order, ro, subject_of, topic_of,
)


def q(kind, title):
    return {"kind": kind, "quiz_title": title}


# 2026-12-18 의 ordinal 은 짝수(celeb_photo 날), 12-19 는 홀수(kpop_song 날)
EVEN = date(2026, 12, 18)


def test_topic_of_uses_kind_and_title_keywords():
    assert topic_of(q("photo", "남자 아이돌 얼굴 블러 퀴즈")) == "celeb_photo"
    assert topic_of(q("photo", "K-POP 그룹 사진 블러 퀴즈")) == "celeb_photo"
    assert topic_of(q("photo", "축구 스타 얼굴 블러 퀴즈")) == "celeb_photo"
    assert topic_of(q("song", "4세대 걸그룹 노래 맞추기")) == "kpop_song"
    assert topic_of(q("song", "HYBE 레이블 대표곡 맞추기")) == "kpop_song"
    assert topic_of(q("year", "K-POP 발매 연도 맞추기")) == "kpop_song"
    assert topic_of(q("photo", "한국 음식 사진 줌 인 퀴즈")) == "food_photo"
    assert topic_of(q("photo", "세계 음식 사진 줌 인 퀴즈 — 무슨 요리?")) == "food_photo"
    assert topic_of(q("photo", "한국 명소 모자이크 퀴즈")) == "place_photo"
    assert topic_of(q("photo", "애니 캐릭터 모자이크 퀴즈")) == "anime_photo"
    assert topic_of(q("photo", "동물 사진 모자이크 퀴즈")) == "animal_photo"
    assert topic_of(q("photo", "명화 일부 가리기 퀴즈")) == "art_photo"


def test_topic_of_leaves_everything_else_out():
    assert topic_of(q("song", "올드팝 명곡 퀴즈")) is None
    assert topic_of(q("song", "한국 음식 노래")) is None          # 음식은 사진 주제만
    assert topic_of(q("photo", "2010년대 K-POP 히트곡")) == "celeb_photo"
    assert topic_of(q("other", "K-POP 멤버 이름 퀴즈")) is None    # 글 문제는 A 영상에 쓰지 않는다
    assert topic_of(q("year", "팝송 발매 연도 맞추기")) is None
    assert topic_of({"kind": "photo"}) is None


def test_formats_per_topic_never_neon_for_place_food_art():
    assert TOPIC_FORMATS["celeb_photo"] == ("silhouette", "neon", "mosaic")
    assert TOPIC_FORMATS["place_photo"] == ("silhouette", "mosaic")
    assert TOPIC_FORMATS["food_photo"] == ("mosaic",) == TOPIC_FORMATS["art_photo"]
    assert TOPIC_FORMATS["kpop_song"] == ("emoji", "chosung", "year")
    assert set(TOPIC_FORMATS) == set(TOPICS)


def test_a1_is_always_celebrity_and_alternates_by_day():
    assert a1_topics(EVEN)[:2] == ["celeb_photo", "kpop_song"]
    assert a1_topics(EVEN + timedelta(days=1))[:2] == ["kpop_song", "celeb_photo"]
    assert sorted(a1_topics(EVEN)) == sorted(TOPICS)  # 그다음은 다른 주제 전부


def test_a2_cycle_and_celeb_uses_the_sub_theme_a1_did_not_use():
    days = [EVEN + timedelta(days=i) for i in range(12)]
    firsts = []
    for d in days:
        a1 = a1_topics(d)[0]
        firsts.append(a2_topics(d, a1)[0])
    # 6일 주기: 연예인, 음식, 연예인, 명소, 연예인, 애니/동물(번갈아)
    assert firsts[1] == "food_photo" and firsts[3] == "place_photo"
    assert {firsts[5], firsts[11]} == {"anime_photo", "animal_photo"}
    for i in (0, 2, 4, 6, 8, 10):
        assert firsts[i] in ("celeb_photo", "kpop_song")
        assert firsts[i] != a1_topics(days[i])[0]
    # A1 이 대신 다른 연예인 주제를 썼으면 A2 는 나머지 하나
    assert a2_topics(EVEN, "kpop_song")[0] == "celeb_photo"


def test_a2_fallback_follows_the_cycle_and_skips_a1_topic():
    d = EVEN + timedelta(days=1)   # A2 = 음식 날
    order = a2_topics(d, "kpop_song")
    assert order[0] == "food_photo"
    assert order[1] == "celeb_photo"      # 다음 칸 = 연예인(A1 이 쓰지 않은 쪽)
    assert order[2] == "place_photo"
    assert "kpop_song" not in order
    assert len(order) == len(set(order))


def test_format_rotates_by_turn_so_each_topic_varies():
    # A1 celeb_photo 는 이틀에 한 번: 그 날들마다 형식이 달라진다
    days = [EVEN + timedelta(days=2 * i) for i in range(3)]
    assert {format_order("celeb_photo", d)[0] for d in days} == set(TOPIC_FORMATS["celeb_photo"])
    # 명소는 6일에 한 번(같은 칸): 그래도 실루엣·모자이크가 번갈아 나온다
    place_days = [d for d in (EVEN + timedelta(days=i) for i in range(12))
                  if a2_topics(d, a1_topics(d)[0])[0] == "place_photo"]
    assert {format_order("place_photo", d)[0] for d in place_days} == {"silhouette", "mosaic"}
    animal_days = [d for d in (EVEN + timedelta(days=i) for i in range(36))
                   if a2_topics(d, a1_topics(d)[0])[0] == "animal_photo"]
    assert {format_order("animal_photo", d)[0] for d in animal_days} == set(TOPIC_FORMATS["animal_photo"])
    assert sorted(format_order("kpop_song", EVEN)) == sorted(TOPIC_FORMATS["kpop_song"])


def test_subject_of_celeb_depends_on_every_question():
    def qs(*titles):
        return [{"quiz_title": t} for t in titles]
    assert subject_of("celeb_photo", qs("남자 아이돌 얼굴 블러", "여자 아이돌 얼굴 블러", "남자 아이돌 얼굴 블러")) == "idol"
    assert subject_of("celeb_photo", qs(*["축구 스타 얼굴 블러"] * 3)) == "player"
    assert subject_of("celeb_photo", qs(*["K-POP 그룹 사진 블러 퀴즈"] * 3)) == "group"
    assert subject_of("celeb_photo", qs("축구 스타 얼굴", "남자 아이돌 얼굴", "축구 스타 얼굴")) == "star"
    assert subject_of("kpop_song", qs("x")) == "kpop"
    assert subject_of("food_photo", []) == "food"
    assert subject_of("place_photo", []) == "place"
    assert subject_of(None, qs("x")) is None


def test_ro_particle():
    assert ro("명소") == "명소로"
    assert ro("음식") == "음식으로"
    assert ro("동물") == "동물로"      # ㄹ 받침은 '로'
    assert ro("K-POP 노래") == "K-POP 노래로"
    assert ro("연예인 사진") == "연예인 사진으로"
