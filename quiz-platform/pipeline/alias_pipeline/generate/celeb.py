"""연예인 사진 퀴즈 자동 생성(celeb_photo_quiz). 운영자 결정(2026-12-18): 기계 검사를 모두 통과하면 초안 검수 없이 바로 공개한다.

흐름: 동기화·안전망(노래 퀴즈와 같은 sync_and_safety) → 건너뛰기(꺼짐·48시간 안에 성공·대기열) → 사람 누끼 모델 확인
→ 주제(남자 아이돌 → 여자 아이돌 → 축구 스타 순환)마다 위키데이터 인물 → 커먼즈 사진 검사 → 초안 → Worker 검사
→ 이미지 올리기 → 공개 제출 → 기록. 한 주제가 10명을 못 채우면 다음 주제로 넘어간다.

인물과 사진의 연결은 위키데이터 P18(인물 대표 사진)만 믿는다. 사진을 검색으로 고르지 않는다. 사진은 커먼즈에서만,
라이선스는 CC0·퍼블릭 도메인·CC BY·CC BY-SA 만(collect_images.mjs 와 같은 규칙: NC·ND 제외) 쓴다.
외부 호출(위키데이터·커먼즈·Node CLI·누끼 모델)은 CelebDeps 로 주입한다(테스트는 가짜, 운영은 deps.LocalGenDeps)."""
from __future__ import annotations

import io
import json
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import unquote

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel

from ..promo.models import best_mask, quiz_type
from .run import GenSummary, _Skip, _dump, _read_jsonl, sync_and_safety
from .state import GenEntry, GenState, kind_enabled, load_config, load_state, pending_count, publish_on, save_state

CELEB = "celeb_photo_quiz"
QUESTIONS = 10
MIN_LINKS = 25
MIN_AGE = 19
DUE_HOURS = 48
MAX_PENDING = 5
MAX_CHECKS = 40          # 한 주제에서 사진을 검사해 볼 최대 인물 수(네트워크·모델 시간 상한)
MAX_BYTES = 1024 * 1024
THUMB_W = 960
MIN_SIDE = 300
PAUSE_S = 1.0            # 커먼즈 사진 내려받기 사이 쉬는 시간(테스트는 0)
EXPLANATION_MAX = 300
SPARQL_URL = "https://query.wikidata.org/sparql"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
FONT_CANDIDATES = (Path.home() / "AppData/Local/Microsoft/Windows/Fonts/Pretendard-Bold.otf",
                   Path("C:/Windows/Fonts/malgunbd.ttf"), Path("C:/Windows/Fonts/malgun.ttf"))


class CelebTopic(BaseModel):
    key: str
    word: str               # 제목 앞 단어(쇼츠 주제 분류가 이 단어로 연예인 사진을 알아본다)
    kind: str               # idol | football
    gender: str | None      # 위키데이터 P21 값
    noun: str               # 제목·질문에 쓰는 사람 이름(멤버/선수)
    who: str                # 설명에 쓰는 사람 이름


TOPICS: tuple[CelebTopic, ...] = (
    CelebTopic(key="male_idol", word="남자 아이돌", kind="idol", gender="Q6581097", noun="멤버", who="아이돌 멤버"),
    CelebTopic(key="female_idol", word="여자 아이돌", kind="idol", gender="Q6581072", noun="멤버", who="아이돌 멤버"),
    CelebTopic(key="football", word="축구 스타", kind="football", gender=None, noun="선수", who="축구 선수"),
)
BY_KEY = {t.key: t for t in TOPICS}
MODES = ("blur", "mosaic")
MODE_WORD = {"blur": "블러", "mosaic": "모자이크"}
MODE_SHAPE = {"blur": "흐릿한", "mosaic": "네모 조각으로 가려진"}
TITLE_TAIL = {"blur": "흐릿한 사진 속", "mosaic": "네모 조각 속"}


class TopicNetworkError(Exception):
    """위키데이터 질의 실패(재시도 뒤). 그 주제만 건너뛰고 다음 주제로 간다."""


class CelebDeps(Protocol):
    def now(self) -> datetime: ...
    def scrub(self, text: str) -> str: ...
    def node(self, cmd: str, payload: Any, out_dir: Path) -> Any: ...
    def targets_file(self) -> Path: ...
    def get_json(self, url: str, params: dict) -> Any: ...
    def get_bytes(self, url: str) -> bytes: ...
    def person_cutter(self) -> Callable | None: ...


class Person(BaseModel):
    qid: str
    label: str              # 정답에 쓴 이름(한국어 예명 또는 한국어 이름)
    ko_label: str | None = None
    links: int
    image: str              # 커먼즈 파일 이름(File: 없이)
    group_label: str | None = None
    answer: str


# --- 텍스트 -----------------------------------------------------------------------

def normalize_text(s: Any) -> str:
    """src/quality/constants.js normalizeText 와 같다: NFKC, 제로폭 문자 제거, 소문자, 글자·숫자만."""
    t = unicodedata.normalize("NFKC", str(s or ""))
    t = re.sub("[\u200b-\u200f\u2028-\u202f\u2060\ufeff]", "", t).lower()
    return "".join(c for c in t if unicodedata.category(c)[0] in "LN")


def jaccard3(a: str, b: str) -> float:
    """validate.js jaccard3 와 같다(3글자 조각 자카드)."""
    def grams(s: str) -> set[str]:
        return {s[i:i + 3] for i in range(len(s) - 2)}
    A, B = grams(a), grams(b)
    if not A or not B:
        return 1.0 if a == b else 0.0
    return len(A & B) / len(A | B)


def clean_label(s: str | None) -> str:
    """'진 (가수)' → '진'. 위키데이터 한국어 이름 뒤의 동명이인 구분 괄호(앞에 빈칸)를 뗀다."""
    return re.sub(r"\s+\([^()]*\)$", "", str(s or "").strip()).strip()   # 'f(x)' 처럼 띄어 쓰지 않은 괄호는 이름의 일부


def strip_html(s: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", str(s or ""))).strip()


_HANGUL = re.compile("[가-힣]")
_OK_LICENSE = re.compile(r"^(cc0|pdm|public domain|pd|cc[- ]by(?![- ]n[cd])(?:[- ]sa)?)", re.I)


def license_ok(lic: str | None) -> bool:
    """collect_images.mjs okLicense 와 같은 규칙: CC0·퍼블릭 도메인·CC BY·CC BY-SA. NC·ND 는 뺀다."""
    s = str(lic or "")
    return bool(_OK_LICENSE.match(s)) and not re.search(r"-nc|-nd| nc| nd", s, re.I)


# --- 위키데이터 인물 --------------------------------------------------------------

def sparql(topic: CelebTopic) -> str:
    """주제별 인물 질의. 사이트링크 25개 이상, 대표 사진(P18) 있는 사람. 사망(P570)·나이·이름·그룹은 parse_people 이 가린다.
    아이돌은 그룹 소속(P463) 진술의 종료일(P582)도 받아 끝난 그룹을 가린다. 예명(P742)은 한국어일 때만 쓴다."""
    common = f"""  FILTER(?links >= {MIN_LINKS})
  OPTIONAL {{ ?p wdt:P569 ?dob . }}
  OPTIONAL {{ ?p wdt:P570 ?dod . }}
  OPTIONAL {{ ?p wdt:P742 ?ps . }}
  OPTIONAL {{ ?p rdfs:label ?pko . FILTER(LANG(?pko) = "ko") }}
  OPTIONAL {{ ?pa schema:about ?p ; schema:isPartOf <https://ko.wikipedia.org/> ; schema:name ?pkw . }}"""
    if topic.kind == "idol":
        return f"""SELECT ?p ?links ?dob ?dod ?ps ?img ?pko ?pkw ?g ?glinks ?gko ?gkw ?gend WHERE {{
  ?g wdt:P136 wd:Q213665 .
  ?p p:P463 ?st . ?st ps:P463 ?g .
  ?p wdt:P31 wd:Q5 ; wdt:P21 wd:{topic.gender} ; wdt:P18 ?img ; wikibase:sitelinks ?links .
{common}
  ?g wikibase:sitelinks ?glinks .
  OPTIONAL {{ ?st pq:P582 ?gend . }}
  OPTIONAL {{ ?g rdfs:label ?gko . FILTER(LANG(?gko) = "ko") }}
  OPTIONAL {{ ?ga schema:about ?g ; schema:isPartOf <https://ko.wikipedia.org/> ; schema:name ?gkw . }}
}} ORDER BY DESC(?links)"""
    return f"""SELECT ?p ?links ?dob ?dod ?ps ?img ?pko ?pkw WHERE {{
  ?p wdt:P106 wd:Q937857 ; wdt:P27 wd:Q884 ; wdt:P31 wd:Q5 ; wdt:P18 ?img ; wikibase:sitelinks ?links .
{common}
}} ORDER BY DESC(?links)"""


def alias_query(qids: list[str]) -> str:
    """후보들의 한국어 별칭·영어 이름(기존 정답과 겹치는지 볼 때만 쓴다. 'BTS RM' ↔ 김남준)."""
    values = " ".join(f"wd:{q}" for q in qids)
    return f"""SELECT ?p ?a WHERE {{
  VALUES ?p {{ {values} }}
  {{ ?p skos:altLabel ?a . FILTER(LANG(?a) = "ko") }} UNION {{ ?p rdfs:label ?a . FILTER(LANG(?a) = "en") }}
}}"""


def _val(r: dict, k: str) -> str | None:
    v = r.get(k)
    return v.get("value") if isinstance(v, dict) else None


def _qid(uri: str | None) -> str:
    return str(uri or "").rsplit("/", 1)[-1]


def _cutoff(today: date) -> date:
    try:
        return today.replace(year=today.year - MIN_AGE)
    except ValueError:      # 2월 29일
        return today.replace(year=today.year - MIN_AGE, day=28)


def _dob(s: str | None) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def parse_people(bindings: list[dict], topic: CelebTopic, today: date,
                 spellings: dict[str, str] | None = None) -> list[Person]:
    """SPARQL 행 → 인물(사이트링크 내림차순). 생일이 없거나 만 19세가 안 된 사람, 한국어 이름이 없는 사람은 뺀다.
    아이돌은 사이트링크가 가장 많은 그룹을 쓰고, 그 그룹의 한국어 이름이 없으면 뺀다. 사진은 파일 이름 순 첫 번째."""
    cutoff = _cutoff(today)
    by: dict[str, dict] = {}
    group_kw: dict[str, str] = {}   # 그룹 QID → 한국어 위키백과 문서 제목(모든 행에서 모은다)
    for r in bindings:
        if (g := _val(r, "g")) and (kw := _val(r, "gkw")):
            group_kw.setdefault(_qid(g), kw)
    for r in bindings:
        q = _qid(_val(r, "p"))
        if not q:
            continue
        p = by.setdefault(q, {"links": 0, "dobs": set(), "imgs": set(), "ko": None, "groups": {}, "dead": False, "ps": set(), "kw": None})
        if _val(r, "dod"):
            p["dead"] = True
        ps = r.get("ps") if isinstance(r.get("ps"), dict) else None
        if ps and (ps.get("xml:lang") == "ko" or _HANGUL.search(ps.get("value") or "")):
            p["ps"].add(clean_label(ps.get("value")))
        try:
            p["links"] = max(p["links"], int(float(_val(r, "links") or 0)))
        except ValueError:
            pass
        if (d := _dob(_val(r, "dob"))) is not None:
            p["dobs"].add(d)
        if img := _val(r, "img"):
            p["imgs"].add(unquote(img.rsplit("/", 1)[-1]).replace("_", " "))
        if ko := _val(r, "pko"):
            p["ko"] = ko
        if kw := _val(r, "pkw"):
            p["kw"] = kw
        if g := _val(r, "g"):
            gl = p["groups"].setdefault(_qid(g), {"links": 0, "ko": None, "ended": False})
            if _val(r, "gend"):
                gl["ended"] = True
            try:
                gl["links"] = max(gl["links"], int(float(_val(r, "glinks") or 0)))
            except ValueError:
                pass
            gl["ko"] = _val(r, "gko") or gl["ko"]
    out = []
    for q, p in by.items():
        stage = sorted(x for x in p["ps"] if x)
        # 한국어 위키백과 문서 제목(예명을 쓴다: 'RM (음악가)' → 'RM') → 한국어 예명 → 한국어 이름
        label = clean_label(p["kw"]) or (stage[0] if stage else clean_label(p["ko"]))
        if (p["dead"] or p["links"] < MIN_LINKS or not p["dobs"] or min(p["dobs"]) > cutoff or not label
                or not p["imgs"]):
            continue
        group_label = None
        if topic.kind == "idol":
            if not p["groups"]:
                continue
            groups = {k: v for k, v in p["groups"].items() if not v["ended"]} or p["groups"]   # 끝난 그룹은 다른 그룹이 있으면 무시
            gq, g = min(groups.items(), key=lambda kv: (-kv[1]["links"], kv[0]))
            if p["links"] < g["links"]:      # 본인이 그룹보다 유명하면(솔로 가수가 프로젝트 그룹에 든 경우) 이름만
                names = [n for n in (clean_label(group_kw.get(gq)), clean_label(g["ko"])) if n]
                # 기존 이미지 퀴즈가 이 그룹을 한글로 적어 왔으면(예: 블랙핑크, 엑소) 그 표기를 그대로 쓴다
                known = [spellings[normalize_text(n)] for n in names if spellings and normalize_text(n) in spellings]
                group_label = known[0] if known else (names[0] if names else "")   # 위키백과 제목 → 한국어 이름
                if not group_label:
                    continue
        answer = f"{group_label} {label}" if group_label else label
        if len(answer) > 60 or len(normalize_text(answer)) < 2:
            continue
        out.append(Person(qid=q, label=label, ko_label=clean_label(p["ko"]) or None, links=p["links"], image=sorted(p["imgs"])[0], group_label=group_label, answer=answer))
    return sorted(out, key=lambda p: (-p.links, p.qid))


def existing_group_spellings(targets: dict) -> dict[str, str]:
    """사람 사진 퀴즈 정답의 그룹 부분(마지막 낱말 앞)이 한글이면 정규형 → 그 표기. 'BTS 슈가' 처럼 한글이 아니면 넣지 않는다."""
    out: dict[str, str] = {}
    for v in targets.get("videos", []):
        if not str(v.get("video_id") or "").startswith("http") or quiz_type(v.get("quiz_title")) != "people":
            continue
        parts = str(v.get("answer") or "").split()
        if len(parts) >= 2:
            prefix = " ".join(parts[:-1])
            if _HANGUL.search(prefix):
                out.setdefault(normalize_text(prefix), prefix)
    return out


def existing_keys(targets: dict) -> tuple[set[str], set[str]]:
    """공개된 이미지 퀴즈의 정답(정규형)과, 사람 사진 퀴즈 정답의 마지막 낱말(정규형: 'BTS 진' → '진')."""
    answers, names = set(), set()
    for v in targets.get("videos", []):
        if not str(v.get("video_id") or "").startswith("http"):
            continue
        a = str(v.get("answer") or "")
        answers.add(normalize_text(a))
        if quiz_type(v.get("quiz_title")) == "people" and a.split():
            names.add(normalize_text(a.split()[-1]))
    return answers - {""}, names - {""}


# --- 사진 검사 --------------------------------------------------------------------

SECOND_MAX = 0.15     # 둘째 덩어리는 가장 큰 덩어리의 15% 미만이어야 한다
HEAD_BAND = 0.15      # 주인공 덩어리 높이의 위 15% 를 머리 띠로 본다
HEAD_MIN = 0.18       # 머리 띠 줄 너비(중앙값)가 사진 폭의 18% 이상이어야 한다


def one_main_person(mask: Image.Image) -> bool:
    """shape_problem 이 None 이면 쓸 수 있는 사진."""
    return shape_problem(mask) is None


def shape_problem(mask: Image.Image) -> str | None:
    """누끼 마스크로 '얼굴이 잘 보이는 한 사람' 사진인지 본다.
    (a) 둘째로 큰 덩어리가 가장 큰 덩어리의 15% 미만(떨어진 둘째 사람 거르기).
    (b) 머리 크기: 가장 큰 덩어리 bbox 의 위 15% 줄들에서 줄마다 마스크 너비를 재어 그 중앙값이 사진 폭의 18% 이상.
        가장 바깥 끝(extent)으로 재면 겹친 두 선수(정대세, 0.44)나 팔을 벌린 전신 사진이 통과해서 줄 너비의 중앙값을 쓴다
        (첫 시험 실행: 정대세 0.12, 이정수 0.15 는 걸리고, 나머지 28장은 0.22 이상)."""
    from scipy import ndimage

    a = np.asarray(mask.convert("L")) > 127
    lab, n = ndimage.label(a, structure=np.ones((3, 3)))
    if n == 0:
        return "no_person"
    sizes = np.bincount(lab.ravel())[1:]
    order = np.argsort(sizes)[::-1]
    if n > 1 and sizes[order[1]] >= sizes[order[0]] * SECOND_MAX:
        return "second_person"
    main = lab == order[0] + 1
    ys = np.nonzero(main.any(axis=1))[0]
    top, height = int(ys.min()), int(ys.max() - ys.min() + 1)
    band = main[top:top + max(1, int(height * HEAD_BAND))]
    return None if float(np.median(band.sum(axis=1))) / a.shape[1] >= HEAD_MIN else "small_face"


def explanation(answer: str, meta: dict) -> str | None:
    """기존 이미지 퀴즈와 같은 형식. 작성자 이름은 자르지 않는다(작성자 없으면 None).
    300자를 넘으면 파일 이름을 줄이고, 그래도 넘으면 파일 이름을 빼고(작성자·라이선스·주소는 남김), 그래도 넘으면 None."""
    creator = str(meta.get("creator") or "").strip()
    if not creator:
        return None
    head = f"정답은 {answer}입니다. 이미지: {creator}, {meta['license']}, commons"
    for fmax in (60, 40, 20):
        text = f"{head} ({str(meta['file'])[:fmax]}) {meta['page']}"
        if len(text) <= EXPLANATION_MAX:
            return text
    text = f"{head} {meta['page']}"
    return text if len(text) <= EXPLANATION_MAX else None


def commons_meta(info: dict) -> dict | None:
    pages = list(((info or {}).get("query") or {}).get("pages", {}).values())
    if not pages or not pages[0].get("imageinfo"):
        return None
    ii = pages[0]["imageinfo"][0]
    m = ii.get("extmetadata") or {}
    thumb = (ii.get("thumburl") or ii.get("url") or "").replace("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/").split("?")[0]
    return {"thumb": thumb, "mime": ii.get("mime") or "", "page": ii.get("descriptionurl") or "",
            "license": strip_html((m.get("LicenseShortName") or {}).get("value")),
            "creator": strip_html((m.get("Artist") or {}).get("value")),
            "file": str(pages[0].get("title") or "").removeprefix("File:")}


def reencode(data: bytes) -> tuple[Image.Image, bytes] | None:
    """RGB JPEG 로 다시 저장(EXIF 방향 반영, 투명 배경은 흰색). 1MB 이하가 될 때까지 품질을 낮춘다."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    im = im.convert("RGB")
    for q in (90, 82, 74, 66):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() <= MAX_BYTES:
            return im, buf.getvalue()
    return None


def check_photo(deps: CelebDeps, cutter: Callable, person: Person, path: Path) -> tuple[dict | None, str]:
    """(사진 정보, 'ok') 또는 (None, 건너뛴 이유). 통과한 사진은 path 에 저장한다."""
    try:
        info = deps.get_json(COMMONS_API, {"action": "query", "format": "json", "titles": f"File:{person.image}",
                                           "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
                                           "iiurlwidth": str(THUMB_W)})
    except Exception:  # noqa: BLE001 — 한 사람의 사진 정보를 못 읽으면 그 사람만 건너뛴다
        return None, "fetch_error"
    meta = commons_meta(info)
    if meta is None or not meta["thumb"]:
        return None, "no_imageinfo"
    if not license_ok(meta["license"]):
        return None, "license"
    if not meta["creator"]:
        return None, "no_credit"      # 작자 미상으로는 내지 않는다
    if meta["mime"] not in ("image/jpeg", "image/png"):
        return None, "mime"
    try:
        time.sleep(PAUSE_S)
        enc = reencode(deps.get_bytes(meta["thumb"]))
    except Exception:  # noqa: BLE001
        return None, "fetch_error"
    if enc is None:
        return None, "too_big"
    pic, data = enc
    if min(pic.size) < MIN_SIDE:
        return None, "too_small"
    report: dict = {}
    best = best_mask(cutter, pic, "people", report)
    if best is None:
        return None, "no_person"
    model, mask = best
    if (problem := shape_problem(mask)) is not None:
        return None, problem
    text = explanation(person.answer, meta)
    if text is None:
        return None, "explanation_too_long"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    ratio = float((np.asarray(mask) > 127).mean())
    return {**meta, "qid": person.qid, "answer": person.answer, "group": person.group_label, "path": str(path),
            "explanation": text, "model": model, "mask_ratio": round(ratio, 3), "scores": report}, "ok"


# --- 초안 -------------------------------------------------------------------------

def pick_wrongs(answers: list[str], i: int) -> list[str]:
    """같은 퀴즈의 다른 정답에서 결정적으로 3개. 정답·서로와 포함 관계(정규형)인 보기는 고르지 않는다."""
    me = answers[i]
    pool = list(dict.fromkeys(a for k, a in enumerate(answers) if k != i and a != me))
    chosen: list[str] = []
    norms = [normalize_text(me)]
    for k in range(len(pool)):
        a = pool[(i * 2 + k) % len(pool)]
        n = normalize_text(a)
        if any(n in x or x in n for x in norms):
            continue
        chosen.append(a)
        norms.append(n)
        if len(chosen) == 3:
            break
    return chosen


def next_number(titles: list[str], topic: CelebTopic) -> int:
    """같은 주제 얼굴 퀴즈의 다음 번호. 번호 없는 기존 퀴즈는 1탄으로 센다. 없으면 1."""
    nums = []
    for t in titles:
        if str(t).startswith(f"{topic.word} 얼굴 "):
            m = re.search(r"(\d+)탄", t)
            nums.append(int(m.group(1)) if m else 1)
    return max(nums) + 1 if nums else 1


def make_title(topic: CelebTopic, n: int, mode: str) -> str:
    nth = f" {n}탄" if n > 1 else ""
    return f"{topic.word} 얼굴 {MODE_WORD[mode]} 퀴즈{nth} — {TITLE_TAIL[mode]} {topic.noun}는 누구?"


def _slots(topic: CelebTopic, n: int, mode: str, cnt: int) -> list[list[str]]:
    nth, w, who, shape, word = f"{n}탄", topic.word, topic.who, MODE_SHAPE[mode], MODE_WORD[mode]
    return [
        [f"{w} 얼굴 {word} 퀴즈 {nth}입니다. 사진 속 {who}가 누구인지 맞혀 보세요. 모두 {cnt}문제이고, 문제마다 사진 한 장이 {shape} 상태로 나옵니다.",
         f"{shape} 사진 한 장만 보고 {who}의 이름을 알아맞히는 퀴즈예요. 이번 {nth}에는 {cnt}명이 나오고, 한 문제에 한 명씩 등장합니다.",
         f"이번 {nth}에서도 {w}의 얼굴 사진을 {word} 효과로 가려 두었습니다. 총 {cnt}문제이며, 사진이 또렷해지기 전에 누구인지 먼저 알아보는 것이 목표입니다."],
        ["문제가 뜨면 사진이 20초에 걸쳐 조금씩 선명해집니다. 네 개의 보기 가운데 정답이라고 생각하는 이름을 고르면 됩니다.",
         "보기는 네 개이고 그중 하나만 정답입니다. 시간이 흐를수록 사진이 점점 또렷해지니, 확신이 들 때 보기를 눌러 답하세요.",
         "사진은 처음에 가장 알아보기 어렵고, 20초가 지나면 완전히 선명해집니다. 네 개의 보기 중 하나를 골라 답합니다."],
        ["점수는 빨리 맞힐수록 높습니다. 문제가 뜬 순간 100점에서 시작해 20초 동안 20점까지 줄어들고, 틀리면 그 문제는 0점입니다.",
         "정답을 고른 시점에 따라 점수가 달라집니다. 바로 맞히면 100점, 시간이 갈수록 줄어 20초 뒤에는 20점이 되며, 오답은 점수가 없습니다.",
         "빠를수록 유리한 타임어택 방식입니다. 한 문제 최고 100점이고 20초 동안 서서히 20점까지 내려가며, 틀린 답은 0점으로 계산됩니다."],
        ["사진은 모두 위키데이터에 인물 대표 사진으로 등록된 파일을 위키미디어 공용(Wikimedia Commons)에서 가져왔고, CC0·퍼블릭 도메인·CC BY·CC BY-SA처럼 다시 쓸 수 있는 라이선스의 사진만 골랐습니다. 답을 고르면 해설에서 사진마다 작성자, 라이선스, 원본 파일 주소를 확인할 수 있습니다.",
         "이미지 출처는 위키미디어 공용입니다. 위키데이터가 각 인물의 대표 사진으로 연결해 둔 파일만 썼고, 비상업·변경 금지 조건이 붙은 사진은 넣지 않았습니다. 사진을 찍은 사람과 라이선스, 원본 링크는 문제마다 정답 해설에 적어 두었습니다.",
         "모든 사진은 위키미디어 공용에 자유 라이선스로 공개된 파일이며, 위키데이터의 인물 항목에 연결된 대표 사진입니다. 각 문제의 해설에 작성자·라이선스·파일 주소를 함께 실었습니다."],
        ["친구와 같은 퀴즈를 풀고 누가 더 빨리 알아봤는지 점수를 비교해 보세요.",
         f"좋아하는 {who}가 나오면 누구보다 먼저 알아볼 수 있을지 도전해 보세요.",
         "한 번 풀어 본 뒤 다시 도전해 점수를 올려 보는 것도 좋습니다."],
    ]


def _facts(topic: CelebTopic, photos: list[dict]) -> str:
    """이번 퀴즈에 실제로 들어간 사진으로만 만드는 문장(그룹·라이선스별 장수). 지어낸 사실은 넣지 않는다."""
    parts = []
    if topic.kind == "idol":
        groups = list(dict.fromkeys(p["group"] for p in photos if p.get("group")))
        if groups:
            parts.append(f"이번 퀴즈에는 {', '.join(groups[:8])}{' 등' if len(groups) > 8 else ''} {len(groups)}개 그룹의 멤버가 나옵니다.")
    lic: dict[str, int] = {}
    for p in photos:
        lic[p["license"]] = lic.get(p["license"], 0) + 1
    parts.append("사진 라이선스는 " + ", ".join(f"{k} {v}장" for k, v in sorted(lic.items(), key=lambda kv: (-kv[1], kv[0]))) + "입니다.")
    return " ".join(parts)


def make_description(topic: CelebTopic, n: int, mode: str, photos: list[dict], previous: list[str]) -> str:
    """틀 문장 5칸(칸마다 3가지) + 이번 사진 사실. 이전 연예인 퀴즈 설명과 3글자 자카드가 0.5 미만인 첫 조합을 쓴다
    (Worker 는 0.6 이상을 템플릿 중복으로 거절한다). 모두 넘으면 가장 덜 비슷한 조합."""
    slots = _slots(topic, n, mode, len(photos))
    facts = _facts(topic, photos)
    prev = [normalize_text(p) for p in previous if p]
    best: tuple[float, str] | None = None
    for combo in product(range(3), repeat=len(slots)):
        pick = [slots[k][(v + n + k) % 3] for k, v in enumerate(combo)]
        text = " ".join(pick[:3] + [facts] + pick[3:])
        if len(text) > 1200:
            text = " ".join(pick)
        sim = max((jaccard3(normalize_text(text), p) for p in prev), default=0.0)
        if sim < 0.5:
            return text
        if best is None or sim < best[0]:
            best = (sim, text)
    return best[1]


def topic_order(state: GenState) -> list[CelebTopic]:
    """마지막으로 만든 연예인 퀴즈 주제의 다음부터(빠진 날이 있어도 순서가 밀리지 않는다)."""
    last = [e for e in state.entries if e.kind == CELEB and e.topic_key in BY_KEY]
    start = 0
    if last:
        start = (list(BY_KEY).index(max(last, key=lambda e: e.created_at).topic_key) + 1) % len(TOPICS)
    return [TOPICS[(start + i) % len(TOPICS)] for i in range(len(TOPICS))]


def build_draft(topic: CelebTopic, title: str, mode: str, description: str, photos: list[dict], urls: list[str]) -> dict:
    """build_image_quiz.mjs buildDraft 와 같은 모양(보기 4개, 정답 자리 i % 4, 0~15초)."""
    answers = [p["answer"] for p in photos]
    qs = []
    for i, p in enumerate(photos):
        texts = pick_wrongs(answers, i)
        pos = i % 4
        texts.insert(pos, p["answer"])
        qs.append({"answer": p["answer"], "videoId": urls[i], "startTime": 0, "endTime": 15,
                   "options": [{"id": "ABCD"[k], "text": t, "isCorrect": k == pos} for k, t in enumerate(texts)],
                   "questionText": f"사진 속 {topic.noun}는 누구일까요?", "explanation": p["explanation"]})
    return {"title": title, "description": description, "revealMode": mode, "questions": qs}


def collect(deps: CelebDeps, cutter: Callable, topic: CelebTopic, today: date, used: set[str],
            existing: tuple[set[str], set[str]], img_dir: Path, attempt: dict,
            spellings: dict[str, str] | None = None) -> list[dict]:
    """주제의 인물을 사이트링크 순으로 보며 사진 검사를 통과한 사람을 QUESTIONS 명까지. attempt 에 수와 이유를 적는다."""
    try:
        rows = deps.get_json(SPARQL_URL, {"query": sparql(topic), "format": "json"})
    except Exception as e:  # noqa: BLE001 — 네트워크·HTTP 오류는 이 주제만 실패로
        raise TopicNetworkError(f"{type(e).__name__}: {e}") from None
    people = parse_people(((rows or {}).get("results") or {}).get("bindings") or [], topic, today, spellings)
    answers, names = existing
    attempt["candidates"] = len(people)
    aliases: dict[str, set[str]] = {}
    if people:
        try:
            res = deps.get_json(SPARQL_URL, {"query": alias_query([p.qid for p in people]), "format": "json"})
        except Exception as e:  # noqa: BLE001
            raise TopicNetworkError(f"{type(e).__name__}: {e}") from None
        for r in ((res or {}).get("results") or {}).get("bindings") or []:
            aliases.setdefault(_qid(_val(r, "p")), set()).add(normalize_text(clean_label(_val(r, "a"))))
    skipped: dict[str, int] = attempt.setdefault("skipped", {})
    decisions: list[dict] = attempt.setdefault("decisions", [])

    def skip(p: Person, why: str) -> None:
        skipped[why] = skipped.get(why, 0) + 1
        decisions.append({"qid": p.qid, "answer": p.answer, "links": p.links, "image": p.image, "result": why})

    chosen: list[dict] = []
    checks = 0
    for p in people:
        if len(chosen) >= QUESTIONS:
            break
        if p.qid in used:
            skip(p, "used_before")
            continue
        if (normalize_text(p.answer) in answers or normalize_text(p.label) in names
                or normalize_text(p.ko_label) in names - {""}
                or (aliases.get(p.qid, set()) - {""}) & names):
            skip(p, "existing_answer")
            continue
        if any(normalize_text(c["answer"]) == normalize_text(p.answer) for c in chosen):
            skip(p, "duplicate_answer")
            continue
        if checks >= MAX_CHECKS:
            skip(p, "check_limit")
            continue
        checks += 1
        photo, why = check_photo(deps, cutter, p, img_dir / f"{len(chosen) + 1:02d}.jpg")
        if photo is None:
            skip(p, why)
            continue
        decisions.append({"qid": p.qid, "answer": p.answer, "links": p.links, "image": p.image, "result": "ok",
                          "license": photo["license"], "model": photo["model"], "mask_ratio": photo["mask_ratio"]})
        chosen.append(photo)
    attempt["checked"] = checks
    attempt["chosen"] = len(chosen)
    return chosen


def _celeb_entries(state: GenState) -> list[GenEntry]:
    return [e for e in state.entries if e.kind == CELEB]


def _titles(state: GenState, targets: dict) -> list[str]:
    return sorted({e.title for e in state.entries} | {str(v.get("quiz_title")) for v in targets.get("videos", []) if v.get("quiz_title")})


def _prepare(deps: CelebDeps, cutter: Callable, topic: CelebTopic, state: GenState, targets: dict, work: Path,
             attempt: dict) -> dict | None:
    """한 주제로 초안(이미지 주소는 커먼즈 썸네일)까지. 10명을 못 채우면 attempt 에 적고 None."""
    entries = _celeb_entries(state)
    used = {q for e in entries for q in e.qids}
    photos = collect(deps, cutter, topic, deps.now().date(), used, existing_keys(targets), work / "images", attempt,
                     existing_group_spellings(targets))
    if len(photos) < QUESTIONS:
        attempt["stage_failed"], attempt["why"] = "people", f"사진 통과 {len(photos)}명 < {QUESTIONS}"
        return None
    mode = MODES[len(entries) % 2]
    n = next_number(_titles(state, targets), topic)
    title = make_title(topic, n, mode)
    previous = [e.description for e in entries if e.description]
    description = make_description(topic, n, mode, photos, previous)
    draft = build_draft(topic, title, mode, description, photos, [p["thumb"] for p in photos])
    attempt["title"] = title
    check = deps.node("validate", {"draft": draft, "existingDescriptions": previous}, work)
    if not check.get("ok"):
        attempt["stage_failed"], attempt["why"] = "validate", "; ".join(map(str, check.get("errors") or []))[:200]
        return None
    return {"topic": topic, "title": title, "mode": mode, "description": description, "photos": photos, "draft": draft}


def _recent_success(log: Path, now: datetime) -> bool:
    for r in _read_jsonl(log):
        if r.get("kind") != CELEB or r.get("status") != "succeeded":
            continue
        try:
            t = datetime.fromisoformat(str(r.get("started_at")))
        except ValueError:
            continue
        if t.tzinfo is not None:
            t = t.replace(tzinfo=None)
        if now - t < timedelta(hours=DUE_HOURS):
            return True
    return False


def run_celeb(deps: CelebDeps, *, runs_dir: Path, run_id: str, force: bool = False,
              progress: Callable[[str], None] = lambda s: None) -> GenSummary:
    """연예인 사진 퀴즈 한 번. 예외를 밖으로 던지지 않고 GenSummary(kind=celeb_photo_quiz)를 gen_runs.jsonl 에 한 줄 남긴다."""
    runs_dir = Path(runs_dir)
    auto_dir = runs_dir / "auto"
    state_path, config_path, log_path = auto_dir / "generate_state.json", auto_dir / "generate_config.json", auto_dir / "gen_runs.jsonl"
    run_dir = runs_dir / run_id
    s = GenSummary(run_id=run_id, status="running", kind=CELEB, started_at=deps.now().isoformat(timespec="seconds"))

    def step(name: str) -> None:
        s.step = name
        progress(f"celeb:{name}")

    state = None
    try:
        state = sync_and_safety(deps, auto_dir, run_dir, CELEB, s, step)

        step("skip")
        if not kind_enabled(load_config(config_path), CELEB):
            raise _Skip("skipped", "disabled")
        if not force and _recent_success(log_path, deps.now()):
            raise _Skip("skipped", "not_due")
        if pending_count(state, CELEB) >= MAX_PENDING:
            raise _Skip("skipped", "pending_backlog")

        step("model")
        cutter = deps.person_cutter()
        if cutter is None:
            raise _Skip("skipped", "no_person_model")   # 검사 못 한 사진은 절대 올리지 않는다

        targets = json.loads(Path(deps.targets_file()).read_text(encoding="utf-8"))
        created = None
        for i, topic in enumerate(topic_order(state), 1):
            step(f"topic{i}")
            attempt: dict = {"topic": topic.key, "title": None, "stage_failed": None, "why": None}
            s.attempts.append(attempt)
            work = run_dir / str(i)
            try:
                built = _prepare(deps, cutter, topic, state, targets, work, attempt)
            except TopicNetworkError as e:
                attempt["stage_failed"], attempt["why"] = "network", deps.scrub(str(e))[:200]
                built = None
            _dump(work / "attempt.json", attempt)
            if built is None:
                continue
            _dump(work / "draft-preview.json", built["draft"])

            step("upload")
            urls = deps.node("upload", {"files": [p["path"] for p in built["photos"]]}, work).get("urls") or []
            if len(urls) != len(built["photos"]):
                attempt["stage_failed"], attempt["why"] = "upload", f"올린 주소 {len(urls)}개"
                continue
            draft = build_draft(topic, built["title"], built["mode"], built["description"], built["photos"], urls)
            _dump(run_dir / "draft.json", draft)

            step("submit")
            publish = publish_on(load_config(config_path), CELEB)
            res = deps.node("submit", {"draft": draft, "publish": publish}, work)
            if res.get("status") == "queue_full":
                raise _Skip("skipped", "queue_full")
            if res.get("status") != "created":
                attempt["stage_failed"] = "submit"
                attempt["why"] = str(res.get("status") or "error") + ("" if res.get("status") == "duplicate" else f" HTTP {res.get('http')}")
                continue
            created = (built, draft, publish, res)
            break
        if created is None:
            raise _Skip("failed", "topics_failed",
                        "; ".join(f"{a['topic']}: {a['stage_failed']} ({a['why']})" for a in s.attempts)[:500])

        built, draft, publish, res = created
        s.topic = {"key": built["topic"].key, "word": built["topic"].word}
        s.title, s.songs = built["title"], len(draft["questions"])
        s.machine_ok, s.machine_why = True, []
        s.quiz_id, s.published = str(res["id"]), bool(publish and res.get("published"))
        entry = GenEntry(quiz_id=s.quiz_id, kind=CELEB, title=built["title"], created_at=deps.now().isoformat(timespec="seconds"),
                         machine_ok=True, auto_published=s.published, topic_key=built["topic"].key,
                         qids=[p["qid"] for p in built["photos"]], description=built["description"])
        state.entries.append(entry)
        save_state(state_path, state)
        step("snapshot")
        try:
            snap = deps.node("status", [s.quiz_id], run_dir / "snapshot")
            entry.snapshot = list((snap[0] if snap else {}).get("questions") or [])
            save_state(state_path, state)
        except Exception as e:  # noqa: BLE001 — 퀴즈는 이미 만들었다. 스냅샷은 다음 동기화가 채운다
            s.error = deps.scrub(f"snapshot: {type(e).__name__}: {e}")[:500]
        s.status = "succeeded"
    except _Skip as e:
        s.status, s.reason, s.error = e.status, e.reason, e.error
    except Exception as e:  # noqa: BLE001 — 어떤 오류든 실행 기록으로 남긴다
        s.status, s.error = "failed", deps.scrub(f"{type(e).__name__}: {e}")[:500]

    if state is not None:
        s.pending = pending_count(state, CELEB)
    s.finished_at = deps.now().isoformat(timespec="seconds")
    auto_dir.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(s.model_dump_json() + "\n")
    return s


# --- 시험 실행 ----------------------------------------------------------------------

def _font(size: int):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def contact_sheet(photos: list[dict], path: Path, title: str = "") -> None:
    """10장 한눈에 보기: 5열, 사진 아래 정답·라이선스·작성자·모델 점수."""
    cw, ch, th, top = 300, 300, 78, 50 if title else 0
    cols = 5
    rows = max(1, (len(photos) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * cw, top + rows * (ch + th)), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    f1, f2 = _font(20), _font(14)
    if title:
        d.text((10, 12), title, font=_font(22), fill=(255, 255, 255))
    for i, p in enumerate(photos):
        x, y = (i % cols) * cw, top + (i // cols) * (ch + th)
        im = Image.open(p["path"]).convert("RGB")
        im.thumbnail((cw - 8, ch - 8))
        sheet.paste(im, (x + (cw - im.width) // 2, y + (ch - im.height) // 2))
        d.text((x + 6, y + ch + 2), f"{i + 1}. {p['answer']}", font=f1, fill=(255, 230, 120))
        d.text((x + 6, y + ch + 28), p["license"][:36], font=f2, fill=(220, 220, 220))
        d.text((x + 6, y + ch + 48), f"{(p.get('creator') or '')[:26]} · {p['model']} {p['mask_ratio']}", font=f2, fill=(170, 170, 170))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


def dry_run(deps: CelebDeps, topic_key: str, out_dir: Path, runs_dir: Path | None = None) -> dict:
    """1~6단계만(실제 위키데이터·커먼즈·누끼 모델). 초안 JSON·사진·한눈에 보기·보고서를 out_dir 에 쓴다.
    올리기·제출·기록 쓰기는 하지 않는다(기록은 읽기만). 초안 이미지 주소는 커먼즈 썸네일."""
    out_dir = Path(out_dir)
    topic = BY_KEY[topic_key]
    state = load_state(Path(runs_dir) / "auto" / "generate_state.json") if runs_dir else GenState()
    attempt: dict = {"topic": topic.key, "title": None, "stage_failed": None, "why": None}
    rep: dict = {"topic": topic.key, "ok": False, "attempt": attempt, "chosen": []}
    cutter = deps.person_cutter()
    if cutter is None:
        rep["reason"] = "no_person_model"
    else:
        targets = json.loads(Path(deps.targets_file()).read_text(encoding="utf-8"))
        built = _prepare(deps, cutter, topic, state, targets, out_dir, attempt)
        if built is not None:
            _dump(out_dir / "draft.json", built["draft"])
            contact_sheet(built["photos"], out_dir / "contact_sheet.png", built["title"])
            rep["ok"] = True
            rep["chosen"] = [{k: p[k] for k in ("qid", "answer", "license", "creator", "file", "page", "thumb", "model", "mask_ratio", "path")}
                             for p in built["photos"]]
    _dump(out_dir / "report.json", rep)
    return rep
