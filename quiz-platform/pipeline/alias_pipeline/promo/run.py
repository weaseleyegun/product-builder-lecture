"""P6 홍보 실행 한 번: 하루 1회 확인 → 소재(pool) → 출처 통계(refstats) → 고르기 → 사진 → 영상 → 카드 → pack.md
→ 상태 저장 → 동기화 폴더 복사 → `auto/promo_runs.jsonl` 에 한 줄.

외부 호출(Node CLI·Http)은 PromoDeps 로 주입한다(테스트는 가짜, 운영은 promo.deps.LocalPromoDeps).
실패해도 예외를 밖으로 던지지 않고 PromoSummary(status=failed, reason, error)로 돌려준다.
별칭·생성 기록(`runs.jsonl`, `gen_runs.jsonl`, `generate_state.json`)은 읽기만 하거나 건드리지 않는다."""
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Literal, Protocol

from PIL import Image
from pydantic import BaseModel, Field

from ..auto.audit import SUSPECT, load_audit_state
from ..auto.run import StepFailed
from ..generate.state import _write_atomic, load_state as load_gen_state
from .assets import _safe, fetch_images
from .bgm import add_bgm, list_tracks, pick_track
from .hooks import hook_for, real_rate
from .models import best_mask, quiz_type
from .pack import sync_pack, write_pack
from .pick import PHOTO_FORMATS, REUSE_DAYS, AItem, CmItem, PackPlan, load_deny, load_emoji_table, pick_pack
from .render import A_Q_SEC, END_SEC, load_fonts, render_a, render_b, render_card
from .state import PromoState, load_state, save_state
from .theme import theme_for
from .topics import subject_of
from .upload import auto_upload

PHOTO_RETRIES = 5   # 사진을 못 받은 문제를 빼고 다시 고르는 횟수
OUTPUTS = ("A1.mp4", "A2.mp4", "B1.mp4", "B1b.mp4", "community.png", "pack.md")


class PromoDeps(Protocol):
    repo: Path

    def now(self) -> datetime: ...
    def node(self, cmd: str, payload: Any, out_dir: Path) -> Any: ...   # scripts/promo_pool.mjs
    def http(self) -> Any: ...
    def scrub(self, text: str) -> str: ...
    def promo_env(self) -> dict[str, str]: ...   # PROMO_FONT, PROMO_EMOJI_FONT, PROMO_SYNC_DIR, PROMO_AUTO_UPLOAD (환경변수 → .dev.vars)
    # 선택: youtube() — 자동 업로드용 YouTube 서비스(브라우저 로그인 없이). 없으면 자동 업로드를 하지 않는다.
    # 선택: cutter() — 누끼 함수 (모델 이름, 사진) -> 마스크, depth() — 깊이 함수 사진 -> 깊이 지도. 없으면 None.


class PromoSummary(BaseModel):
    run_id: str
    status: Literal["running", "succeeded", "skipped", "failed"]
    step: str | None = None
    started_at: str
    finished_at: str | None = None
    reason: str | None = None
    day_dir: str | None = None
    videos: list[str] = Field(default_factory=list)   # 파일 이름
    community: str | None = None                      # 커뮤니티 글 ref
    short: list[str] = Field(default_factory=list)    # 부족 사유
    synced_to: str | None = None
    notes: list[str] = Field(default_factory=list)    # 실행은 성공했지만 알릴 것(refstats 실패, 동기화 건너뜀)
    uploads: list[dict] = Field(default_factory=list) # 퀴즈랭크 Quiz-Rank 자동 업로드 결과(PROMO_AUTO_UPLOAD=1 일 때)
    error: str | None = None


class _Stop(Exception):
    def __init__(self, status: str, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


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


def _succeeded_today(log: Path, st: PromoState, today: str) -> bool:
    return st.last_success_day == today or any(
        r.get("status") == "succeeded" and str(r.get("started_at") or "")[:10] == today for r in _read_jsonl(log))


def todays_p5_quiz(gen_state_path: Path, today: date) -> str | None:
    """그날 P5 가 공개한 퀴즈 id(자동 공개됐거나 사람이 공개해 결과가 as_is/edited). 여럿이면 마지막 것."""
    try:
        entries = load_gen_state(gen_state_path).entries
    except (OSError, ValueError):
        return None
    hits = [e for e in entries if e.created_at[:10] == today.isoformat()
            and (e.auto_published or e.outcome in ("as_is", "edited"))]
    return hits[-1].quiz_id if hits else None


def _prune(used: dict[str, str], today: date) -> dict[str, str]:
    """REUSE_DAYS 보다 오래된 기록은 지운다(읽을 수 없는 날짜는 남긴다: 고르기가 쓴 것으로 본다)."""
    out = {}
    for qid, day in used.items():
        try:
            if (today - date.fromisoformat(day)).days > REUSE_DAYS:
                continue
        except ValueError:
            pass
        out[qid] = day
    return out


def _photo_questions(plan: PackPlan) -> list[dict]:
    qs = [q for it in plan.a if it.format in PHOTO_FORMATS for q in it.questions]
    if plan.cm:
        qs += [q for q in plan.cm.questions if q.get("kind") == "photo"]
    return qs


def _upload_a(s: PromoSummary, day_dir: Path, names: list[str], now: datetime,
              factory: Callable[[], Any], scrub: Callable[[str], str]) -> None:
    """A 영상을 퀴즈랭크 Quiz-Rank 에 예약 공개로 올리고, 링크·고정 댓글·실패를 알림(notes)에 적는다.
    업로드가 실패해도 묶음 실행은 성공으로 둔다(파일은 그대로 있어 직접 올릴 수 있다)."""
    try:
        res = auto_upload(day_dir, names, now, factory, scrub=scrub)
    except Exception as e:  # noqa: BLE001
        s.notes.append(scrub(f"유튜브 업로드 실패: {type(e).__name__}: {e}")[:300])
        return
    s.uploads = res
    if any(r.get("login_needed") for r in res):
        s.notes.append("유튜브 로그인 필요: 업로드하지 못했어요. pipeline 폴더에서 "
                       "`.venv\\Scripts\\python.exe -m alias_pipeline.promo.upload --login` 실행 후 "
                       "`--day YYYYMMDD --item A1` 으로 올려 주세요")
    for r in res:
        n = r["name"]
        if r.get("ok"):
            when = r.get("publish_at")
            how = f"{when[11:16]} 공개 예약" if when else "바로 공개"
            tag = " (이미 올림)" if r.get("skipped") else ""
            s.notes.append(f"{n} 유튜브 업로드{tag}: {r.get('url')} ({how})")
            if not r.get("skipped") and r.get("comment"):
                s.notes.append(f"{n} 고정 댓글: {r['comment']}"[:300])
        elif not r.get("login_needed"):
            s.notes.append(scrub(f"{n} 유튜브 업로드 실패: {r.get('error')}")[:300])


def run_promo(deps: PromoDeps, *, runs_dir: Path, run_id: str, force: bool = False,
              progress: Callable[[str], None] = lambda s: None, deadline_s: int = 1800) -> PromoSummary:
    runs_dir = Path(runs_dir)
    auto_dir = runs_dir / "auto"
    log_path, state_path = auto_dir / "promo_runs.jsonl", auto_dir / "promo_state.json"
    run_dir = runs_dir / run_id
    scrub = deps.scrub
    started = deps.now()
    s = PromoSummary(run_id=run_id, status="running", started_at=started.isoformat(timespec="seconds"))

    def step(name: str) -> None:
        if (deps.now() - started).total_seconds() > deadline_s:
            raise _Stop("failed", "timeout")
        s.step = name
        progress(name)

    try:
        step("skip")
        today = started.date()
        st = load_state(state_path)
        if not force and _succeeded_today(log_path, st, today.isoformat()):
            raise _Stop("skipped", "already_today")

        step("pool")
        pool = deps.node("pool", {}, run_dir)
        questions = pool.get("questions") if isinstance(pool, dict) else None
        if not isinstance(questions, list):
            raise StepFailed("pool", "소재 응답에 questions 목록이 없음")

        step("refstats")
        try:
            stats = deps.node("refstats", {}, run_dir)
            _write_atomic(auto_dir / "ref_stats.json", stats)
        except Exception as e:  # noqa: BLE001 — 출처 통계는 리포트용이다. 실패해도 묶음은 만든다
            s.notes.append(scrub(f"refstats 실패: {type(e).__name__}: {e}")[:300])

        step("pick")
        content = Path(deps.repo) / "content" / "promo"
        deny, table = load_deny(content / "deny_artists.json"), load_emoji_table(content / "emoji_songs.json")
        suspects = {qid for qid, r in load_audit_state(auto_dir / "audit_state.json").items()
                    if r.get("verdict") in SUSPECT}
        prefer = todays_p5_quiz(auto_dir / "generate_state.json", today)
        day_dir = Path(deps.repo) / "docs" / "private" / "promo" / today.strftime("%Y%m%d")
        cache_dir = Path(deps.repo) / "docs" / "private" / "promo" / ".cache"

        # 사진: 못 받은 문제는 빼고 다시 고른다(고르기는 순수 함수라 같은 입력이면 같은 결과).
        bad_photos: set[str] = set()
        by_qid: dict[str, Path] = {}
        for _ in range(PHOTO_RETRIES + 1):
            plan = pick_pack(questions, st, today, suspects | bad_photos, deny, table, prefer)
            step("photos")
            need = [q for q in _photo_questions(plan) if q["question_id"] not in by_qid]
            if not need:
                break
            got, failed = fetch_images(deps.http(), need, cache_dir)
            by_qid.update(got)
            if not failed:
                break
            bad_photos |= set(failed)
            step("pick")
        if bad_photos:
            s.notes.append(f"사진을 받지 못해 뺀 문제 {len(bad_photos)}개")
        # 쓸 사진 문제는 render 가 찾는 키(video_id = 사진 주소)로 넘긴다.
        images = {q["video_id"]: by_qid[q["question_id"]]
                  for q in _photo_questions(plan) if q["question_id"] in by_qid}
        short = list(plan.short)
        s.notes += plan.notes   # 주제를 대신한 일("A2 주제 음식: 문제가 모자라 명소로 대신")

        day_dir.mkdir(parents=True, exist_ok=True)
        for name in OUTPUTS:   # 같은 날 다시 돌리면(--force) 지난 결과를 섞지 않는다
            (day_dir / name).unlink(missing_ok=True)
        s.day_dir = str(day_dir)
        env = deps.promo_env()
        fonts = load_fonts(env)
        # A 영상 배경음악: 폴더가 비어 있으면 무음으로 두고 알린다(실행은 성공)
        bgm_dir = Path(env["PROMO_BGM_DIR"]) if env.get("PROMO_BGM_DIR") else day_dir.parent / "bgm"
        tracks = list_tracks(bgm_dir)
        bgm: dict[str, str] = {}
        files: dict[str, str] = {}

        def attempt(out: Path, draw: Callable[[], Any], label: str) -> bool:
            try:
                draw()
                return True
            except Exception as e:  # noqa: BLE001 — 한 항목이 실패해도 나머지는 만든다
                out.unlink(missing_ok=True)
                short.append(scrub(f"{label} 만들기 실패: {type(e).__name__}: {e}")[:300])
                return False

        loaded: dict[str, Any] = {}   # 누끼·깊이 함수는 무거워 한 번만(처음 필요할 때) 불러온다

        def model(kind: str):
            if kind not in loaded:
                factory = getattr(deps, kind, None)
                try:
                    loaded[kind] = factory() if factory else None
                except Exception:  # noqa: BLE001
                    loaded[kind] = None
            return loaded[kind]

        def cached_png(path: Path) -> Image.Image | None:
            if not path.exists():
                return None
            try:
                with Image.open(path) as im:
                    return im.convert("L")
            except Exception:  # noqa: BLE001 — 깨진 캐시는 다시 만든다
                return None

        def silhouette_masks(it: AItem) -> dict[str, Image.Image] | None:
            """문제마다 원본 사진에서 오린 마스크(video_id 키). 하나라도 못 쓰면 None. 캐시: .cache/<id>.mask.png

            퀴즈 종류(애니·사람·일반)별 후보 모델을 모두 돌려 점수가 가장 높은 마스크를 쓴다."""
            masks: dict[str, Image.Image] = {}
            for q in it.questions:
                cache = cache_dir / f"{_safe(q['question_id'])}.mask.png"
                m = cached_png(cache)
                if m is None:
                    cut = model("cutter")
                    if cut is None:
                        return None
                    try:
                        with Image.open(by_qid[q["question_id"]]) as im:
                            got = best_mask(cut, im.convert("RGB"), quiz_type(q.get("quiz_title")))
                        if got is None:
                            return None
                        m = got[1]
                        m.save(cache, "PNG")
                    except Exception:  # noqa: BLE001
                        return None
                masks[q["video_id"]] = m
            return masks

        def depth_maps(it: AItem) -> dict[str, Image.Image]:
            """사진 문제마다 원본 사진의 깊이 지도(video_id 키). 못 만든 문제는 빠진다(그 문제는 3D 줌 없음).
            캐시: .cache/<id>.depth.png"""
            out: dict[str, Image.Image] = {}
            for q in it.questions:
                cache = cache_dir / f"{_safe(q['question_id'])}.depth.png"
                d = cached_png(cache)
                if d is None:
                    fn = model("depth")
                    if fn is None:
                        return out
                    try:
                        with Image.open(by_qid[q["question_id"]]) as im:
                            d = fn(im.convert("RGB")).convert("L")
                        d.save(cache, "PNG")
                    except Exception:  # noqa: BLE001
                        continue
                out[q["video_id"]] = d
            return out

        # A 영상: 만든 순서대로 A1, A2 (실패한 자리는 다음 영상이 쓴다)
        made_a: list[AItem] = []
        for it in plan.a:
            step("video_a")
            if it.format in PHOTO_FORMATS and any(q["video_id"] not in images for q in it.questions):
                short.append(f"A {it.format}: 사진이 없어 건너뜀")
                continue
            name = f"A{len(made_a) + 1}"
            out = day_dir / f"{name}.mp4"
            k = len(made_a)   # 만든 순서(0=A1, 1=A2)로 테마·자극 문구를 정한다
            final: list[AItem] = [it]

            def draw_a(it=it, k=k, out=out, final=final):
                masks = None
                if it.format == "silhouette":   # 오려 내기: 하나라도 못 하면 같은 문제로 모자이크
                    masks = silhouette_masks(it)
                    if masks is None:
                        s.notes.append("A silhouette: 실루엣 오려 내기 실패 → 모자이크로 대신")
                        it = it.model_copy(update={"format": "mosaic"})
                final[0] = it
                depths = depth_maps(it) if it.format in PHOTO_FORMATS else None
                theme = theme_for(today, k)
                hook = hook_for(it.format, today, k, real_rate(it.questions[0]),
                                subject=subject_of(it.topic, it.questions))
                render_a(it, out, fonts, images, theme, hook, masks, depths=depths)

            ok = attempt(out, draw_a, f"A {it.format} 영상")
            it = final[0]
            if ok:
                made_a.append(it)
                files[name] = out.name
                track = pick_track(tracks, today, len(made_a) - 1)
                if track is not None:
                    try:
                        add_bgm(out, track, len(it.questions) * A_Q_SEC + 2 * END_SEC)
                        bgm[name] = track.name
                    except Exception as e:  # noqa: BLE001 — 음악이 안 들어가도 무음 영상은 쓴다
                        s.notes.append(scrub(f"{name} 배경음악 넣기 실패(무음으로 둠): {type(e).__name__}: {e}")[:300])
        if made_a and not tracks:
            s.notes.append(f"배경음악 없음: {bgm_dir.name} 폴더에 곡이 없어 A 영상을 무음으로 만듦")

        # B 영상: 본곡 → B1, 예비 곡 → B1b (본곡이 실패하면 예비 곡이 B1)
        made_b: list[dict] = []
        for song in plan.b:
            step("video_b")
            name = "B1" if not made_b else "B1b"
            out = day_dir / f"{name}.mp4"
            if attempt(out, lambda: render_b(song, out, fonts, theme_for(today, 2)), "B 영상"):
                made_b.append(song)
                files[name] = out.name

        # 커뮤니티 카드: 연도 문제는 카드가 그릴 수 없어 빼고, 사진이 없는 사진 문제도 뺀다
        made_cm: CmItem | None = None
        if plan.cm:
            step("card")
            qs = [q for q in plan.cm.questions if q.get("kind") != "year"
                  and not (q.get("kind") == "photo" and q.get("video_id") not in images)]
            if len(qs) < len(plan.cm.questions):
                short.append(f"커뮤니티 {plan.cm.ref}: 카드에 넣을 수 없는 문제 {len(plan.cm.questions) - len(qs)}개를 뺌")
            out = day_dir / "community.png"
            if qs and attempt(out, lambda: render_card(qs, out, fonts, images), "커뮤니티 카드"):
                made_cm = CmItem(ref=plan.cm.ref, questions=qs, fallback=plan.cm.fallback)
                files["community"] = out.name

        made = plan.model_copy(update={"a": made_a, "b": made_b, "cm": made_cm})
        s.videos = [files[k] for k in ("A1", "A2", "B1", "B1b") if k in files]
        s.community = made_cm.ref if made_cm else None
        s.short = short
        if not (made_a or made_b or made_cm):
            raise _Stop("failed", "no_material")

        step("pack")
        write_pack(day_dir, made, files, today, short, bgm=bgm)

        step("state")   # 이 뒤로는 시간 상한을 보지 않는다(상태와 기록이 어긋나지 않게)
        used = _prune(dict(st.used), today)
        for q in [q for it in made_a for q in it.questions] + made_b + (made_cm.questions if made_cm else []):
            used[q["question_id"]] = today.isoformat()
        save_state(state_path, PromoState(used=used, next_a=plan.next_a, next_cm=plan.next_cm,
                                          last_success_day=today.isoformat()))
        s.status = "succeeded"

        s.step = "sync"
        progress("sync")
        env = deps.promo_env()
        root = env.get("PROMO_SYNC_DIR") or None
        s.synced_to, why = sync_pack(day_dir, Path(root) if root else None)
        if why:
            s.notes.append(scrub(f"동기화 건너뜀: {why}")[:300])

        a_names = [k for k in ("A1", "A2") if k in files]
        factory = getattr(deps, "youtube", None)
        if a_names and factory and str(env.get("PROMO_AUTO_UPLOAD", "")).lower() in ("1", "true", "on", "yes"):
            s.step = "upload"
            progress("upload")
            _upload_a(s, day_dir, a_names, deps.now().astimezone(), factory, scrub)
    except _Stop as e:
        s.status, s.reason = e.status, e.reason
    except StepFailed as e:
        s.status, s.step, s.error = "failed", e.step, scrub(e.detail)[:500]
    except Exception as e:  # noqa: BLE001 — 어떤 오류든 실행 기록과 알림으로 남긴다
        s.status, s.error = "failed", scrub(f"{type(e).__name__}: {e}")[:500]

    s.finished_at = deps.now().isoformat(timespec="seconds")
    auto_dir.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(s.model_dump_json() + "\n")
    return s
