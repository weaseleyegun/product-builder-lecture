"""P5 생성 실행 한 번: 기록 동기화 → (자동 공개 중) 점검 의심 퀴즈 내리기 → 건너뛰기 판단 → 주제마다 곡 목록·근거·영상
→ 설명·조립 → 기계 판정 → 올리기 → 기록. 외부 호출(Node CLI·Ollama·Http)은 GenDeps 로 주입한다(테스트는 가짜, 운영은 deps.LocalGenDeps).

실패해도 예외를 밖으로 던지지 않고 GenSummary(status=failed, reason, error)로 돌려준다. 결과는 auto/gen_runs.jsonl 에 한 줄씩 쌓는다
(별칭 실행 기록 auto/runs.jsonl 은 건드리지 않는다). 자동 공개 스위치는 끄기만 한다(켜는 것은 사람이 __main__ enable 로)."""
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Literal, Protocol

from pydantic import BaseModel, Field

from ..auto.audit import SUSPECT, load_audit_state
from ..auto.run import StepFailed
from ..evidence.http import Http
from ..llm.base import LLMClient, LLMFormatError, LLMUnavailable
from ..text import norm
from .describe import write_description_ex
from .evidence import check_song
from .songlist import propose_songs
from .state import (GenEntry, GenState, classify_outcome, disable, load_config, load_state, pending_count,
                    publish_on, save_state, streak)
from .templates import Topic, load_existing, overlaps, pick_topics
from .trends import fetch_trends

QUIZ_SONGS = 30
MAX_TOPICS = 3
MAX_PENDING = 5
PROPOSE_N = 45


class GenDeps(Protocol):
    def now(self) -> datetime: ...
    def llm(self) -> LLMClient: ...
    def http(self) -> Http: ...
    def node(self, cmd: str, payload: Any, out_dir: Path) -> Any: ...
    def targets_file(self) -> Path: ...
    def scrub(self, text: str) -> str: ...


class GenSummary(BaseModel):
    run_id: str
    status: Literal["running", "succeeded", "skipped", "failed"]
    step: str | None = None
    started_at: str
    finished_at: str | None = None
    kind: str
    reason: str | None = None
    topic: dict | None = None
    attempts: list[dict] = Field(default_factory=list)
    quiz_id: str | None = None
    title: str | None = None
    songs: int = 0
    machine_ok: bool | None = None
    machine_why: list[str] = Field(default_factory=list)
    published: bool = False
    streak: int = 0
    pending: int = 0
    unpublished: list[str] = Field(default_factory=list)
    switch_disabled: str | None = None
    unpublish_failed: list[str] = Field(default_factory=list)   # 내려야 하는데 못 내린 퀴즈(n8n 이 알린다)
    error: str | None = None


class _Skip(Exception):
    def __init__(self, status: str, reason: str, error: str | None = None):
        super().__init__(reason)
        self.status, self.reason, self.error = status, reason, error


def _dump(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _succeeded_today(log: Path, kind: str, today: str) -> bool:
    return any(r.get("kind") == kind and r.get("status") == "succeeded" and str(r.get("started_at") or "")[:10] == today
               for r in _read_jsonl(log))


def _artist_index(targets: dict) -> dict[str, str]:
    """정규화한 가수 이름 → 표시 이름. 대상 파일의 곡 가수만 쓴다(같은 정규형이면 먼저 나온 표기)."""
    out: dict[str, str] = {}
    for s in targets.get("songs", []):
        a = str(s.get("artist") or "").strip()
        if norm(a):
            out.setdefault(norm(a), a)
    return out


def _key(artist: str, title: str) -> str:
    return norm(artist) + "|" + norm(title)


def _pick(passing: list[dict]) -> list[dict]:
    """assemble 에 보낼 곡 순서. '확인됨'을 먼저, 그다음 LLM 순서로 고르되 가수(norm)마다 QUIZ_SONGS // 3 곡까지만 둔다
    (이 상한은 예비 곡까지 목록 전체에 걸리므로 최종 초안에서도 지켜진다). 앞 QUIZ_SONGS 곡은 LLM 원래 순서로 두고,
    나머지는 고른 순서대로 뒤에 붙인다 — buildSongDraft 가 제외어·정답 중복으로 곡을 빼면 예비 곡이 채운다."""
    limit = QUIZ_SONGS // 3
    per: dict[str, int] = {}
    ranked = []
    for i in sorted(range(len(passing)), key=lambda i: (passing[i]["verdict"] != "confirmed", i)):
        a = norm(passing[i]["artist"])
        if per.get(a, 0) >= limit:
            continue
        per[a] = per.get(a, 0) + 1
        ranked.append(i)
    return [passing[i] for i in sorted(ranked[:QUIZ_SONGS]) + ranked[QUIZ_SONGS:]]


def screen_topic(deps: GenDeps, llm: LLMClient, http: Http, topic: Topic, topic_dir: Path, counts: dict,
                 gate: bool = True) -> tuple[list[dict], tuple[str, str] | None]:
    """곡 목록 → 근거 1차 → 영상 찾기 → 근거 2차. (통과한 곡들, 실패(단계, 이유) 또는 None).
    gate=True 면 후보·근거·영상 통과가 QUIZ_SONGS 미만일 때 거기서 멈춘다(실행용). gate=False 면 끝까지 센다(측정용).
    기존 퀴즈의 곡은 후보에서 빼지 않는다(재사용은 overlaps 의 50% 규칙만 따른다). counts 에 raw(LLM 이 준 항목 수)·after_dedupe·proposed(가수 상한 뒤)를 나눠 적는다.
    LLMUnavailable·StepFailed 는 위로 올린다."""
    stats: dict = {}
    try:
        cands = propose_songs(llm, topic, set(), n=PROPOSE_N, stats=stats)
    except LLMFormatError as e:
        return [], ("songlist", f"LLM 형식 오류: {e}"[:200])
    counts["raw"], counts["after_dedupe"], counts["proposed"] = stats["raw"], stats["after_dedupe"], len(cands)
    _dump(topic_dir.parent / f"candidates-{topic_dir.name}.json",
          {"raw": stats["raw"], "after_dedupe": stats["after_dedupe"], "format_error": stats["format_error"],
           "responses": stats["responses"], "candidates": [c.model_dump() for c in cands]})
    if gate and len(cands) < QUIZ_SONGS:
        return [], ("songlist", f"후보 {len(cands)}곡 < {QUIZ_SONGS}")

    # 근거 1차: 후보만으로(채널·공개일 없이) 대조해 모순 곡은 영상 찾기 전에 버린다.
    evidence: list[dict] = []
    kept = []
    for c in cands:
        verdict, why = check_song(topic, {"artist": c.artist, "title": c.title, "channel": None, "released": None}, http)
        evidence.append({"key": c.key, "artist": c.artist, "title": c.title, "pass": 1, "verdict": verdict, "why": why})
        if verdict == "contradicted":
            counts["contradicted"] += 1
        else:
            kept.append(c)
    counts["evidence_ok"] = len(kept)
    if gate and len(kept) < QUIZ_SONGS:
        _dump(topic_dir.parent / f"evidence-{topic_dir.name}.json", evidence)
        return [], ("evidence", f"근거 대조 뒤 {len(kept)}곡 < {QUIZ_SONGS}")

    rows = deps.node("resolve", [{"artist": c.artist, "title": c.title} for c in kept], topic_dir) if kept else []
    _dump(topic_dir.parent / f"resolve-{topic_dir.name}.json", rows)
    ok_rows = [r for r in rows if r.get("ok")]
    counts["video_ok"] = len(ok_rows)

    # 근거 2차: 영상 행(채널·공개일)으로 다시 대조. 이 판정이 최종이다.
    passing = []
    for r in ok_rows:
        verdict, why = check_song(topic, r, http)
        evidence.append({"key": _key(r["artist"], r["title"]), "artist": r["artist"], "title": r["title"], "pass": 2,
                         "verdict": verdict, "why": why})
        if verdict == "contradicted":
            counts["contradicted"] += 1
        else:
            passing.append({**r, "verdict": verdict, "evidence": why})
    counts["none"] = sum(1 for p in passing if p["verdict"] == "none")
    _dump(topic_dir.parent / f"evidence-{topic_dir.name}.json", evidence)
    if gate and len(passing) < QUIZ_SONGS:
        return passing, ("video", f"영상·근거 통과 {len(passing)}곡 < {QUIZ_SONGS}")
    return passing, None


def _try_topic(deps: GenDeps, llm: LLMClient, http: Http, topic: Topic, index, topic_dir: Path, attempt: dict) -> dict | None:
    """한 주제로 조립까지. 실패하면 attempt 에 단계·이유를 적고 None. LLMUnavailable·StepFailed 는 위로 올린다."""
    def fail(stage: str, why: str) -> None:
        attempt["stage_failed"], attempt["why"] = stage, why

    passing, failed = screen_topic(deps, llm, http, topic, topic_dir, attempt["counts"])
    if failed:
        fail(*failed)
        return None

    ordered = _pick(passing)
    if len(ordered) < QUIZ_SONGS:
        fail("pick", f"가수당 {QUIZ_SONGS // 3}곡 상한 뒤 {len(ordered)}곡 < {QUIZ_SONGS}")
        return None
    head = ordered[:QUIZ_SONGS]
    description, desc_ok = write_description_ex(llm, topic, [p["title"] for p in head], [p["artist"] for p in head])
    payload: dict = {"title": topic.title, "blurb": topic.blurb,
                     "songs": [{"answer": f"{p['artist']} - {p['title']}", "id": p["video_id"], "dur": p["dur"]} for p in ordered]}
    if desc_ok:   # 걸린 설명은 보내지 않는다: buildSongDraft 가 쓰는 300자 이상 문구가 Worker 검사를 통과한다
        payload["description"] = description
    assembled = deps.node("assemble", payload, topic_dir)
    if not assembled.get("valid"):
        fail("assemble", "; ".join(map(str, assembled.get("errors") or []))[:200] or "조립 검사 실패")
        return None
    # buildSongDraft 가 뺀 곡 대신 예비 곡이 들어갔을 수 있으니, 초안에 실제로 들어간 곡으로 판정·기록한다(영상 ID 는 곡마다 다르다).
    by_vid = {p["video_id"]: p for p in ordered}
    chosen = [by_vid[q["videoId"]] for q in assembled["draft"].get("questions") or [] if q.get("videoId") in by_vid]
    keys = {_key(p["artist"], p["title"]) for p in chosen}
    if overlaps(index, keys):
        fail("overlap", "기존 퀴즈와 곡이 50% 넘게 겹침")
        return None
    return {"chosen": chosen, "keys": keys, "desc_ok": desc_ok, "overlap": False, "draft": assembled["draft"]}


def _machine_verdict(built: dict) -> tuple[bool, list[str]]:
    why = []
    none = sum(1 for p in built["chosen"] if p["verdict"] != "confirmed")
    if none:
        why.append(f"근거 확인 안 된 곡 {none}개")
    if not built["desc_ok"]:
        why.append("설명 검사 실패(틀 문구 사용)")
    if built["overlap"]:
        why.append("기존 퀴즈와 겹침")
    return not why, why


def sync_and_safety(deps, auto_dir: Path, run_dir: Path, kind: str, s: GenSummary,
                    step: Callable[[str], None] = lambda n: None) -> GenState:
    """생성 실행 앞부분(노래·연예인 사진 퀴즈 공통). 기록을 읽어 돌려준다.

    1. 동기화: 모든 생성 퀴즈의 현재 상태로 사람 결과를 다시 가린다(as_is 였던 것도 나중에 고치거나 내릴 수 있다).
       자동 공개한 퀴즈를 사람이 고치거나 내리면 그 종류의 자동 공개 스위치를 끈다.
    2. 안전망: 스위치 상태와 상관없이, 이 종류(kind)로 자동 공개한 퀴즈 중 점검 의심이 열린 문제가 있는 것을 내린다."""
    state_path, config_path = auto_dir / "generate_state.json", auto_dir / "generate_config.json"
    step("sync")
    state = load_state(state_path)
    rows: dict[str, dict] = {}
    if state.entries:
        rows = {r["id"]: r for r in deps.node("status", [e.quiz_id for e in state.entries], run_dir / "sync")}
    for e in state.entries:
        row = rows.get(e.quiz_id)
        if row is None:
            continue
        if not e.snapshot and row.get("found") and row.get("status") == "draft":
            e.snapshot = list(row.get("questions") or [])   # 생성 때 스냅샷을 못 읽었으면 아직 손대지 않은 초안에서 채운다
        new = classify_outcome(e, row)
        if new != e.outcome:
            old, e.outcome, e.outcome_at = e.outcome, new, deps.now().isoformat(timespec="seconds")
            bad = ("edited", "rejected")
            if (e.auto_published and new in bad and old not in bad
                    and publish_on(load_config(config_path), e.kind)):
                reason = f"자동 공개 퀴즈 {e.quiz_id} 가 {old} → {new}"
                disable(config_path, e.kind, reason)
                s.switch_disabled = reason
    save_state(state_path, state)

    step("safety")
    audit = load_audit_state(auto_dir / "audit_state.json")
    open_ids = {qid for qid, r in audit.items() if r.get("verdict") in SUSPECT}
    for e in state.entries:
        row = rows.get(e.quiz_id) or {}
        if e.kind != kind or not e.auto_published or row.get("status") != "published":
            continue
        if {str(q.get("id")) for q in row.get("questions") or []} & open_ids:
            try:
                ok = bool(deps.node("unpublish", {"id": e.quiz_id, "reason": "audit"}, run_dir / "safety").get("ok"))
            except Exception:  # noqa: BLE001 — 하나를 못 내려도 실행은 계속하고 unpublish_failed 로 알린다
                ok = False
            (s.unpublished if ok else s.unpublish_failed).append(e.quiz_id)
    return state


def run_generate(deps: GenDeps, *, runs_dir: Path, run_id: str, kind: str = "song_quiz", force: bool = False,
                 progress: Callable[[str], None] = lambda s: None) -> GenSummary:
    runs_dir = Path(runs_dir)
    auto_dir = runs_dir / "auto"
    state_path, config_path = auto_dir / "generate_state.json", auto_dir / "generate_config.json"
    log_path = auto_dir / "gen_runs.jsonl"
    run_dir = runs_dir / run_id
    scrub = deps.scrub
    s = GenSummary(run_id=run_id, status="running", kind=kind, started_at=deps.now().isoformat(timespec="seconds"))

    def step(name: str) -> None:
        s.step = name
        progress(name)

    state = None
    try:
        state = sync_and_safety(deps, auto_dir, run_dir, kind, s, step)

        # 3. 건너뛰기
        step("skip")
        if not force and _succeeded_today(log_path, kind, deps.now().date().isoformat()):
            raise _Skip("skipped", "already_today")
        if pending_count(state, kind) >= MAX_PENDING:
            raise _Skip("skipped", "pending_backlog")

        # 4. 주제
        step("topics")
        targets_path = deps.targets_file()  # 부모 LocalDeps 의 targets_path 속성과 이름이 겹치지 않게
        targets = json.loads(Path(targets_path).read_text(encoding="utf-8"))
        extra_titles = {e.title for e in state.entries} | {str(v.get("quiz_title")) for v in targets.get("videos", []) if v.get("quiz_title")}
        index = load_existing(targets_path, extra_titles, {e.quiz_id: set(e.song_keys) for e in state.entries})
        http = deps.http()
        today = deps.now().date()
        topics = pick_topics(index, fetch_trends(http, today), _artist_index(targets), today, n=MAX_TOPICS)
        _dump(run_dir / "topics.json", [t.model_dump() for t in topics])
        if not topics:
            raise _Skip("skipped", "no_topic")

        llm = deps.llm()
        created = None
        for i, t in enumerate(topics[:MAX_TOPICS], 1):
            step(f"topic{i}")
            attempt = {"title": t.title, "stage_failed": None, "why": None,
                       "counts": {"raw": 0, "after_dedupe": 0, "proposed": 0, "evidence_ok": 0, "contradicted": 0,
                                  "none": 0, "video_ok": 0}}
            s.attempts.append(attempt)
            built = _try_topic(deps, llm, http, t, index, run_dir / str(i), attempt)
            if built is None:
                continue

            # 5. 기계 판정
            step("verdict")
            machine_ok, machine_why = _machine_verdict(built)
            _dump(run_dir / "draft.json", built["draft"])
            _dump(run_dir / "verdict.json", {"topic": t.title, "machine_ok": machine_ok, "machine_why": machine_why,
                                              "songs": [{"artist": p["artist"], "title": p["title"], "video_id": p["video_id"],
                                                         "verdict": p["verdict"], "evidence": p["evidence"]} for p in built["chosen"]]})

            # 6. 올리기: 대기열 가득은 그날 건너뛰기, 중복·오류는 다음 주제로
            step("submit")
            publish = publish_on(load_config(config_path), kind) and machine_ok
            res = deps.node("submit", {"draft": built["draft"], "publish": publish}, run_dir / str(i))
            if res.get("status") == "queue_full":
                raise _Skip("skipped", "queue_full")
            if res.get("status") != "created":
                attempt["stage_failed"] = "submit"
                attempt["why"] = str(res.get("status") or "error") + ("" if res.get("status") == "duplicate" else f" HTTP {res.get('http')}")
                continue
            created = (t, built, machine_ok, machine_why, publish, res)
            break
        if created is None:
            raise _Skip("failed", "topics_failed", "; ".join(f"{a['title']}: {a['stage_failed']} ({a['why']})" for a in s.attempts)[:500])

        topic, built, s.machine_ok, s.machine_why, publish, res = created
        s.topic, s.title = topic.model_dump(), topic.title
        s.songs = len(built["draft"].get("questions") or [])
        s.quiz_id, s.published = str(res["id"]), bool(publish and res.get("published"))
        entry = GenEntry(quiz_id=s.quiz_id, kind=kind, title=topic.title, created_at=deps.now().isoformat(timespec="seconds"),
                         machine_ok=s.machine_ok, machine_why=s.machine_why, auto_published=s.published,
                         song_keys=sorted(built["keys"]))
        state.entries.append(entry)
        save_state(state_path, state)   # 스냅샷을 읽다 실패해도 만든 초안은 기록에 남긴다(다음 동기화가 채운다)
        step("snapshot")
        try:
            snap = deps.node("status", [s.quiz_id], run_dir / "snapshot")
            entry.snapshot = list((snap[0] if snap else {}).get("questions") or [])
            save_state(state_path, state)
        except Exception as e:  # noqa: BLE001 — 초안은 이미 만들었으므로 실행은 성공이다. 스냅샷은 다음 동기화가 초안에서 채운다
            s.error = scrub(f"snapshot: {type(e).__name__}: {e}")[:500]
        s.status = "succeeded"
    except _Skip as e:
        s.status, s.reason, s.error = e.status, e.reason, e.error
    except LLMUnavailable as e:
        s.status, s.reason, s.error = "failed", "llm_unavailable", scrub(f"{e}")[:500]
    except StepFailed as e:
        s.status, s.step, s.error = "failed", e.step, scrub(e.detail)[:500]
    except Exception as e:  # noqa: BLE001 — 어떤 오류든 실행 기록과 알림으로 남긴다
        s.status, s.error = "failed", scrub(f"{type(e).__name__}: {e}")[:500]

    if state is not None:
        s.streak = streak(state, kind, deps.now())
        s.pending = pending_count(state, kind)
    s.finished_at = deps.now().isoformat(timespec="seconds")
    auto_dir.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(s.model_dump_json() + "\n")
    return s


# n8n '생성 결과 판단' 노드의 REASONS 와 같은 문구(노래 퀴즈가 건너뛰었을 때 사유 칸에 사진 퀴즈 줄을 함께 싣기 위해)
SONG_REASONS_KO = {
    "already_today": "오늘 이미 만들어서 쉬었어요",
    "pending_backlog": "검토 대기 초안이 5개라서 쉬었어요. 관리자 화면에서 먼저 처리해 주세요",
    "queue_full": "관리자 초안 대기열이 가득 차서 쉬었어요",
    "no_topic": "고를 만한 주제가 없었어요",
    "topics_failed": "주제 3개가 모두 실패했어요",
    "llm_unavailable": "Ollama 에 연결하지 못했어요",
}
CELEB_REASONS_KO = {
    "not_due": "이틀에 한 번만 만들어요",
    "disabled": "생성 스위치가 꺼져 있어요",
    "no_person_model": "사람 누끼 모델이 없어요",
    "pending_backlog": "검토 대기 초안이 많아요",
    "queue_full": "관리자 초안 대기열이 가득 찼어요",
    "topics_failed": "세 주제 모두 실패",
}
QUIET_CELEB = {"not_due", "disabled"}


def celeb_note(c: GenSummary) -> str:
    """디스코드 알림에 넣을 연예인 사진 퀴즈 한 줄."""
    if c.status == "succeeded":
        return f"📸 사진 퀴즈: {'공개' if c.published else '초안(검토 필요)'} {c.title} ({c.quiz_id})"
    why = CELEB_REASONS_KO.get(c.reason or "", c.reason or "-")
    if c.status == "skipped":
        return f"📸 사진 퀴즈: 건너뜀({why})"
    return f"📸 사진 퀴즈 실패: {why}" + (f" · {c.error[:200]}" if c.error else "")


def attach_celeb(song: GenSummary, c: GenSummary) -> None:
    """n8n 워크플로를 바꾸지 않고 알림에 보이게 노래 요약에 싣는다(gen_runs.jsonl 의 노래 줄은 이미 써서 바뀌지 않는다).
    알림이 그리는 칸: 성공·실패는 error('참고:'/'오류:'), 건너뜀은 reason('사유:'), 그리고 모든 경우 unpublished·unpublish_failed·switch_disabled.
    노래가 already_today 이고 사진도 조용히 건너뛰었으면(not_due·disabled) 그대로 둬서 n8n 이 알림을 보내지 않게 한다."""
    song.unpublished += [q for q in c.unpublished if q not in song.unpublished]
    song.unpublish_failed += [q for q in c.unpublish_failed if q not in song.unpublish_failed]
    if c.switch_disabled:
        song.switch_disabled = "; ".join(x for x in (song.switch_disabled, c.switch_disabled) if x)
    note = celeb_note(c)
    if song.status == "skipped":
        if song.reason == "already_today" and c.status == "skipped" and c.reason in QUIET_CELEB:
            return
        song.reason = f"{SONG_REASONS_KO.get(song.reason or '', song.reason or '-')}\n{note}"
    else:
        song.error = "\n".join(x for x in (song.error, note) if x)


def run_daily(deps, *, runs_dir: Path, run_id: str, force: bool = False,
              progress: Callable[[str], None] = lambda s: None) -> GenSummary:
    """매일 생성 한 번(POST /generate kind=song_quiz): 노래 퀴즈 → 연예인 사진 퀴즈. 둘은 서로 독립이다.
    연예인 사진 퀴즈는 run_id 뒤에 -celeb 을 붙여 gen_runs.jsonl 에 kind=celeb_photo_quiz 로 따로 한 줄 남기고,
    그 결과 한 줄을 돌려주는 노래 요약에 실어 n8n 디스코드 알림에 보이게 한다(attach_celeb). 노래 쪽이 예외를 던져도 연예인 쪽은 돈다."""
    from . import celeb
    song = None
    try:
        song = run_generate(deps, runs_dir=runs_dir, run_id=run_id, kind="song_quiz", force=force, progress=progress)
    finally:
        try:
            c = celeb.run_celeb(deps, runs_dir=runs_dir, run_id=f"{run_id}-celeb", progress=progress)
        except Exception as e:  # noqa: BLE001 — run_celeb 은 보통 던지지 않는다. 던지면 실패 한 줄만 남긴다
            now = datetime.now().isoformat(timespec="seconds")
            c = GenSummary(run_id=f"{run_id}-celeb", status="failed", kind=celeb.CELEB, started_at=now, finished_at=now,
                           error=f"{type(e).__name__}: {e}"[:500])
            auto_dir = Path(runs_dir) / "auto"
            auto_dir.mkdir(parents=True, exist_ok=True)
            with (auto_dir / "gen_runs.jsonl").open("a", encoding="utf-8") as f:
                f.write(c.model_dump_json() + "\n")
        if song is not None:
            attach_celeb(song, c)
    return song
