"""연예인 사진 퀴즈 자동 생성: 위키데이터 인물 → 커먼즈 사진 검사 → 초안 → 바로 공개. 네트워크·DB·업로드는 모두 가짜."""
import io
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from alias_pipeline.generate import celeb
from alias_pipeline.generate import run as gen_run
from alias_pipeline.generate.celeb import (CELEB, TOPICS, clean_label, explanation, license_ok, make_description,
                                          make_title, next_number, one_main_person, parse_people, pick_wrongs,
                                          run_celeb, topic_order)
from alias_pipeline.generate.state import GenEntry, GenState, load_config, load_state, publish_on, save_state

NOW = datetime(2026, 12, 18, 5, 0, 0)
TODAY = NOW.date()
MALE, FEMALE, FOOT = TOPICS


def ent(q):
    return {"value": f"http://www.wikidata.org/entity/{q}"}


def row(qid, ko, links, dob="1995-01-01T00:00:00Z", img=None, group=None, gko=None, glinks=None, dod=None, ps=None,
        ps_lang=None, gend=None, pkw=None, gkw=None):
    r = {"p": ent(qid), "links": {"value": str(links)}, "img": {"value": f"http://commons.wikimedia.org/wiki/Special:FilePath/{img or qid + '%20photo.jpg'}"}}
    if dob:
        r["dob"] = {"value": dob}
    if ko is not None:
        r["pko"] = {"value": ko}
    if dod:
        r["dod"] = {"value": dod}
    if ps:
        r["ps"] = {"value": ps, **({"xml:lang": ps_lang} if ps_lang else {})}
    if gend:
        r["gend"] = {"value": gend}
    if pkw:
        r["pkw"] = {"value": pkw}
    if gkw:
        r["gkw"] = {"value": gkw}
    if group:
        r["g"] = ent(group)
        r["glinks"] = {"value": str(glinks)}
        if gko is not None:
            r["gko"] = {"value": gko}
    return r


# --- 순수 함수 -------------------------------------------------------------------

def test_clean_label_strips_disambiguation():
    assert clean_label("진 (가수)") == "진"
    assert clean_label(" 카리나 ") == "카리나"
    assert clean_label("f(x)") == "f(x)"          # 그룹 이름 안의 괄호는 남긴다
    assert clean_label("f(x) (그룹)") == "f(x)"


def test_parse_people_groups_rows_and_applies_rules():
    rows = [
        row("Q1", "카이 (가수)", 60, group="G1", gko="엑소", glinks=90),
        row("Q1", "카이 (가수)", 60, group="G2", gko="슈퍼엠", glinks=40),        # 여러 그룹이면 사이트링크가 많은 그룹
        row("Q2", "태민", 80, group="G3", gko="샤이니", glinks=85),
        row("Q3", "어린이", 90, dob="2010-01-01T00:00:00Z", group="G3", gko="샤이니", glinks=70),   # 19살 미만
        row("Q4", "생일없음", 90, dob=None, group="G3", gko="샤이니", glinks=70),
        row("Q5", None, 90, group="G3", gko="샤이니", glinks=70),               # 한국어 이름 없음
        row("Q6", "그룹이름없음", 90, group="G9", gko=None, glinks=99),
        row("Q7", "적은링크", 24, group="G3", gko="샤이니", glinks=70),
    ]
    people = parse_people(rows, MALE, TODAY)
    assert [p.qid for p in people] == ["Q2", "Q1"]   # 사이트링크 내림차순
    assert people[1].answer == "엑소 카이"
    assert people[0].answer == "샤이니 태민"
    assert people[1].image == "Q1 photo.jpg"


def test_parse_people_excludes_deceased():
    rows = [row("Q1", "종현", 50, group="G1", gko="샤이니", glinks=90, dod="2017-12-18T00:00:00Z"),
            row("Q2", "태민", 49, group="G1", gko="샤이니", glinks=90)]
    assert [p.qid for p in parse_people(rows, MALE, TODAY)] == ["Q2"]
    assert parse_people([row("Q3", "유상철", 60, dod="2021-06-07T00:00:00Z")], FOOT, TODAY) == []


def test_parse_people_prefers_korean_stage_name():
    rows = [row("Q1", "김남준", 57, group="G1", gko="방탄소년단", glinks=200, ps="RM"),            # 로마자 예명은 안 씀
            row("Q2", "유지민", 50, group="G2", gko="에스파", glinks=100, ps="카리나", ps_lang="ko"),
            row("Q3", "본명", 40, group="G2", gko="에스파", glinks=100, ps="윈터")]                 # 언어 없음이어도 한글이면 씀
    got = {p.qid: p.answer for p in parse_people(rows, FEMALE, TODAY)}
    assert got == {"Q1": "방탄소년단 김남준", "Q2": "에스파 카리나", "Q3": "에스파 윈터"}


def test_parse_people_uses_korean_wikipedia_titles():
    # 실제 사례: RM 의 위키데이터 한국어 이름은 본명 '김남준', 한국어 위키백과 문서 제목은 'RM (음악가)'
    rows = [row("Q20514446", "김남준", 57, group="Q13580495", gko="방탄소년단", glinks=200, ps="RM",
                pkw="RM (음악가)", gkw="방탄소년단"),
            row("Q2", "카이 (가수)", 40, group="G2", gko="EXO", glinks=90, gkw="엑소 (음악 그룹)"),   # 그룹도 위키백과 제목
            row("Q3", "라벨만", 30, group="G2", gko="EXO", glinks=90)]                              # 문서 없으면 한국어 이름
    got = {p.qid: p.answer for p in parse_people(rows, MALE, TODAY)}
    assert got == {"Q20514446": "방탄소년단 RM", "Q2": "엑소 카이", "Q3": "엑소 라벨만"}
    assert "schema:about" in celeb.sparql(MALE) and "ko.wikipedia.org" in celeb.sparql(FOOT)


def test_parse_people_soloist_gets_name_only_and_ended_groups_are_ignored():
    rows = [row("Q1", "보아", 56, group="G1", gko="GOT the Beat", glinks=30),           # 본인 링크 ≥ 그룹 링크 → 이름만
            row("Q2", "카이", 40, group="G2", gko="엑소", glinks=90),
            row("Q2", "카이", 40, group="G3", gko="엑소케이", glinks=95, gend="2014-01-01T00:00:00Z"),   # 끝난 그룹은 다른 그룹이 있으면 무시
            row("Q4", "멤버", 30, group="G4", gko="해체그룹", glinks=60, gend="2020-01-01T00:00:00Z")]   # 끝난 그룹뿐이면 그 그룹
    got = {p.qid: p.answer for p in parse_people(rows, MALE, TODAY)}
    assert got == {"Q1": "보아", "Q2": "엑소 카이", "Q4": "해체그룹 멤버"}


def test_parse_people_exactly_nineteen_years_is_allowed_and_football_has_no_group():
    born = TODAY.replace(year=TODAY.year - 19).isoformat() + "T00:00:00Z"
    later = (TODAY.replace(year=TODAY.year - 19) + timedelta(days=1)).isoformat() + "T00:00:00Z"
    people = parse_people([row("Q1", "손흥민", 100, dob=born), row("Q2", "어린선수", 100, dob=later)], FOOT, TODAY)
    assert [(p.qid, p.answer) for p in people] == [("Q1", "손흥민")]


def test_license_ok_follows_collect_images_rules():
    for ok in ["CC BY-SA 4.0", "CC BY 3.0", "CC0", "Public domain", "PDM", "cc-by-sa-3.0"]:
        assert license_ok(ok), ok
    for bad in ["CC BY-NC 2.0", "CC BY-ND 4.0", "CC BY-NC-SA 2.0", "All rights reserved", "", None, "GFDL"]:
        assert not license_ok(bad), bad


def test_pick_wrongs_three_distinct_others_without_containment():
    answers = ["에스파 카리나", "에스파 윈터", "아이브 안유진", "아이브 안유진 2", "블랙핑크 지수", "블랙핑크 제니"]
    for i, a in enumerate(answers):
        w = pick_wrongs(answers, i)
        assert len(w) == 3 and len(set(w)) == 3 and a not in w
        texts = [a] + w
        for x in texts:
            for y in texts:
                assert x == y or (x.replace(" ", "") not in y.replace(" ", "")), (x, y)


def test_explanation_format_and_length():
    meta = {"creator": "SBS Radio", "license": "CC BY 3.0", "file": "EXO Kai 카이.jpg",
            "page": "https://commons.wikimedia.org/wiki/File:EXO_Kai_%EC%B9%B4%EC%9D%B4.jpg"}
    assert explanation("엑소 카이", meta) == ("정답은 엑소 카이입니다. 이미지: SBS Radio, CC BY 3.0, commons (EXO Kai 카이.jpg) "
                                          "https://commons.wikimedia.org/wiki/File:EXO_Kai_%EC%B9%B4%EC%9D%B4.jpg")
    # 작성자 이름은 절대 자르지 않는다: 길면 파일 이름을 줄이거나 빼고, 그래도 넘으면 None
    long = explanation("엑소 카이", {**meta, "creator": "가" * 150, "file": "나" * 200})
    assert long is not None and len(long) <= 300 and long.endswith(meta["page"]) and "가" * 150 in long
    no_file = explanation("엑소 카이", {**meta, "creator": "가" * 180})
    assert no_file == f"정답은 엑소 카이입니다. 이미지: {'가' * 180}, CC BY 3.0, commons {meta['page']}"
    assert explanation("엑소 카이", {**meta, "creator": "가" * 250}) is None
    assert explanation("엑소 카이", {**meta, "page": "https://x/" + "a" * 290}) is None
    assert explanation("엑소 카이", {**meta, "creator": ""}) is None   # 작자 미상으로 내지 않는다


def _blob_mask(boxes, size=(200, 200)):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for b in boxes:
        d.ellipse(b, fill=255)
    return m


FIX = Path(__file__).parent / "fixtures" / "celeb_masks"


def _fixture(name):
    return Image.open(FIX / name).convert("L")


def test_photo_shape_rejects_real_bad_masks_and_keeps_good_ones():
    # 첫 시험 실행의 실제 누끼(1/4 크기로 저장): 정대세(두 선수가 겹침), 이정수(멀리서 찍은 전신)
    assert celeb.shape_problem(_fixture("football-07-jong-tae-se.png")) == "small_face"
    assert celeb.shape_problem(_fixture("football-05-lee-jung-soo.png")) == "small_face"
    for good in ("football-01-park-ji-sung.png", "football-06-hwang-in-beom.png", "male_idol-01-jung-kook.png",
                 "female_idol-01-lisa.png"):
        assert one_main_person(_fixture(good)), good


def test_head_width_rule_on_synthetic_masks():
    big = _blob_mask([(60, 10, 140, 90), (30, 80, 170, 200)])         # 큰 머리 + 몸
    assert one_main_person(big)
    far = _blob_mask([(95, 10, 105, 22), (85, 20, 115, 200)])          # 작은 머리 + 가는 전신
    assert not one_main_person(far)


def test_one_main_person():
    assert one_main_person(_blob_mask([(50, 20, 150, 190)]))
    assert one_main_person(_blob_mask([(50, 20, 150, 190), (2, 2, 6, 6)]))       # 작은 얼룩은 무시
    assert not one_main_person(_blob_mask([(5, 40, 90, 190), (110, 40, 195, 190)]))   # 두 사람
    assert not one_main_person(_blob_mask([(40, 20, 160, 190), (165, 100, 199, 199)]))   # 둘째 덩어리가 15% 이상
    assert not one_main_person(_blob_mask([]))


def test_title_number_and_mode():
    titles = ["남자 아이돌 얼굴 블러 퀴즈 — 흐릿한 사진 속 멤버는 누구?", "남자 아이돌 얼굴 모자이크 퀴즈 3탄 — 네모 조각 속 멤버는 누구?",
              "여자 아이돌 얼굴 블러 퀴즈 7탄 — x"]
    assert next_number(titles, MALE) == 4
    assert next_number(titles, FOOT) == 1
    assert next_number(["축구 스타 얼굴 블러 퀴즈 — 흐릿한 사진 속 선수는 누구?"], FOOT) == 2
    assert make_title(MALE, 2, "blur") == "남자 아이돌 얼굴 블러 퀴즈 2탄 — 흐릿한 사진 속 멤버는 누구?"
    assert make_title(FOOT, 3, "mosaic") == "축구 스타 얼굴 모자이크 퀴즈 3탄 — 네모 조각 속 선수는 누구?"
    assert make_title(FEMALE, 1, "blur") == "여자 아이돌 얼굴 블러 퀴즈 — 흐릿한 사진 속 멤버는 누구?"
    for t in TOPICS:
        for m in ("blur", "mosaic"):
            assert 8 <= len(make_title(t, 12, m)) <= 60
            assert celeb.quiz_type(make_title(t, 12, m)) == "people"


def _photos(n=10, group=True):
    return [{"answer": f"그룹{i % 3} 멤버{i}", "group": f"그룹{i % 3}" if group else None, "creator": f"작가{i}",
             "license": "CC BY-SA 4.0" if i % 2 else "CC BY 3.0"} for i in range(n)]


def test_description_is_in_range_true_and_varies_from_previous():
    prev: list[str] = []
    for n in range(2, 8):
        for t in TOPICS:
            mode = "blur" if n % 2 else "mosaic"
            d = make_description(t, n, mode, _photos(group=t.kind == "idol"), prev)
            assert 300 <= len(d) <= 1200, len(d)
            assert "위키미디어 공용" in d and "해설" in d
            assert all(celeb.jaccard3(celeb.normalize_text(d), celeb.normalize_text(p)) < 0.6 for p in prev)
            prev.append(d)


def test_topic_order_rotates_after_last_entry():
    st = GenState()
    assert [t.key for t in topic_order(st)] == ["male_idol", "female_idol", "football"]
    st.entries.append(GenEntry(quiz_id="a", kind=CELEB, title="t", created_at="2026-12-10T05:00:00", machine_ok=True, topic_key="male_idol"))
    st.entries.append(GenEntry(quiz_id="s", kind="song_quiz", title="t", created_at="2026-12-11T05:00:00", machine_ok=True))
    assert [t.key for t in topic_order(st)] == ["female_idol", "football", "male_idol"]
    st.entries.append(GenEntry(quiz_id="b", kind=CELEB, title="t", created_at="2026-12-12T05:00:00", machine_ok=True, topic_key="football"))
    assert [t.key for t in topic_order(st)] == ["male_idol", "female_idol", "football"]


def test_publish_switch_defaults_on_only_for_celeb():
    assert publish_on({}, CELEB) is True
    assert publish_on({"auto_publish": {"song_quiz": False}}, CELEB) is True
    assert publish_on({"auto_publish": {CELEB: False}}, CELEB) is False
    assert publish_on({}, "song_quiz") is False


# --- 실행(가짜 deps) ------------------------------------------------------------

# 사진 폭으로 가짜 누끼 결과를 정한다: 400 한 사람, 401 두 사람, 402 빈 마스크
ONE, TWO, EMPTY = 400, 401, 402


def jpeg(width=ONE, height=500, fmt="JPEG"):
    im = Image.new("RGB", (width, height), (200, 220, 240))
    ImageDraw.Draw(im).ellipse((120, 60, 280, 480), fill=(40, 30, 30))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


def fake_cut(name, pic):
    w, h = pic.size
    if w == EMPTY:
        return Image.new("L", pic.size, 0)
    if w == TWO:
        return _blob_mask([(10, 60, 180, 480), (220, 60, 390, 480)], pic.size)
    return _blob_mask([(120, 60, 280, 480)], pic.size)


def people_rows(prefix, n, group=True, links=200):
    out = []
    for i in range(n):
        q = f"Q{prefix}{i:02d}"
        if group:
            out.append(row(q, f"멤버{prefix}{i:02d}", links - i, group=f"G{i % 4}", gko=f"그룹{i % 4}", glinks=500))
        else:
            out.append(row(q, f"선수{prefix}{i:02d}", links - i))
    return out


class FakeCelebDeps:
    def __init__(self, tmp: Path, *, rows=None, photo=None, cutter=fake_cut, submit=None, targets=None, now=NOW,
                 statuses=None, valid=True):
        self.tmp = tmp
        # 주제별 SPARQL 결과: 기본은 모두 15명
        self.rows = rows or {"male_idol": people_rows(1, 15), "female_idol": people_rows(2, 15),
                             "football": people_rows(3, 15, group=False)}
        self.photo = photo or (lambda qid: {"license": "CC BY-SA 4.0", "mime": "image/jpeg", "width": ONE})
        self._cutter = cutter
        self.submit = submit or {"status": "created", "id": "quiz-celeb", "http": 201}
        self.targets = targets or {"songs": [], "videos": []}
        self._now = now
        self.statuses = statuses or {}
        self.valid = valid
        self.aliases: dict[str, list[str]] = {}
        self.no_credit: set[str] = set()
        self.calls: list[tuple[str, object]] = []
        self.fetched: list[str] = []
        self.last_draft = None

    def now(self):
        return self._now

    def scrub(self, text):
        return text

    def person_cutter(self):
        return self._cutter

    def targets_file(self):
        p = self.tmp / "targets.json"
        p.write_text(json.dumps(self.targets), encoding="utf-8")
        return p

    def get_json(self, url, params):
        self.fetched.append(url)
        if "query.wikidata.org" in url and "skos:altLabel" in params["query"]:
            return {"results": {"bindings": [{"p": ent(q), "a": {"value": a}} for q, al in self.aliases.items() for a in al
                                             if f"wd:{q}" in params["query"]]}}
        if "query.wikidata.org" in url:
            q = params["query"]
            key = "football" if "Q937857" in q else "male_idol" if "Q6581097" in q else "female_idol"
            assert "Q213665" in q or key == "football"
            return {"results": {"bindings": self.rows[key]}}
        if "commons.wikimedia.org" in url:
            name = params["titles"].removeprefix("File:")
            qid = name.split(" ")[0]
            p = self.photo(qid)
            return {"query": {"pages": {"1": {"title": params["titles"], "imageinfo": [{
                "thumburl": f"https://upload.wikimedia.org/thumb/{qid}/{p['width']}px-x.jpg",
                "url": f"https://upload.wikimedia.org/{qid}.jpg",
                "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{qid}_photo.jpg",
                "mime": p["mime"], "width": p["width"], "height": 500,
                "extmetadata": {"LicenseShortName": {"value": p["license"]}, "Artist": {"value": "" if qid in self.no_credit else f"<a href='x'>작가 {qid}</a>"}}}]}}}}
        raise AssertionError(url)

    def get_bytes(self, url):
        self.fetched.append(url)
        width = int(url.rsplit("/", 1)[1].split("px-")[0])
        return jpeg(width)

    def cmds(self, name):
        return [p for c, p in self.calls if c == name]

    def node(self, cmd, payload, out_dir):
        self.calls.append((cmd, payload))
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        if cmd == "validate":
            return {"ok": self.valid, "errors": [] if self.valid else ["bad"]}
        if cmd == "upload":
            for f in payload["files"]:
                assert Path(f).exists() and Path(f).stat().st_size <= 1024 * 1024
            return {"urls": [f"https://rdpdwtkhqizlcpeergrz.supabase.co/storage/v1/object/public/ugc-images/u/{i}.jpg"
                             for i in range(len(payload["files"]))]}
        if cmd == "submit":
            self.last_draft = payload["draft"]
            out = dict(self.submit.pop(0) if isinstance(self.submit, list) else self.submit)
            if out["status"] == "created" and payload["publish"]:
                out["published"] = True
            return out
        if cmd == "status":
            rows = []
            for i in payload:
                if i in self.statuses:
                    rows.append(self.statuses[i])
                else:
                    qs = [{"id": f"n{k}", "video_id": x["videoId"], "start_time": 0, "end_time": 15, "answer": x["answer"],
                           "options": x["options"]} for k, x in enumerate((self.last_draft or {}).get("questions") or [])]
                    rows.append({"id": i, "found": True, "status": "published", "hidden_reason": None, "questions": qs})
            return rows
        if cmd == "unpublish":
            return {"ok": True, "http": 200}
        raise AssertionError(cmd)


def crun(deps, tmp, **kw):
    return run_celeb(deps, runs_dir=tmp / "runs", run_id="gen-20261218-050000-celeb", **kw)


def gen_log(tmp):
    p = tmp / "runs" / "auto" / "gen_runs.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(celeb, "PAUSE_S", 0)


def test_run_builds_validates_uploads_and_publishes(tmp_path):
    d = FakeCelebDeps(tmp_path)
    s = crun(d, tmp_path)
    assert s.status == "succeeded", s
    assert s.kind == CELEB and s.published is True and s.quiz_id == "quiz-celeb" and s.songs == 10
    order = [c for c, _ in d.calls]
    assert order.index("validate") < order.index("upload") < order.index("submit")
    sub = d.cmds("submit")[0]
    assert sub["publish"] is True
    draft = sub["draft"]
    assert draft["title"] == "남자 아이돌 얼굴 블러 퀴즈 — 흐릿한 사진 속 멤버는 누구?"
    assert draft["revealMode"] == "blur"
    assert len(draft["questions"]) == 10
    q0 = draft["questions"][0]
    assert q0["answer"] == "그룹0 멤버100"
    assert q0["videoId"].startswith("https://rdpdwtkhqizlcpeergrz.supabase.co/")
    assert q0["explanation"].startswith("정답은 그룹0 멤버100입니다. 이미지: 작가 Q100, CC BY-SA 4.0, commons (Q100 photo.jpg) https://commons")
    assert sum(o["isCorrect"] for o in q0["options"]) == 1 and len(q0["options"]) == 4
    assert {o["text"] for o in q0["options"]} - {q0["answer"]} <= {q["answer"] for q in draft["questions"]}
    assert (q0["startTime"], q0["endTime"]) == (0, 15)
    st = load_state(tmp_path / "runs" / "auto" / "generate_state.json")
    e = st.entries[-1]
    assert e.kind == CELEB and e.topic_key == "male_idol" and len(e.qids) == 10 and e.auto_published and e.snapshot
    assert e.description == draft["description"]
    log = gen_log(tmp_path)
    assert log[-1]["kind"] == CELEB and log[-1]["status"] == "succeeded"
    # 업로드한 파일은 ≤1MB jpeg 로 다시 저장한 것
    files = d.cmds("upload")[0]["files"]
    assert len(files) == 10 and all(f.endswith(".jpg") for f in files)


def test_photo_checks_skip_people_and_keep_going(tmp_path):
    bad = {"Q100": {"license": "CC BY-NC 2.0", "mime": "image/jpeg", "width": ONE},
           "Q101": {"license": "CC BY-SA 4.0", "mime": "image/gif", "width": ONE},
           "Q102": {"license": "CC BY-SA 4.0", "mime": "image/jpeg", "width": TWO},
           "Q103": {"license": "CC BY-SA 4.0", "mime": "image/jpeg", "width": EMPTY}}
    d = FakeCelebDeps(tmp_path, photo=lambda q: bad.get(q, {"license": "CC0", "mime": "image/png", "width": ONE}))
    s = crun(d, tmp_path)
    assert s.status == "succeeded", s
    answers = [q["answer"] for q in d.cmds("submit")[0]["draft"]["questions"]]
    assert not any(a.endswith(("멤버100", "멤버101", "멤버102", "멤버103")) for a in answers)
    skipped = s.attempts[0]["skipped"]
    assert skipped["license"] == 1 and skipped["mime"] == 1 and skipped["second_person"] == 1 and skipped["no_person"] == 1


def test_used_qids_and_existing_answers_are_excluded(tmp_path):
    st = GenState(entries=[GenEntry(quiz_id="old", kind=CELEB, title="t", created_at="2026-12-01T05:00:00", machine_ok=True,
                                    topic_key="football", qids=["Q100", "Q101"])])
    save_state(tmp_path / "runs" / "auto" / "generate_state.json", st)
    targets = {"songs": [], "videos": [
        {"question_id": "x", "quiz_id": "z", "quiz_title": "남자 아이돌 얼굴 블러 퀴즈 — 흐릿한 사진 속 멤버는 누구?",
         "video_id": "https://upload.wikimedia.org/a.jpg", "answer": "그룹2 멤버102"},
        {"question_id": "y", "quiz_id": "z", "quiz_title": "남자 아이돌 얼굴 블러 퀴즈 — 흐릿한 사진 속 멤버는 누구?",
         "video_id": "https://upload.wikimedia.org/b.jpg", "answer": "BTS 멤버103"}]}   # 그룹 이름이 달라도 이름이 같으면 뺀다
    d = FakeCelebDeps(tmp_path, targets=targets, statuses={"old": {"id": "old", "found": True, "status": "published", "questions": []}})
    s = crun(d, tmp_path)
    assert s.status == "succeeded", s
    draft = d.cmds("submit")[0]["draft"]
    answers = [q["answer"] for q in draft["questions"]]
    assert not any(a.endswith(("멤버100", "멤버101", "멤버102", "멤버103")) for a in answers)
    assert draft["title"].startswith("남자 아이돌 얼굴 모자이크 퀴즈 2탄")   # 앞선 연예인 퀴즈 1개 → 모자이크 차례, 기존 제목 → 2탄
    assert draft["revealMode"] == "mosaic"


def test_existing_answer_matched_through_wikidata_aliases(tmp_path):
    # 위키데이터 한국어 이름이 본명(김남준)이어도 별칭(RM)이 기존 정답 'BTS RM' 의 이름과 같으면 뺀다
    targets = {"songs": [], "videos": [
        {"question_id": "x", "quiz_id": "z", "quiz_title": "남자 아이돌 얼굴 블러 퀴즈 — 흐릿한 사진 속 멤버는 누구?",
         "video_id": "https://upload.wikimedia.org/a.jpg", "answer": "BTS RM"}]}
    d = FakeCelebDeps(tmp_path, targets=targets)
    d.aliases = {"Q100": ["RM", "랩몬스터"], "Q101": ["Someone"]}
    s = crun(d, tmp_path)
    answers = [q["answer"] for q in d.cmds("submit")[0]["draft"]["questions"]]
    assert not any(a.endswith("멤버100") for a in answers) and any(a.endswith("멤버101") for a in answers)
    assert s.attempts[0]["skipped"]["existing_answer"] == 1


def test_topic_that_cannot_fill_ten_is_skipped_for_the_next(tmp_path):
    d = FakeCelebDeps(tmp_path)
    d.rows["male_idol"] = people_rows(1, 9)
    s = crun(d, tmp_path)
    assert s.status == "succeeded"
    assert s.attempts[0]["topic"] == "male_idol" and s.attempts[0]["stage_failed"] == "people"
    assert d.cmds("submit")[0]["draft"]["title"].startswith("여자 아이돌")
    assert s.topic["key"] == "female_idol"


def test_all_topics_failing_is_failed(tmp_path):
    d = FakeCelebDeps(tmp_path, rows={"male_idol": [], "female_idol": [], "football": []})
    s = crun(d, tmp_path)
    assert s.status == "failed" and s.reason == "topics_failed"
    assert not d.cmds("upload") and not d.cmds("submit")


def test_not_due_within_48_hours_and_force(tmp_path):
    log = tmp_path / "runs" / "auto" / "gen_runs.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"kind": CELEB, "status": "succeeded", "started_at": (NOW - timedelta(hours=47)).isoformat()}) + "\n"
                   + json.dumps({"kind": "song_quiz", "status": "succeeded", "started_at": NOW.isoformat()}) + "\n", encoding="utf-8")
    d = FakeCelebDeps(tmp_path)
    s = crun(d, tmp_path)
    assert (s.status, s.reason) == ("skipped", "not_due")
    assert not d.cmds("submit")
    assert crun(FakeCelebDeps(tmp_path), tmp_path, force=True).status == "succeeded"


def test_due_again_after_48_hours(tmp_path):
    log = tmp_path / "runs" / "auto" / "gen_runs.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"kind": CELEB, "status": "succeeded", "started_at": (NOW - timedelta(hours=49)).isoformat()}) + "\n", encoding="utf-8")
    assert crun(FakeCelebDeps(tmp_path), tmp_path).status == "succeeded"


def test_no_person_model_skips_before_any_network(tmp_path):
    d = FakeCelebDeps(tmp_path, cutter=None)
    s = crun(d, tmp_path)
    assert (s.status, s.reason) == ("skipped", "no_person_model")
    assert not d.fetched and not d.cmds("submit")


def test_switch_off_submits_a_draft_and_enabled_false_skips(tmp_path):
    cfg = tmp_path / "runs" / "auto" / "generate_config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"auto_publish": {CELEB: False}}), encoding="utf-8")
    d = FakeCelebDeps(tmp_path)
    s = crun(d, tmp_path)
    assert s.status == "succeeded" and s.published is False and d.cmds("submit")[0]["publish"] is False
    cfg.write_text(json.dumps({"auto_publish": {}, "enabled": {CELEB: False}}), encoding="utf-8")
    s2 = crun(FakeCelebDeps(tmp_path), tmp_path, force=True)
    assert (s2.status, s2.reason) == ("skipped", "disabled")


def test_invalid_draft_is_not_uploaded(tmp_path):
    d = FakeCelebDeps(tmp_path, valid=False)
    s = crun(d, tmp_path)
    assert s.status == "failed"
    assert not d.cmds("upload") and not d.cmds("submit")
    assert s.attempts[0]["stage_failed"] == "validate"


def test_queue_full_skips(tmp_path):
    d = FakeCelebDeps(tmp_path, submit={"status": "queue_full", "http": 429})
    s = crun(d, tmp_path)
    assert (s.status, s.reason) == ("skipped", "queue_full")


def test_safety_unpublishes_auto_published_celeb_quiz_with_open_suspect(tmp_path):
    st = GenState(entries=[GenEntry(quiz_id="c1", kind=CELEB, title="t", created_at="2026-12-10T05:00:00", machine_ok=True,
                                    auto_published=True, topic_key="male_idol",
                                    snapshot=[{"id": "qq1", "video_id": "u", "start_time": 0, "end_time": 15, "answer": "a", "options": []}])])
    save_state(tmp_path / "runs" / "auto" / "generate_state.json", st)
    (tmp_path / "runs" / "auto" / "audit_state.json").write_text(json.dumps({"qq1": {"verdict": "different"}}), encoding="utf-8")
    d = FakeCelebDeps(tmp_path, statuses={"c1": {"id": "c1", "found": True, "status": "published",
                                                  "questions": [{"id": "qq1", "video_id": "u", "start_time": 0, "end_time": 15, "answer": "a", "options": []}]}})
    s = crun(d, tmp_path)
    assert s.unpublished == ["c1"]


def test_human_edit_of_auto_published_celeb_quiz_turns_switch_off(tmp_path):
    st = GenState(entries=[GenEntry(quiz_id="c1", kind=CELEB, title="t", created_at="2026-12-10T05:00:00", machine_ok=True,
                                    auto_published=True, topic_key="male_idol", outcome="as_is",
                                    snapshot=[{"id": "qq1", "video_id": "u", "start_time": 0, "end_time": 15, "answer": "a", "options": []}])])
    save_state(tmp_path / "runs" / "auto" / "generate_state.json", st)
    d = FakeCelebDeps(tmp_path, statuses={"c1": {"id": "c1", "found": True, "status": "hidden", "questions": []}})
    s = crun(d, tmp_path)
    assert s.switch_disabled
    cfg = load_config(tmp_path / "runs" / "auto" / "generate_config.json")
    assert publish_on(cfg, CELEB) is False
    assert s.published is False and d.cmds("submit")[0]["publish"] is False


def test_empty_credit_skips_the_person(tmp_path):
    d = FakeCelebDeps(tmp_path)
    d.no_credit = {"Q100"}
    s = crun(d, tmp_path)
    assert s.status == "succeeded"
    assert s.attempts[0]["skipped"]["no_credit"] == 1
    assert not any(q["answer"].endswith("멤버100") for q in d.cmds("submit")[0]["draft"]["questions"])
    assert all("작자 미상" not in q["explanation"] for q in d.cmds("submit")[0]["draft"]["questions"])


def test_commons_meta_keeps_full_creator():
    info = {"query": {"pages": {"1": {"title": "File:a.jpg", "imageinfo": [{"thumburl": "https://upload.wikimedia.org/a.jpg",
            "mime": "image/jpeg", "descriptionurl": "https://commons.wikimedia.org/wiki/File:a.jpg",
            "extmetadata": {"Artist": {"value": "<a href='u'>" + "긴이름" * 40 + "</a>"}, "LicenseShortName": {"value": "CC0"}}}]}}}}
    assert celeb.commons_meta(info)["creator"] == "긴이름" * 40


def test_network_error_in_one_topic_moves_to_the_next(tmp_path):
    d = FakeCelebDeps(tmp_path)
    real = d.get_json

    def flaky(url, params):
        if "query.wikidata.org" in url and "Q6581097" in params.get("query", ""):
            raise RuntimeError("HTTP 503: wikidata")
        return real(url, params)
    d.get_json = flaky
    s = crun(d, tmp_path)
    assert s.status == "succeeded" and s.topic["key"] == "female_idol"
    assert s.attempts[0]["stage_failed"] == "network" and "503" in s.attempts[0]["why"]


def test_group_spelling_reuses_existing_korean_prefix():
    spell = celeb.existing_group_spellings({"videos": [
        {"video_id": "https://u/a.jpg", "quiz_title": "여자 아이돌 얼굴 블러 퀴즈", "answer": "블랙핑크 지수"},
        {"video_id": "https://u/b.jpg", "quiz_title": "남자 아이돌 얼굴 블러 퀴즈", "answer": "엑소 카이"},
        {"video_id": "https://u/c.jpg", "quiz_title": "남자 아이돌 얼굴 블러 퀴즈", "answer": "BTS 슈가"},   # 한글이 아니면 쓰지 않는다
        {"video_id": "https://u/d.jpg", "quiz_title": "동물 사진 퀴즈", "answer": "북극 여우"}]})          # 사람 퀴즈만
    rows = [row("Q1", "리사", 84, group="G1", gko="블랙핑크", glinks=200, gkw="BLACKPINK"),
            row("Q2", "찬열", 58, group="G2", gko="EXO", glinks=150, gkw="엑소 (음악 그룹)"),
            row("Q3", "정국", 70, group="G3", gko="방탄소년단", glinks=300, gkw="방탄소년단")]
    got = {p.qid: p.answer for p in parse_people(rows, MALE, TODAY, spell)}
    assert got == {"Q1": "블랙핑크 리사", "Q2": "엑소 찬열", "Q3": "방탄소년단 정국"}


def test_run_daily_puts_the_celeb_result_where_the_discord_message_shows_it(tmp_path, monkeypatch):
    def song(status, reason=None, error=None):
        return lambda deps, **kw: gen_run.GenSummary(run_id="gen-1", status=status, reason=reason, error=error, kind="song_quiz",
                                                    started_at=NOW.isoformat(), unpublished=["s1"])

    def cel(**up):
        base = dict(run_id="gen-1-celeb", status="succeeded", kind=CELEB, started_at=NOW.isoformat(), published=True,
                    title="남자 아이돌 얼굴 블러 퀴즈 2탄 — 흐릿한 사진 속 멤버는 누구?", quiz_id="c9")
        base.update(up)
        return lambda deps, **kw: gen_run.GenSummary(**base)

    # 노래 성공: '참고:' 로 보이는 error 에 한 줄
    monkeypatch.setattr(gen_run, "run_generate", song("succeeded"))
    monkeypatch.setattr(celeb, "run_celeb", cel(unpublished=["c1"], unpublish_failed=["c2"], switch_disabled="자동 공개 퀴즈 c3 가 as_is → rejected"))
    s = gen_run.run_daily(object(), runs_dir=tmp_path, run_id="gen-1")
    assert s.error == "📸 사진 퀴즈: 공개 남자 아이돌 얼굴 블러 퀴즈 2탄 — 흐릿한 사진 속 멤버는 누구? (c9)"
    assert s.unpublished == ["s1", "c1"] and s.unpublish_failed == ["c2"] and "c3" in s.switch_disabled
    # 노래 실패: 오류 뒤에 덧붙인다
    monkeypatch.setattr(gen_run, "run_generate", song("failed", error="boom"))
    monkeypatch.setattr(celeb, "run_celeb", cel(status="failed", reason="topics_failed", error="male_idol: people"))
    s = gen_run.run_daily(object(), runs_dir=tmp_path, run_id="gen-1")
    assert s.error.startswith("boom\n📸 사진 퀴즈 실패: 세 주제 모두 실패")
    # 노래 건너뜀(대기열): 사유 칸에 노래 사유(한국어)와 함께
    monkeypatch.setattr(gen_run, "run_generate", song("skipped", reason="pending_backlog"))
    monkeypatch.setattr(celeb, "run_celeb", cel(status="skipped", reason="not_due", published=False))
    s = gen_run.run_daily(object(), runs_dir=tmp_path, run_id="gen-1")
    assert s.reason.startswith("검토 대기 초안이 5개라서 쉬었어요") and s.reason.endswith("📸 사진 퀴즈: 건너뜀(이틀에 한 번만 만들어요)")
    # 노래가 오늘 이미 함 + 사진도 조용히 건너뜀 → 사유는 그대로(n8n 이 알림을 보내지 않는다)
    monkeypatch.setattr(gen_run, "run_generate", song("skipped", reason="already_today"))
    s = gen_run.run_daily(object(), runs_dir=tmp_path, run_id="gen-1")
    assert s.reason == "already_today"
    # 노래가 오늘 이미 함 + 사진은 공개 → 알림이 나가도록 사유에 담는다
    monkeypatch.setattr(celeb, "run_celeb", cel())
    s = gen_run.run_daily(object(), runs_dir=tmp_path, run_id="gen-1")
    assert s.reason.startswith("오늘 이미 만들어서 쉬었어요") and "📸 사진 퀴즈: 공개" in s.reason


def test_fetch_retries_once_on_429_or_5xx(tmp_path, monkeypatch):
    from alias_pipeline.generate.deps import LocalGenDeps
    import time as _time
    monkeypatch.setattr(_time, "sleep", lambda s: None)

    class R:
        def __init__(self, code):
            self.status_code = code

    class C:
        def __init__(self, codes):
            self.codes, self.n = list(codes), 0

        def get(self, url, params=None):
            self.n += 1
            return R(self.codes.pop(0))
    d = LocalGenDeps(tmp_path, secrets=[])
    d._img_client = C([503, 200])
    assert d._fetch("https://x").status_code == 200 and d._img_client.n == 2
    d._img_client = C([429, 429, 200])
    with pytest.raises(RuntimeError, match="429"):
        d._fetch("https://x")
    assert d._img_client.n == 2


def test_requirements_list_celeb_imports():
    req = (Path(__file__).parents[1] / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "numpy" in req and "scipy" in req


def test_exceptions_become_a_failed_log_line(tmp_path):
    d = FakeCelebDeps(tmp_path)

    def boom(url, params):
        raise RuntimeError("wikidata down")
    d.get_json = boom
    s = crun(d, tmp_path)
    assert s.status == "failed" and "wikidata down" in (s.error or "")
    assert gen_log(tmp_path)[-1]["kind"] == CELEB


# --- 매일 실행: 노래 다음에 독립적으로 -----------------------------------------------

def _song_summary(status):
    return gen_run.GenSummary(run_id="gen-1", status=status, kind="song_quiz", started_at=NOW.isoformat())


def test_run_daily_runs_celeb_after_song_and_keeps_song_result(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(gen_run, "run_generate", lambda deps, **kw: seen.append(("song", kw["run_id"])) or _song_summary("failed"))
    monkeypatch.setattr(celeb, "run_celeb", lambda deps, **kw: seen.append(("celeb", kw["run_id"])) or (_ for _ in ()).throw(RuntimeError("x")))
    s = gen_run.run_daily(object(), runs_dir=tmp_path / "runs", run_id="gen-1")
    assert s.status == "failed" and s.kind == "song_quiz"
    assert seen == [("song", "gen-1"), ("celeb", "gen-1-celeb")]
    assert gen_log(tmp_path)[-1]["kind"] == CELEB and gen_log(tmp_path)[-1]["status"] == "failed"


def test_run_daily_song_exception_still_runs_celeb(tmp_path, monkeypatch):
    seen = []

    def song(deps, **kw):
        raise RuntimeError("song boom")
    monkeypatch.setattr(gen_run, "run_generate", song)
    monkeypatch.setattr(celeb, "run_celeb", lambda deps, **kw: seen.append("celeb") or _song_summary("succeeded"))
    with pytest.raises(RuntimeError):
        gen_run.run_daily(object(), runs_dir=tmp_path / "runs", run_id="gen-1")
    assert seen == ["celeb"]


# --- 시험 실행(--dry) -------------------------------------------------------------

def test_dry_run_writes_draft_thumbs_and_sheet_but_no_upload_submit_or_state(tmp_path):
    d = FakeCelebDeps(tmp_path)
    out = tmp_path / "dry" / "male_idol"
    rep = celeb.dry_run(d, "male_idol", out)
    assert rep["ok"] is True and len(rep["chosen"]) == 10
    assert (out / "draft.json").exists() and (out / "contact_sheet.png").exists() and (out / "report.json").exists()
    assert len(list((out / "images").glob("*.jpg"))) == 10
    draft = json.loads((out / "draft.json").read_text(encoding="utf-8"))
    assert all(q["videoId"].startswith("https://upload.wikimedia.org/") for q in draft["questions"])
    assert [c for c, _ in d.calls] == ["validate"]
    assert not (tmp_path / "runs").exists()


def test_service_accepts_celeb_kind():
    from alias_pipeline.service.app import GEN_KINDS
    assert CELEB in GEN_KINDS


def test_service_generator_dispatches_by_kind(tmp_path, monkeypatch):
    from alias_pipeline.service import __main__ as svc
    seen = []
    monkeypatch.setattr(gen_run, "run_daily", lambda deps, **kw: seen.append(("daily", kw["run_id"])) or "D")
    monkeypatch.setattr(celeb, "run_celeb", lambda deps, **kw: seen.append(("celeb", kw["run_id"])) or "C")
    g = svc.build_generator(object(), tmp_path)
    assert g("gen-1", "song_quiz", False, lambda s: None) == "D"
    assert g("gen-2", CELEB, False, lambda s: None) == "C"
    assert seen == [("daily", "gen-1"), ("celeb", "gen-2")]


def test_people_model_present_checks_files_without_downloading(tmp_path, monkeypatch):
    from alias_pipeline.promo import models
    monkeypatch.setattr(models, "_rembg_file", lambda name: None)
    assert models.people_model_present(tmp_path) is False
    f = tmp_path / models.BIREFNET_FILE
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x")
    assert models.people_model_present(tmp_path) is True


def test_local_person_cutter_is_none_without_people_models(tmp_path, monkeypatch):
    from alias_pipeline.generate.deps import LocalGenDeps
    from alias_pipeline.promo import models
    monkeypatch.setattr(models, "_rembg_file", lambda name: None)
    monkeypatch.setenv("PROMO_MODEL_DIR", str(tmp_path))
    assert LocalGenDeps(tmp_path, secrets=[]).person_cutter() is None


def test_cli_dry_requires_topic_and_out(capsys):
    from alias_pipeline.generate import __main__ as gen_main
    assert gen_main.main(["celeb", "--dry", "--topic", "nope", "--out", "x"]) == 2
    assert gen_main.main(["celeb", "--dry", "--topic", "male_idol"]) == 2
