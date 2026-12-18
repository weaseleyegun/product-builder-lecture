import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from alias_pipeline.generate.state import GenEntry, GenState, save_state as save_gen_state
from alias_pipeline.promo import run as promo_run
from alias_pipeline.promo.run import run_promo
from alias_pipeline.promo.state import PromoState, load_state, save_state

NOW = datetime(2026, 12, 17, 6, 0, 0)
SECRET = "SECRET-TOKEN-123"
TABLE = [{"artist": "트와이스", "title": "Fancy", "emoji": "🎵🎶💃"}]


def song(qid, quiz, answer, play=1, title="노래 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": None,
            "play_count": play, "answer": answer, "question_text": None, "explanation": None,
            "video_id": "abcdefghijk", "options": None, "kind": "song"}


def year(qid, quiz, title="Gee", y="2009", opts=("2007", "2009", "2010", "2012")):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": "K-POP 발매 연도 맞추기", "reveal_mode": None,
            "play_count": 1, "answer": y, "question_text": "이 곡이 발매된 해는?",
            "explanation": f"소녀시대 - {title}은(는) {y}년에 발매되었습니다.", "video_id": "abcdefghijk",
            "options": [{"text": o, "isCorrect": o == y} for o in opts], "kind": "year"}


def photo(qid, quiz, title="한국 음식 사진 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": "zoom",
            "play_count": 1, "answer": "찜닭", "question_text": "이 음식의 이름은?",
            "explanation": "정답은 찜닭입니다. 이미지: X, CC BY 2.0", "video_id": f"https://x/storage/{qid}.jpg",
            "options": None, "kind": "photo"}


def text_q(qid, quiz, title="애니 캐릭터 출신 작품 퀴즈"):
    return {"question_id": qid, "quiz_id": quiz, "quiz_slug": None, "quiz_title": title, "reveal_mode": None,
            "play_count": 1, "answer": "원피스", "question_text": "루피가 나오는 작품은?", "explanation": None,
            "video_id": None, "options": None, "kind": "other"}


HANGUL = ["벚꽃 엔딩", "좋은 날", "밤편지", "사건의 지평선", "아무노래", "라일락", "다시 만난 세계", "하루하루",
          "가시", "거짓말", "눈의 꽃", "사랑했지만"]


CELEB_TITLE = "남자 아이돌 얼굴 블러 퀴즈"
CELEB_DAY = datetime(2026, 12, 18, 6, 0, 0)   # A1 = 연예인 사진, 그날 첫 형식 = 실루엣


def big_pool(photos=6):
    """NOW(12-17): A1 = K-POP 노래(연도, 퀴즈 qy), A2 = 동물·애니·연예인 사진이 없어 음식 사진으로 대신."""
    pool = [song(f"h{i}", f"qh{i}", f"가수{i} - {t}", play=10 + i) for i, t in enumerate(HANGUL)]
    pool += [year(f"y{i}", "qy", title=f"곡{i}") for i in range(4)]
    pool += [photo(f"p{i}", f"qp{i}") for i in range(photos)]
    return pool


def a_only_short_pool():
    """A 는 하나도 못 만든다(영어 곡명·이모지 표 밖), B 는 2곡, 커뮤니티는 cm_anime 글 문제."""
    pool = [song(f"s{i}", f"qs{i}", f"Artist{i} - English Song {i}") for i in range(3)]
    pool += [text_q(f"t{i}", f"qt{i}") for i in range(3)]
    return pool


class FakeDeps:
    def __init__(self, tmp: Path, pool, *, refstats=None, refstats_error=None, pool_error=None, env=None,
                 cutter=None, depth=None):
        self.repo = tmp / "repo"
        content = self.repo / "content" / "promo"
        content.mkdir(parents=True, exist_ok=True)
        (content / "deny_artists.json").write_text("[]", encoding="utf-8")
        (content / "emoji_songs.json").write_text(json.dumps(TABLE, ensure_ascii=False), encoding="utf-8")
        self.pool, self.pool_error = pool, pool_error
        self.refstats = refstats if refstats is not None else {"generated_at": "x", "rows": []}
        self.refstats_error = refstats_error
        self.env = env or {}
        self.clock = NOW
        self.calls: list[str] = []
        self._cutter, self.cutter_loads = cutter, 0
        self._depth, self.depth_loads = depth, 0

    def now(self) -> datetime:
        return self.clock

    def node(self, cmd, payload, out_dir):
        self.calls.append(cmd)
        if cmd == "pool":
            if self.pool_error:
                raise RuntimeError(self.pool_error)
            return {"generated_at": "2026-12-17T00:00:00Z", "questions": self.pool}
        if cmd == "refstats":
            if self.refstats_error:
                raise RuntimeError(self.refstats_error)
            return self.refstats
        raise AssertionError(cmd)

    def http(self):
        return object()

    def scrub(self, text: str) -> str:
        return text.replace(SECRET, "***")

    def promo_env(self) -> dict:
        return dict(self.env)

    def youtube(self):
        return "svc"

    def cutter(self):
        self.cutter_loads += 1
        return self._cutter

    def depth(self):
        self.depth_loads += 1
        return self._depth


class FakeRender:
    """영상·카드 대신 작은 파일을 쓴다. fail_a: 실패할 render_a 호출 순번(0부터) — 파일을 반쯤 쓰고 예외."""

    def __init__(self, fail_a=(), fail_b=(), fail_card=False, on_a=None):
        self.fail_a, self.fail_b, self.fail_card, self.on_a = set(fail_a), set(fail_b), fail_card, on_a
        self.a_calls, self.b_calls, self.cards = [], [], []
        self.a_args, self.b_themes = [], []

    def render_a(self, item, out, fonts, images, theme=None, hook=None, masks=None, depths=None):
        n = len(self.a_calls)
        self.a_calls.append(item)
        self.a_args.append({"theme": theme, "hook": hook, "masks": masks, "depths": depths})
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"partial")
        if self.on_a:
            self.on_a(n)
        if n in self.fail_a:
            raise RuntimeError("encode failed")
        if item.format == "mosaic":
            for q in item.questions:
                assert q["video_id"] in images
        return None

    def render_b(self, song, out, fonts, theme=None):
        n = len(self.b_calls)
        self.b_calls.append(song)
        self.b_themes.append(theme)
        Path(out).write_bytes(b"partial")
        if n in self.fail_b:
            raise RuntimeError("encode failed")

    def render_card(self, questions, out_png, fonts, images):
        self.cards.append(questions)
        Path(out_png).write_bytes(b"png")
        if self.fail_card:
            raise RuntimeError("card failed")


def fake_fetch(bad=()):
    def fetch(http, questions, cache_dir):
        ok, failed = {}, []
        for q in questions:
            if q["question_id"] in bad:
                failed.append(q["question_id"])
            else:
                p = Path(cache_dir) / f"{q['question_id']}.jpg"
                p.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (40, 30), (200, 100, 50)).save(p, "JPEG")
                ok[q["question_id"]] = p
        return ok, failed
    return fetch


@pytest.fixture
def fakes(monkeypatch):
    def install(render=None, fetch=None):
        render = render or FakeRender()
        monkeypatch.setattr(promo_run, "render_a", render.render_a)
        monkeypatch.setattr(promo_run, "render_b", render.render_b)
        monkeypatch.setattr(promo_run, "render_card", render.render_card)
        monkeypatch.setattr(promo_run, "fetch_images", fetch or fake_fetch())
        return render
    return install


def run(deps, tmp_path, run_id="promo-1", **kw):
    return run_promo(deps, runs_dir=tmp_path / "runs", run_id=run_id, **kw)


def auto(tmp_path) -> Path:
    return tmp_path / "runs" / "auto"


def log_lines(tmp_path) -> list[dict]:
    p = auto(tmp_path) / "promo_runs.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def day_dir(deps) -> Path:
    return deps.repo / "docs" / "private" / "promo" / deps.clock.strftime("%Y%m%d")


# --- 필수 테스트 -------------------------------------------------------------------

def test_skips_when_succeeded_today_unless_forced(tmp_path, fakes):
    fakes()
    deps = FakeDeps(tmp_path, big_pool())
    first = run(deps, tmp_path, "promo-1")
    assert first.status == "succeeded"
    second = run(deps, tmp_path, "promo-2")
    assert (second.status, second.reason) == ("skipped", "already_today")
    assert deps.calls.count("pool") == 1   # 건너뛸 때는 소재를 읽지 않는다
    third = run(deps, tmp_path, "promo-3", force=True)
    assert third.status == "succeeded"
    assert [r["status"] for r in log_lines(tmp_path)] == ["succeeded", "skipped", "succeeded"]


def test_records_only_rendered_questions_as_used(tmp_path, fakes):
    render = fakes(FakeRender(fail_a=(0,)))
    deps = FakeDeps(tmp_path, big_pool())
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    failed_ids = {q["question_id"] for q in render.a_calls[0].questions}
    ok_ids = {q["question_id"] for q in render.a_calls[1].questions}
    st = load_state(auto(tmp_path) / "promo_state.json")
    assert not failed_ids & set(st.used)
    assert ok_ids <= set(st.used)
    assert {render.b_calls[0]["question_id"]} <= set(st.used)
    assert st.used[next(iter(ok_ids))] == "2026-12-17"
    assert st.last_success_day == "2026-12-17"
    # 실패한 영상 자리는 다음 영상이 쓰고, 반쯤 쓴 파일은 남기지 않는다
    assert s.videos[0] == "A1.mp4" and "A2.mp4" not in s.videos
    assert not (day_dir(deps) / "A2.mp4").exists()
    assert any("A" in x and "실패" in x for x in s.short)


def test_succeeds_with_partial_pack_and_lists_shortage(tmp_path, fakes):
    fakes()
    deps = FakeDeps(tmp_path, a_only_short_pool())
    save_state(auto(tmp_path) / "promo_state.json", PromoState(next_cm=1))   # 오늘은 cm_anime 차례
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert s.videos == ["B1.mp4", "B1b.mp4"]
    assert s.community == "cm_anime"
    assert any("A 영상 0/2" in x for x in s.short)
    pack = (day_dir(deps) / "pack.md").read_text(encoding="utf-8")
    assert "부족 사유" in pack and "ref=yt_b" in pack and "ref=cm_anime" in pack


def test_fails_when_nothing_was_made(tmp_path, fakes):
    fakes()
    deps = FakeDeps(tmp_path, [])
    s = run(deps, tmp_path)
    assert (s.status, s.reason) == ("failed", "no_material")
    assert load_state(auto(tmp_path) / "promo_state.json").last_success_day is None
    assert log_lines(tmp_path)[-1]["reason"] == "no_material"


def test_fails_when_every_render_fails(tmp_path, fakes):
    fakes(FakeRender(fail_a=(0, 1, 2, 3), fail_b=(0, 1), fail_card=True))
    deps = FakeDeps(tmp_path, big_pool())
    s = run(deps, tmp_path)
    assert (s.status, s.reason) == ("failed", "no_material")
    assert s.videos == [] and s.community is None
    assert not list(day_dir(deps).glob("*.mp4")) and not (day_dir(deps) / "community.png").exists()


def test_refstats_failure_does_not_fail_the_run(tmp_path, fakes):
    fakes()
    ref_path = auto(tmp_path) / "ref_stats.json"
    ref_path.parent.mkdir(parents=True)
    ref_path.write_text('{"generated_at": "old"}', encoding="utf-8")
    deps = FakeDeps(tmp_path, big_pool(), refstats_error="worker 500")
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert json.loads(ref_path.read_text(encoding="utf-8")) == {"generated_at": "old"}
    assert any("refstats" in n for n in s.notes)

    deps2 = FakeDeps(tmp_path, big_pool(), refstats={"generated_at": "new", "rows": []})
    run(deps2, tmp_path, "promo-2", force=True)
    assert json.loads(ref_path.read_text(encoding="utf-8"))["generated_at"] == "new"


def test_deadline_passed_fails_with_timeout(tmp_path, fakes):
    deps = FakeDeps(tmp_path, big_pool())

    def slow(n):
        deps.clock += timedelta(seconds=1000)

    fakes(FakeRender(on_a=slow))
    s = run(deps, tmp_path, deadline_s=1800)
    assert (s.status, s.reason) == ("failed", "timeout")
    assert (day_dir(deps) / "A1.mp4").exists()      # 만든 것은 폴더에 남긴다
    assert not (day_dir(deps) / "B1.mp4").exists()
    assert load_state(auto(tmp_path) / "promo_state.json").last_success_day is None
    assert log_lines(tmp_path)[-1]["reason"] == "timeout"


def test_does_not_touch_alias_or_gen_logs(tmp_path, fakes):
    fakes()
    a = auto(tmp_path)
    a.mkdir(parents=True)
    (a / "runs.jsonl").write_text('{"x": 1}\n', encoding="utf-8")
    (a / "gen_runs.jsonl").write_text('{"y": 2}\n', encoding="utf-8")
    run(FakeDeps(tmp_path, big_pool()), tmp_path, "promo-1")
    run(FakeDeps(tmp_path, [], pool_error="boom"), tmp_path, "promo-2", force=True)
    assert (a / "runs.jsonl").read_text(encoding="utf-8") == '{"x": 1}\n'
    assert (a / "gen_runs.jsonl").read_text(encoding="utf-8") == '{"y": 2}\n'
    assert len(log_lines(tmp_path)) == 2


def test_scrubs_secrets_from_error(tmp_path, fakes):
    fakes()
    deps = FakeDeps(tmp_path, [], pool_error=f"login failed for {SECRET}")
    s = run(deps, tmp_path)
    assert s.status == "failed" and s.step == "pool"
    assert SECRET not in (s.error or "") and "***" in s.error
    assert SECRET not in (auto(tmp_path) / "promo_runs.jsonl").read_text(encoding="utf-8")


# --- 추가 ---------------------------------------------------------------------------

def test_failed_photo_is_replaced_by_another_question(tmp_path, fakes):
    deps = FakeDeps(tmp_path, big_pool(photos=8))   # A2 = 음식 사진 모자이크
    render = fakes(fetch=fake_fetch(bad={"p0", "p1", "p2", "p3"}))
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    mosaic = [it for it in render.a_calls if it.format == "mosaic"]
    assert mosaic, "모자이크 영상이 다른 사진 문제로 채워져야 한다"
    used = {q["question_id"] for it in mosaic for q in it.questions}
    assert not used & {"p0", "p1", "p2", "p3"}


def test_card_never_gets_year_questions(tmp_path, fakes, monkeypatch):
    render = fakes()
    real = promo_run.pick_pack

    def with_year(*a, **k):
        plan = real(*a, **k)
        if plan.cm:
            plan.cm.questions.append(year("yx", "qyx"))
        return plan

    monkeypatch.setattr(promo_run, "pick_pack", with_year)
    run(FakeDeps(tmp_path, big_pool()), tmp_path)
    assert render.cards and all(q.get("kind") != "year" for q in render.cards[0])


def test_prefers_todays_published_p5_quiz_for_b(tmp_path, fakes):
    render = fakes()
    gen = GenState(entries=[
        GenEntry(quiz_id="qh0", title="x", created_at="2026-12-16T05:00:00", machine_ok=True, auto_published=True),
        GenEntry(quiz_id="qh3", title="y", created_at="2026-12-17T05:00:00", machine_ok=True, auto_published=True),
    ])
    save_gen_state(auto(tmp_path) / "generate_state.json", gen)
    run(FakeDeps(tmp_path, big_pool()), tmp_path)
    assert render.b_calls[0]["quiz_id"] == "qh3"


def test_syncs_pack_and_prunes_old_used(tmp_path, fakes):
    fakes()
    sync = tmp_path / "drive"
    sync.mkdir()
    save_state(auto(tmp_path) / "promo_state.json",
               PromoState(used={"old": "2026-09-01", "recent": "2026-12-01"}))
    s = run(FakeDeps(tmp_path, big_pool(), env={"PROMO_SYNC_DIR": str(sync)}), tmp_path)
    assert s.synced_to == str(sync / "20261217")
    assert (sync / "20261217" / "pack.md").exists()
    used = load_state(auto(tmp_path) / "promo_state.json").used
    assert "old" not in used and "recent" in used


def test_missing_sync_dir_is_noted_not_failed(tmp_path, fakes):
    fakes()
    s = run(FakeDeps(tmp_path, big_pool()), tmp_path)
    assert s.status == "succeeded" and s.synced_to is None
    assert any("PROMO_SYNC_DIR" in n for n in s.notes)


# --- 운영 deps · 수동 실행 ------------------------------------------------------------

def test_local_promo_deps_calls_pool_cli_and_reads_env(tmp_path, monkeypatch):
    import subprocess

    from alias_pipeline.generate.deps import LocalGenDeps
    from alias_pipeline.promo.deps import LocalPromoDeps

    seen = []

    def fake_run(argv, **kw):
        seen.append(argv)
        Path(argv[-1]).write_text('{"questions": []}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")

    (tmp_path / ".dev.vars").write_text("PROMO_SYNC_DIR=D:/sync\nPROMO_FONT=a.ttf\n", encoding="utf-8")
    monkeypatch.setenv("PROMO_FONT", "env.ttf")
    monkeypatch.delenv("PROMO_EMOJI_FONT", raising=False)
    monkeypatch.delenv("PROMO_SYNC_DIR", raising=False)
    deps = LocalPromoDeps(tmp_path, run=fake_run, secrets=[])
    assert deps.node("pool", {}, tmp_path / "r") == {"questions": []}
    assert seen[-1][:3] == ["node", "scripts/promo_pool.mjs", "pool"]
    assert deps.promo_env() == {"PROMO_FONT": "env.ttf", "PROMO_SYNC_DIR": "D:/sync"}
    # 생성 쪽 호출은 그대로 생성 CLI
    LocalGenDeps(tmp_path, run=fake_run, secrets=[]).node("status", [], tmp_path / "r")
    assert seen[-1][1] == "scripts/gen_song_quiz.mjs"


def test_main_run_command_passes_force(monkeypatch, tmp_path):
    from alias_pipeline.promo import __main__ as promo_main

    got = {}

    def fake_run_promo(deps, **kw):
        got.update(kw)
        return promo_run.PromoSummary(run_id=kw["run_id"], status="succeeded", started_at="x")

    monkeypatch.setattr(promo_run, "run_promo", fake_run_promo)
    monkeypatch.setattr(promo_main, "_deps", lambda: object())
    monkeypatch.setattr(promo_main, "_runs_dir", lambda: tmp_path)
    assert promo_main.main(["run", "--force"]) == 0
    assert got["force"] is True and got["run_id"].startswith("promo-") and got["runs_dir"] == tmp_path
    assert promo_main.main(["bogus"]) == 2


# --- A 영상 배경음악 ------------------------------------------------------------------

def _bgm_calls(monkeypatch, fail=False):
    calls = []

    def fake_add_bgm(video, track, seconds):
        calls.append((Path(video).name, Path(track).name, seconds))
        if fail:
            raise RuntimeError("ffmpeg 실패")
    monkeypatch.setattr(promo_run, "add_bgm", fake_add_bgm)
    return calls


def _tracks(folder: Path, *names: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        (folder / n).write_bytes(b"x")


def test_a_videos_get_background_music_and_pack_names_it(tmp_path, fakes, monkeypatch):
    fakes()
    calls = _bgm_calls(monkeypatch)
    deps = FakeDeps(tmp_path, big_pool())
    _tracks(deps.repo / "docs" / "private" / "promo" / "bgm", "one.mp3", "two.mp3", "three.mp3")
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert [c[0] for c in calls] == ["A1.mp4", "A2.mp4"]       # B 영상에는 넣지 않는다
    assert calls[0][1] != calls[1][1]
    assert all(c[2] == 22 for c in calls)
    pack = (day_dir(deps) / "pack.md").read_text(encoding="utf-8")
    assert f"배경음악: {calls[0][1]}" in pack and f"배경음악: {calls[1][1]}" in pack


def test_missing_music_is_noted_and_videos_stay(tmp_path, fakes, monkeypatch):
    fakes()
    calls = _bgm_calls(monkeypatch)
    s = run(FakeDeps(tmp_path, big_pool()), tmp_path)
    assert s.status == "succeeded" and calls == []
    assert {"A1.mp4", "A2.mp4"} <= set(s.videos)
    assert any("배경음악" in n for n in s.notes)


def test_music_failure_keeps_silent_video(tmp_path, fakes, monkeypatch):
    fakes()
    _bgm_calls(monkeypatch, fail=True)
    deps = FakeDeps(tmp_path, big_pool())
    _tracks(deps.repo / "docs" / "private" / "promo" / "bgm", "one.mp3")
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert {"A1.mp4", "A2.mp4"} <= set(s.videos)
    assert (day_dir(deps) / "A1.mp4").exists()
    assert any("배경음악 넣기 실패" in n for n in s.notes)
    assert "배경음악:" not in (day_dir(deps) / "pack.md").read_text(encoding="utf-8")


def test_promo_bgm_dir_setting_overrides_default_folder(tmp_path, fakes, monkeypatch):
    fakes()
    calls = _bgm_calls(monkeypatch)
    other = tmp_path / "music"
    _tracks(other, "only.mp3")
    s = run(FakeDeps(tmp_path, big_pool(), env={"PROMO_BGM_DIR": str(other)}), tmp_path)
    assert s.status == "succeeded"
    assert [c[1] for c in calls] == ["only.mp3", "only.mp3"]


# --- 퀴즈랭크 Quiz-Rank 자동 업로드 ---------------------------------------------------

def _fake_auto(monkeypatch, results=None, boom=None):
    calls = []

    def fake(day, names, now, factory, **kw):
        calls.append((Path(day).name, list(names), now))
        if boom:
            raise boom
        return results if results is not None else [
            {"name": n, "ok": True, "url": f"https://youtu.be/v{n}", "publish_at": f"2026-12-17T{12 if n == 'A1' else 19}:00:00+09:00",
             "comment": f"댓글 {n}"} for n in names]
    monkeypatch.setattr(promo_run, "auto_upload", fake)
    return calls


def test_auto_upload_is_off_unless_enabled(tmp_path, fakes, monkeypatch):
    fakes()
    calls = _fake_auto(monkeypatch)
    s = run(FakeDeps(tmp_path, big_pool()), tmp_path)
    assert s.status == "succeeded" and calls == [] and s.uploads == []


def test_auto_upload_sends_a_videos_and_reports_links_and_comments(tmp_path, fakes, monkeypatch):
    fakes()
    calls = _fake_auto(monkeypatch)
    s = run(FakeDeps(tmp_path, big_pool(), env={"PROMO_AUTO_UPLOAD": "1"}), tmp_path)
    assert s.status == "succeeded"
    assert calls[0][0] == "20261217" and calls[0][1] == ["A1", "A2"]
    assert calls[0][2].tzinfo is not None
    assert [u["name"] for u in s.uploads] == ["A1", "A2"]
    text = "\n".join(s.notes)
    assert "https://youtu.be/vA1" in text and "12:00 공개 예약" in text
    assert "고정 댓글" in text and "댓글 A2" in text


def test_auto_upload_login_needed_is_noted(tmp_path, fakes, monkeypatch):
    fakes()
    _fake_auto(monkeypatch, results=[{"name": "A1", "ok": False, "login_needed": True, "error": "x"},
                                     {"name": "A2", "ok": False, "login_needed": True, "error": "x"}])
    s = run(FakeDeps(tmp_path, big_pool(), env={"PROMO_AUTO_UPLOAD": "1"}), tmp_path)
    assert s.status == "succeeded"
    assert sum("로그인" in n for n in s.notes) == 1
    assert any("--login" in n for n in s.notes)


def test_auto_upload_crash_does_not_fail_the_run(tmp_path, fakes, monkeypatch):
    fakes()
    _fake_auto(monkeypatch, boom=RuntimeError(f"bad {SECRET}"))
    s = run(FakeDeps(tmp_path, big_pool(), env={"PROMO_AUTO_UPLOAD": "1"}), tmp_path)
    assert s.status == "succeeded"
    assert any("업로드 실패" in n for n in s.notes)
    assert SECRET not in "\n".join(s.notes)


def test_local_promo_deps_youtube_never_opens_a_browser(tmp_path):
    from alias_pipeline.promo.deps import PROMO_KEYS, LocalPromoDeps
    from alias_pipeline.promo.upload import LoginNeeded
    assert "PROMO_AUTO_UPLOAD" in PROMO_KEYS
    assert "PROMO_DISPLAY_FONT" in PROMO_KEYS  # .dev.vars 의 제목 글꼴 설정이 load_fonts 까지 전달돼야 한다
    d = LocalPromoDeps.__new__(LocalPromoDeps)
    d.repo = tmp_path
    with pytest.raises(LoginNeeded):
        d.youtube()


FALL = "A silhouette: 실루엣 오려 내기 실패 → 모자이크로 대신"


def mask_cutter(frac, only=None):
    """사진 크기의 마스크를 돌려주는 가짜 cutter(모델 이름, 사진): 왼쪽 frac 비율이 흰색.
    only 가 있으면 그 모델 말고는 '파일 없음' 으로 실패한다."""
    calls = []

    def cut(name, pic):
        if only and name != only:
            calls.append((name, "missing"))
            raise FileNotFoundError(name)
        calls.append((name, pic.size))
        m = Image.new("L", pic.size, 0)
        m.paste(255, (0, 0, int(pic.size[0] * frac), pic.size[1]))
        return m
    cut.calls = calls
    return cut


def sil_deps(tmp_path, **kw):
    """연예인 사진 날(A1 = 연예인 사진 실루엣)."""
    pool = big_pool(photos=0) + [photo(f"p{i}", f"qp{i}", title=CELEB_TITLE) for i in range(8)]
    deps = FakeDeps(tmp_path, pool, **kw)
    deps.clock = CELEB_DAY
    return deps


def test_silhouette_uses_masks_when_cutter_ok(tmp_path, fakes):
    cutter = mask_cutter(0.3)
    deps = sil_deps(tmp_path, cutter=cutter)
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert render.a_calls[0].format == "silhouette"
    masks = render.a_args[0]["masks"]
    assert set(masks) == {q["video_id"] for q in render.a_calls[0].questions}
    assert FALL not in s.notes and deps.cutter_loads == 1
    cache = deps.repo / "docs" / "private" / "promo" / ".cache"
    for q in render.a_calls[0].questions:
        assert (cache / f"{q['question_id']}.mask.png").exists()
    assert "실루엣" in (day_dir(deps) / "pack.md").read_text(encoding="utf-8")


def test_cached_mask_is_reused_without_cutter(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=mask_cutter(0.3))
    fakes()
    run(deps, tmp_path)
    cutter2 = mask_cutter(0.3)
    deps2 = sil_deps(tmp_path / "x", cutter=cutter2)
    # 같은 repo 를 쓰도록 캐시를 복사한다
    import shutil
    shutil.copytree(deps.repo / "docs", deps2.repo / "docs", dirs_exist_ok=True)
    (auto(tmp_path / "x")).mkdir(parents=True, exist_ok=True)
    render = fakes()
    s = run(deps2, tmp_path / "x")
    assert s.status == "succeeded" and render.a_calls[0].format == "silhouette"
    assert cutter2.calls == [] and deps2.cutter_loads == 0


def test_silhouette_falls_back_to_mosaic_without_cutter(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=None)
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert all(it.format != "silhouette" for it in render.a_calls)
    assert render.a_calls[0].format == "mosaic"
    assert s.notes.count(FALL) == 1
    assert "모자이크" in (day_dir(deps) / "pack.md").read_text(encoding="utf-8")
    assert render.a_args[0]["hook"].bottom == "점점 선명해져요"


def test_cutter_exception_falls_back_to_mosaic(tmp_path, fakes):
    def boom(name, pic):
        raise RuntimeError("onnx died")
    deps = sil_deps(tmp_path, cutter=boom)
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded" and render.a_calls[0].format == "mosaic"
    assert s.notes.count(FALL) == 1


def test_bad_cutout_falls_back(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=mask_cutter(0.02))
    render = fakes()
    s = run(deps, tmp_path)
    assert render.a_calls[0].format == "mosaic" and s.notes.count(FALL) == 1
    cache = deps.repo / "docs" / "private" / "promo" / ".cache"
    assert not list(cache.glob("*.mask.png"))


def test_same_questions_after_fallback(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=None)
    render = fakes()
    run(deps, tmp_path)
    st = load_state(auto(tmp_path) / "promo_state.json")
    assert {q["question_id"] for q in render.a_calls[0].questions} <= set(st.used)


def test_hook_failure_does_not_stop_run(tmp_path, fakes, monkeypatch):
    deps = FakeDeps(tmp_path, big_pool())
    render = fakes()
    real = promo_run.hook_for
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("bad")
        return real(*a, **k)
    monkeypatch.setattr(promo_run, "hook_for", flaky)
    s = run(deps, tmp_path)
    assert s.status == "succeeded" and any("실패" in x for x in s.short)
    assert len(render.a_calls) == 1


def test_neon_and_silhouette_fetch_photos(tmp_path, fakes):
    fetched = []
    base = fake_fetch()

    def spy(http, qs, cache_dir):
        fetched.extend(q["question_id"] for q in qs)
        return base(http, qs, cache_dir)
    for first in (0, 1):   # 0 = 연예인 사진 날(실루엣), 1 = 연예인 사진(네온)이 첫 형식인 날
        fetched.clear()
        deps = sil_deps(tmp_path / str(first), cutter=mask_cutter(0.3))
        deps.clock = CELEB_DAY + timedelta(days=2 * first)
        fakes(fetch=spy)
        s = run(deps, tmp_path / str(first))
        assert s.status == "succeeded" and fetched


def test_themes_differ_per_slot(tmp_path, fakes):
    deps = FakeDeps(tmp_path, big_pool())
    render = fakes()
    s = run(deps, tmp_path)
    assert len(render.a_args) == 2 and len(render.b_themes) >= 1
    themes = [render.a_args[0]["theme"], render.a_args[1]["theme"], render.b_themes[0]]
    assert len(set(themes)) == 3, themes
    from datetime import date
    from alias_pipeline.promo.theme import theme_for
    assert themes == [theme_for(date(2026, 12, 17), 0), theme_for(date(2026, 12, 17), 1),
                      theme_for(date(2026, 12, 17), 2)]


def test_local_deps_cutter_never_raises(tmp_path, monkeypatch):
    from alias_pipeline.promo import deps as deps_mod
    from alias_pipeline.promo.deps import LocalPromoDeps
    d = LocalPromoDeps.__new__(LocalPromoDeps)
    monkeypatch.setattr(deps_mod, "load_cutter", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    assert d.cutter() is None


# --- 종류별 누끼 모델 고르기 + 깊이 지도 ---------------------------------------------

def test_silhouette_tries_candidates_for_the_quiz_type(tmp_path, fakes):
    cutter = mask_cutter(0.3)
    deps = FakeDeps(tmp_path, [*big_pool(photos=0)] + [photo(f"p{i}", f"qp{i}", title="4세대 아이돌 얼굴 퀴즈")
                                                     for i in range(8)], cutter=cutter)
    deps.clock = CELEB_DAY
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded" and render.a_calls[0].format == "silhouette"
    names = [n for n, _ in cutter.calls]
    assert names[:3] == ["birefnet-lite", "u2net_human_seg", "isnet-general-use"]
    assert FALL not in s.notes


def test_silhouette_skips_missing_models(tmp_path, fakes):
    cutter = mask_cutter(0.3, only="isnet-general-use")   # birefnet 파일이 없는 PC
    deps = sil_deps(tmp_path, cutter=cutter)
    render = fakes()
    s = run(deps, tmp_path)
    assert render.a_calls[0].format == "silhouette" and FALL not in s.notes
    assert ("birefnet-lite", "missing") in cutter.calls


def fake_depth(calls=None, boom=False):
    calls = [] if calls is None else calls

    def depth(pic):
        calls.append(pic.size)
        if boom:
            raise RuntimeError("depth died")
        return Image.new("L", pic.size, 128)
    depth.calls = calls
    return depth


def test_photo_items_get_cached_depth_maps(tmp_path, fakes):
    dep = fake_depth()
    deps = sil_deps(tmp_path, cutter=mask_cutter(0.3), depth=dep)
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    it, args = render.a_calls[0], render.a_args[0]
    assert it.format == "silhouette"
    assert set(args["depths"]) == {q["video_id"] for q in it.questions}
    cache = deps.repo / "docs" / "private" / "promo" / ".cache"
    for q in it.questions:
        assert (cache / f"{q['question_id']}.depth.png").exists()
    from alias_pipeline.promo.pick import PHOTO_FORMATS
    for it2, args2 in zip(render.a_calls, render.a_args):
        assert (args2["depths"] is None) == (it2.format not in PHOTO_FORMATS)   # 글자 형식은 깊이를 쓰지 않는다
    assert deps.depth_loads == 1
    assert len(dep.calls) == sum(len(it2.questions) for it2 in render.a_calls if it2.format in PHOTO_FORMATS)

    dep2 = fake_depth()
    deps2 = sil_deps(tmp_path / "x", cutter=mask_cutter(0.3), depth=dep2)
    import shutil
    shutil.copytree(deps.repo / "docs", deps2.repo / "docs", dirs_exist_ok=True)
    render = fakes()
    run(deps2, tmp_path / "x")
    assert len(render.a_args[0]["depths"]) == 3 and dep2.calls == [] and deps2.depth_loads == 0


def test_depth_failure_means_no_zoom_but_video_is_made(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=mask_cutter(0.3), depth=fake_depth(boom=True))
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded" and render.a_calls[0].format == "silhouette"
    assert not render.a_args[0]["depths"]
    cache = deps.repo / "docs" / "private" / "promo" / ".cache"
    assert not list(cache.glob("*.depth.png"))
    assert not any("깊이" in n for n in s.notes + s.short)


def test_no_depth_model_is_fine(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=mask_cutter(0.3), depth=None)
    render = fakes()
    s = run(deps, tmp_path)
    assert s.status == "succeeded" and not render.a_args[0]["depths"]


def test_fallback_mosaic_still_gets_depth(tmp_path, fakes):
    deps = sil_deps(tmp_path, cutter=None, depth=fake_depth())
    render = fakes()
    s = run(deps, tmp_path)
    assert render.a_calls[0].format == "mosaic" and len(render.a_args[0]["depths"]) == 3
    assert s.notes.count(FALL) == 1


def test_local_deps_depth_never_raises(tmp_path, monkeypatch):
    from alias_pipeline.promo import deps as deps_mod
    from alias_pipeline.promo.deps import PROMO_KEYS, LocalPromoDeps
    assert "PROMO_MODEL_DIR" in PROMO_KEYS
    d = LocalPromoDeps.__new__(LocalPromoDeps)
    d.repo = tmp_path
    monkeypatch.setattr(deps_mod, "load_depth", lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
    assert d.depth() is None
    seen = []
    monkeypatch.setenv("PROMO_MODEL_DIR", str(tmp_path / "m"))
    monkeypatch.setattr(deps_mod, "load_depth", lambda md=None: seen.append(md) or "depth-fn")
    monkeypatch.setattr(deps_mod, "load_cutter", lambda md=None: seen.append(md) or "cut-fn")
    assert d.depth() == "depth-fn" and d.cutter() == "cut-fn"
    assert seen == [str(tmp_path / "m")] * 2


# --- 주제 영상 -------------------------------------------------------------------------

def test_hook_matches_topic_and_fallback_is_noted(tmp_path, fakes):
    render = fakes()
    s = run(FakeDeps(tmp_path, big_pool()), tmp_path)
    assert s.status == "succeeded"
    assert [it.topic for it in render.a_calls] == ["kpop_song", "food_photo"]
    assert render.a_args[1]["hook"].line2 == "이 음식 이름은?"
    assert "캐릭터" not in render.a_args[1]["hook"].line2
    assert "A2 주제 동물: 문제가 모자라 음식으로 대신" in s.notes


def test_celeb_day_hook_names_idol(tmp_path, fakes):
    render = fakes()
    deps = sil_deps(tmp_path, cutter=mask_cutter(0.3))
    s = run(deps, tmp_path)
    assert s.status == "succeeded"
    assert render.a_calls[0].topic == "celeb_photo"
    assert render.a_args[0]["hook"].line2 == "이 아이돌 누구?"
    pack = (day_dir(deps) / "pack.md").read_text(encoding="utf-8")
    assert "## A1 · 연예인 사진 실루엣 퀴즈" in pack
