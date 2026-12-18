"""그날 묶음 폴더의 `pack.md` 쓰기와 동기화 폴더 복사.

운영자가 pack.md 에서 값을 복사해 직접 올린다. 붙여넣을 값은 항목마다 코드 블록 하나로 둔다."""
import shutil
from datetime import date
from pathlib import Path

from alias_pipeline.promo.assets import play_url
from alias_pipeline.promo.copy import CM_FIT, CM_FIT_FALLBACK, a_copy, b_copy, cm_copy
from alias_pipeline.promo.pick import PackPlan, song_parts
from alias_pipeline.promo.topics import TOPIC_LABEL, subject_of

A_LABEL = {"emoji": "이모지", "chosung": "초성", "mosaic": "모자이크 사진", "silhouette": "실루엣", "neon": "네온 윤곽선", "year": "발매 연도"}
CREDIT_MARK = "이미지:"


def _block(text: str) -> str:
    fence = "~~~~" if "```" in text else "```"
    return f"{fence}\n{text}\n{fence}"


def photo_credit(q: dict) -> str | None:
    """해설에서 `이미지:` 부터 끝까지(출처 문장)를 그대로."""
    expl = str(q.get("explanation") or "")
    i = expl.find(CREDIT_MARK)
    return expl[i:].strip() if i >= 0 else None


def _credits(questions: list[dict]) -> list[str]:
    seen, out = set(), []
    for q in questions:
        c = photo_credit(q)
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _tags(tags: list[str]) -> str:
    return " ".join(tags[:5])


def _a_section(n: int, item, today: date, filename: str, track: str | None = None) -> list[str]:
    c = a_copy(item.format, today, n, subject=subject_of(item.topic, item.questions))
    topic = f"{TOPIC_LABEL[item.topic]} " if item.topic in TOPIC_LABEL else ""
    url = play_url(item.questions[0], "yt_a")
    desc = c["desc"]
    credits = _credits(item.questions)
    if credits:
        desc += "\n\n사진 출처\n" + "\n".join(credits)
    return [
        f"## A{n + 1} · {topic}{A_LABEL.get(item.format, item.format)} 퀴즈 (`{filename}`, 퀴즈랭크 메인 채널)",
        "",
        *([f"배경음악: {track} (오디오 보관함 곡, 영상에 이미 들어 있어요)", ""] if track else []),
        "제목", _block(c["title"]),
        "설명", _block(desc),
        "해시태그 (설명 맨 아래에 붙이기)", _block(_tags(c["tags"])),
        "고정 댓글 (올린 뒤 직접 달고 고정; Shorts 설명의 링크는 눌러지지 않아요)", _block(c["comment"].format(url=url)),
        "",
    ]


def _b_section(plan: PackPlan, today: date, files: dict[str, str]) -> list[str]:
    song = plan.b[0]
    c = b_copy(today)
    url = play_url(song, "yt_b")

    def label(s: dict) -> str:
        p = song_parts(s)
        return f"{p[0]} - {p[1]}" if p else str(s.get("answer") or "")

    lines = [
        f"## B1 · 노래 맞추기 (`{files['B1']}`, 노래 맞추기 채널)",
        "",
        "붙일 곡 (유튜브 Shorts 앱의 '사운드 추가'에서 검색)", _block(label(song)),
        "- 앱에서 곡 시작 지점을 후렴 쪽으로 맞추고 카운트다운 10초 안에 들리게 하세요.",
        "- 정답 공개는 영상 10초 지점이에요(그 뒤 3초 정답, 2초 마무리, 총 15초).",
        "",
        "제목", _block(c["title"]),
        "설명", _block(c["desc"]),
        "해시태그 (설명 맨 아래에 붙이기)", _block(_tags(c["tags"])),
        "고정 댓글 (올린 뒤 직접 달고 고정)", _block(c["comment"].format(url=url)),
        "",
    ]
    if len(plan.b) > 1 and "B1b" in files:
        lines += [
            f"### 예비 곡 (`{files['B1b']}`)",
            "붙일 곡을 쓸 수 없을 때 이 영상과 곡을 대신 올리세요. 제목·설명·고정 댓글은 위와 같되, 고정 댓글 링크만 아래 것으로 바꾸세요.",
            "",
            "붙일 곡", _block(label(plan.b[1])),
            "고정 댓글 링크", _block(play_url(plan.b[1], "yt_b")),
            "",
        ]
    return lines


def _cm_section(plan: PackPlan, today: date, files: dict[str, str]) -> list[str]:
    cm = plan.cm
    c = cm_copy(cm.ref, today, fallback=cm.fallback)
    url = play_url(cm.questions[0], cm.ref)
    lines = [
        f"## 커뮤니티 글 ({cm.ref})",
        "",
        f"어울리는 곳: {CM_FIT_FALLBACK if cm.fallback else CM_FIT.get(cm.ref, cm.ref)}",
        "- 올리기 전에 그 게시판의 홍보 규칙을 확인하세요(홍보 글이 금지된 곳은 건너뛰세요).",
        "- 하루에 한 곳에만 올리고, 같은 사이트에 이틀 연속으로 올리지 마세요.",
        "",
        "제목", _block(c["title"]),
        "본문 (링크 포함)", _block(c["body"].format(url=url)),
    ]
    credits = _credits(cm.questions)
    if credits:
        lines += ["사진 출처 (본문 끝에 붙이기)", _block("\n".join(credits))]
    lines += [f"이미지: `{files['community']}` 를 글에 첨부하세요.", ""] if "community" in files else [
        "이미지: 이번에는 만들지 못했어요.", ""]
    return lines


def write_pack(day_dir: Path, plan: PackPlan, files: dict[str, str], today: date, short: list[str],
               bgm: dict[str, str] | None = None) -> Path:
    """`day_dir/pack.md` 를 쓰고 경로를 돌려준다.

    files: 논리 이름(`A1`, `A2`, `B1`, `B1b`, `community`) → 실제로 만든 파일 이름. 없는 이름의 영상은 섹션을 만들지 않는다.
    bgm: 배경음악이 들어간 A 영상의 논리 이름 → 곡 파일 이름."""
    a_items = [(i, it) for i, it in enumerate(plan.a) if f"A{i + 1}" in files]
    has_b = bool(plan.b) and "B1" in files
    has_cm = plan.cm is not None and bool(plan.cm.questions)

    out = [f"# 오늘의 홍보 묶음 {today.isoformat()}", "", "## 오늘 할 일", ""]
    for i, _ in a_items:
        out.append(f"- [ ] A{i + 1} 영상을 퀴즈랭크 메인 채널에 올리고 고정 댓글 달기")
    if has_b:
        out.append("- [ ] B1 영상에 곡을 붙여 노래 맞추기 채널에 올리고 고정 댓글 달기")
    if has_cm:
        out.append("- [ ] 커뮤니티 글 한 곳에 올리기 (홍보 규칙 확인)")
    if not (a_items or has_b or has_cm):
        out.append("- 오늘은 올릴 것이 없어요. 아래 부족 사유를 확인하세요.")
    out.append("")

    for i, it in a_items:
        out += _a_section(i, it, today, files[f"A{i + 1}"], (bgm or {}).get(f"A{i + 1}"))
    if has_b:
        out += _b_section(plan, today, files)
    if has_cm:
        out += _cm_section(plan, today, files)
    if short:
        out += ["## 부족 사유", ""] + [f"- {s}" for s in short] + [""]

    day_dir = Path(day_dir)
    day_dir.mkdir(parents=True, exist_ok=True)
    path = day_dir / "pack.md"
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def sync_pack(day_dir: Path, sync_root: Path | None) -> tuple[str | None, str | None]:
    """묶음 폴더를 `<sync_root>/<폴더 이름(YYYYMMDD)>/` 로 복사한다(같은 날 파일은 덮어씀).

    반환: (복사한 경로, None) 성공 / (None, 사유) 건너뜀·실패. 예외는 던지지 않는다."""
    if sync_root is None:
        return None, "PROMO_SYNC_DIR 없음"
    root = Path(sync_root)
    try:
        if not root.is_dir():
            return None, f"동기화 폴더가 없음: {root}"
        dest = root / Path(day_dir).name
        shutil.copytree(day_dir, dest, dirs_exist_ok=True)
        return str(dest), None
    except OSError as e:
        return None, f"복사 실패: {type(e).__name__}"
