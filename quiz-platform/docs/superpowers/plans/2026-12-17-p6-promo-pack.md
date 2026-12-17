# P6 홍보 묶음 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 매일 쇼츠 영상 3개(A채널 2·B채널 1)와 커뮤니티 글 1개를 담은 "홍보 묶음"을 자동으로 만들어 디스코드로 알리고, 사이트가 플레이를 출처(`?ref=`)별로 기록·보고하게 한다.

**Architecture:** 기존 별칭 서비스(FastAPI, `pipeline/alias_pipeline`)에 `promo` 패키지와 `POST /promo` 를 붙인다(P5 `/generate` 와 같은 모양·잠금). 소재는 새 Node CLI `scripts/promo_pool.mjs` 가 공개 읽기로 가져오고, Python 이 고르기·영상 만들기(Pillow 프레임 + imageio-ffmpeg)·`pack.md` 쓰기를 한다. 사이트는 `ref` 를 `play_events.ref` 에 저장하고, 관리자 API 로 출처별 숫자를 내준다.

**Tech Stack:** Python 3.13 + FastAPI + pydantic, Pillow, imageio + imageio-ffmpeg(ffmpeg 내장), Node 24(node:test, supabase-js), Cloudflare Worker + Supabase(Postgres), n8n.

**Spec:** `docs/superpowers/specs/2026-12-17-p6-marketing-design.md`

## Global Constraints

- 하루 1회. 그날 성공한 홍보 실행이 있으면 `force` 없이는 `skipped`/`already_today`(디스코드 알림 없음).
- 묶음 폴더 `docs/private/promo/YYYYMMDD/`: `A1.mp4`, `A2.mp4`, `B1.mp4`, `B1b.mp4`(예비 곡), `community.png`, `pack.md`. 실행 기록 `docs/private/alias-runs/auto/promo_runs.jsonl`, 상태 `auto/promo_state.json`, 출처 통계 `auto/ref_stats.json`.
- 영상: 세로 1080×1920, H.264(yuv420p), 30fps, 소리 없음. 첫 1초 안에 문제가 보인다. 마지막 2초는 "전체 퀴즈는 quiz-rank.com" 화면.
- A 영상: 문제 3개 × 6초(문제+카운트다운 3초 → 4초, 정답 2초) + "몇 개 맞혔어요? 댓글로" 2초 + 사이트 화면 2초 = 22초. A 형식 4가지 `emoji`·`chosung`·`mosaic`·`year` 을 순서대로 돌려 하루 2개, 같은 형식이 이틀 연속 첫 자리에 오지 않는다.
- B 영상: "이 노래 제목은?" + 10초 카운트다운 + 정답(가수 – 곡명) 3초 + 사이트 화면 2초 = 15초. 앨범 아트 없음. 노래 소리는 넣지 않는다.
- 소재는 공개 퀴즈 문제만. `audit_state.json` 에서 verdict 가 의심(`SUSPECT`)인 문제 id 는 쓰지 않는다. **60일 안에 쓴 문제 id 는 다시 쓰지 않는다.** 한 묶음에서 같은 퀴즈의 문제는 2개 이상 쓰지 않는다(영상 하나 안의 3문제 포함, 묶음 전체 기준).
- 사진(mosaic)은 해설에 `CC` 라이선스 표기가 있는 문제만. 영상 설명에 해설의 출처 문장을 그대로 넣는다.
- 링크: `https://quiz-rank.com/quiz-play?id=<slug 또는 id>&ref=<ref>`. ref 값: `yt_a`, `yt_b`, `cm_kpop`, `cm_anime`. 서버가 받는 ref 형식 `^[a-z0-9_]{2,20}$`, 어긋나면 ref 없이(null) 기록하고 플레이는 그대로 센다.
- 커뮤니티 글: 날마다 `cm_kpop` → `cm_anime` 번갈아 하나. 문구는 틀(LLM 없음). 자동 게시 코드는 만들지 않는다.
- 문구 규칙: 제목 100자 이내, 해시태그 3~5개, 낚시·사실과 다른 문구 금지. 범죄·논란 가수는 쓰지 않는다: 새 파일 `content/promo/deny_artists.json`(가수 이름 목록, 정규화 키로 비교)에 있는 가수의 문제는 빼고, 처음 목록은 Task 4 구현자가 공개 노래 퀴즈에서 널리 알려진 범죄·논란 가수를 골라 채운 뒤 운영자가 고친다.
- `PROMO_SYNC_DIR`(`.dev.vars`, 선택): 있으면 묶음 폴더를 그 아래 `YYYYMMDD/` 로 복사. 없거나 복사 실패면 건너뛰고 기록에 남긴다(실행은 성공).
- 실행 시간 상한 30분. 넘으면 `failed`(`timeout`) 로 끝내고 잠금을 푼다.
- 홍보 실패는 별칭·생성 기록(`runs.jsonl`, `gen_runs.jsonl`)을 바꾸지 않는다. n8n 에서 홍보 단계 실패가 이전 단계 알림을 막지 않는다.
- 비밀값(토큰·웹후크·관리자 비밀번호·anon 키)은 `.dev.vars` → 환경변수로만. 묶음·로그·기록에 남기지 않는다(`LocalDeps.scrub`).
- 글꼴은 설정 경로 `PROMO_FONT`(기본 `C:/Windows/Fonts/malgunbd.ttf`), `PROMO_EMOJI_FONT`(기본 `C:/Windows/Fonts/seguiemj.ttf`). 글꼴 파일은 커밋하지 않는다.
- DB 마이그레이션 적용, Worker 배포, 프론트 배포, 서비스 재시작, n8n 재import, 실제 홍보 실행은 사용자 승인 뒤에 한다(실행자가 멈추고 묻는다). 마이그레이션 전에 되돌리기 SQL 을 `docs/private/data-fixes/` 에 저장한다.

## Review Focus

1. 이상한 `ref`(대문자, 200자, `<script>`, 배열) → 플레이는 세고 ref 는 null. 400 으로 플레이를 잃지 않는다. (Task 1·2 테스트)
2. 정답에 ` - ` 가 없거나 곡명이 영어뿐인 노래 → 초성 형식에서 빠진다(빈 초성 화면을 만들지 않는다). (Task 4 테스트)
3. 사진 내려받기 실패·이미지가 아님 → 그 문제를 건너뛰고 다른 문제로 채운다. (Task 6 테스트)
4. 소재가 바닥난 형식(60일 규칙) → 다른 형식으로 채우고, A 를 하나도 못 만들어도 B·커뮤니티가 있으면 묶음은 `succeeded`(알림에 부족 표시), 셋 다 없으면 `failed`. (Task 7 테스트)
5. `/promo` 가 별칭·생성 실행 중에 오면 409, 홍보가 예외로 죽어도 잠금이 풀리고 `promo_runs.jsonl` 에 실패가 남는다. (Task 8 테스트)

---

### Task 1: DB·Worker — 출처 기록과 출처 통계 API

**Files:**
- Create: `sql/migrations/2026-12-17_play_events_ref.sql`
- Create: `docs/private/data-fixes/2026-12-17_play_events_ref_restore.sql` (git 에 안 올라감)
- Modify: `src/routes/play.js` (`handlePlayStart`)
- Create: `src/routes/admin_stats.js`; Modify: `src/index.js` (라우팅 `GET /api/admin/stats/ref`)
- Test: `test/play.test.js`(기존 파일에 추가), `test/admin_stats.test.js`

**Interfaces:**
- Produces: `play_events.ref text null`. `register_play(p_type text, p_id uuid, p_session text, p_ref text default null) returns boolean` — 옛 3인자 호출도 그대로 동작. `POST /api/play-start {type,id,session,ref?}`. `GET /api/admin/stats/ref` → 200 `{generated_at, rows:[{ref, plays7, sessions7, plays28, sessions28}]}`(ref null 은 `"(none)"`), 관리자 전용(`admin_auth.js` 의 `authenticateAdmin`).

- [ ] **Step 1: 실제 함수 정의 확보** — Supabase 에서 `select pg_get_functiondef('register_play(text,uuid,text)'::regprocedure)` 를 읽는다(저장소의 2026-10-13 파일보다 새 버전: `balance` 포함). 이 정의를 되돌리기 SQL 에 그대로 넣는다: `drop function register_play(text,uuid,text,text); <옛 정의>; grant ...; alter table play_events drop column ref;`
- [ ] **Step 2: 마이그레이션 작성** — `alter table play_events add column if not exists ref text check (ref is null or ref ~ '^[a-z0-9_]{2,20}$');` → 옛 함수 drop → 같은 본문에 `p_ref text default null` 을 더한 새 함수(insert 에 `ref` 열 추가, 형식이 어긋나면 null 로 저장) → `revoke all ... from public; grant execute ... to anon, authenticated;`. 오버로드를 두 개 두지 않는다(PostgREST 가 이름 인자로 고르지 못한다).
- [ ] **Step 3: 실패하는 테스트** — `test/play.test.js`:
  - `play-start passes a valid ref as p_ref` (rpc 인자에 `p_ref:'yt_a'`)
  - `play-start drops an invalid ref and still counts` (`ref:'Bad Ref!'`, `ref:'x'.repeat(200)`, `ref:['yt_a']` → 200, rpc 인자에 `p_ref` 키 없음)
  - `play-start without ref calls rpc with three args` (키 없음)
  `test/admin_stats.test.js`: `ref stats needs admin` (401/403), `ref stats groups 7 and 28 days` (가짜 supabase 행 → 합계, 세션은 `session_hash` 고유 수), `null ref is reported as (none)`.
- [ ] **Step 4:** `node --test test/play.test.js test/admin_stats.test.js` → FAIL
- [ ] **Step 5: 구현** — `handlePlayStart`: ref 가 문자열이고 정규식에 맞을 때만 rpc 인자에 `p_ref` 추가. `handleAdminRefStats(request, supabase, env)`: `play_events` 에서 `day >= 오늘(KST)-27` 행의 `ref, day, session_hash` 를 읽어 JS 로 집계.
- [ ] **Step 6:** 같은 명령 → PASS, `npm test` 전체 통과
- [ ] **Step 7: 커밋** — `git add sql/migrations/2026-12-17_play_events_ref.sql src/routes/play.js src/routes/admin_stats.js src/index.js test/play.test.js test/admin_stats.test.js && git commit -m "feat: record play source (ref) and add admin ref stats"`
- [ ] **Step 8: 멈추고 승인 받기** — "마이그레이션 적용 → Worker 배포" 순서로 각각 사용자 승인 후 실행. 적용 뒤 확인: `select ... from pg_proc` 로 시그니처 1개(4인자), `POST /api/play-start` 에 ref 없이·있이 둘 다 200. (승인 전이면 이 단계는 보류로 표시하고 다음 Task 로 간다. Worker 는 ref 가 있을 때만 4번째 인자를 보내므로 마이그레이션 전 배포는 금지.)

### Task 2: 프론트 — ref 기억해서 보내기, 개인정보처리방침

**Files:**
- Modify: `js/utils/config.js` (`registerPlay` 근처)
- Modify: `privacy.html` (수집 항목에 "유입 경로 표시(ref)" 와 Cloudflare Web Analytics 문단, 유튜브 API 클라이언트 문단 — 문구는 Task 10 심사 문서와 맞춘다)
- Test: `test/play_ref.test.js` (`node:vm` 으로 `js/utils/config.js` 를 가짜 `window`/`location`/`sessionStorage`/`fetch` 와 함께 실행)

**Interfaces:**
- Consumes: Task 1 의 `POST /api/play-start {ref?}`.
- Produces: 전역 `getPlayRef(): string|null` — 처음 들어온 URL 의 `ref` 를 `sessionStorage['qr_ref']` 에 저장(이미 있으면 덮지 않음), 형식이 어긋나면 저장하지 않는다.

- [ ] **Step 1: 실패하는 테스트** — `ref from url is kept for the session`, `later url without ref keeps the first ref`, `invalid ref is ignored`, `registerPlay sends ref when present`, `registerPlay omits ref when absent`, `sessionStorage throwing does not break registerPlay`.
- [ ] **Step 2:** `node --test test/play_ref.test.js` → FAIL
- [ ] **Step 3:** 구현. 정규식은 Task 1 과 같다.
- [ ] **Step 4:** → PASS, `npm test` 전체 통과
- [ ] **Step 5:** 커밋 `feat: remember ?ref= for the session and send it with play-start`
- [ ] **Step 6:** 프론트 배포는 Task 1 의 Worker 배포 뒤, 사용자 승인 후.

### Task 3: 소재 읽기 CLI — `scripts/promo_pool.mjs`

**Files:**
- Create: `scripts/promo_pool.mjs`, `scripts/lib/promo_pool.mjs`(순수 함수)
- Test: `test/promo_pool.test.js`

**Interfaces:**
- Produces: `node scripts/promo_pool.mjs pool <out.json>` → `{generated_at, questions:[PoolQ]}`; `node scripts/promo_pool.mjs refstats <out.json>` → Task 1 의 응답 그대로.
  `PoolQ = {question_id, quiz_id, quiz_slug|null, quiz_title, reveal_mode|null, play_count, answer, question_text|null, explanation|null, video_id|null, options:[{text,isCorrect}]|null, kind}`
  `kind` 판정(`classifyQuestion(q, quiz)` in lib): `song`(video_id 가 11자 유튜브 ID 이고 answer 에 ` - `), `year`(answer `^\d{4}$` 이고 explanation 에 `년에 발매`), `photo`(video_id 가 `/storage/v1/object/public/` URL 이고 explanation 에 `CC `), 그 밖 `other`.
- `pool` 은 `alias_targets.mjs` 처럼 anon 키로 `quizzes`(status='published') + `quiz_questions` 를 페이지(1000)로 읽는다. `refstats` 는 `gen_song_quiz.mjs` 의 관리자 로그인 방식으로 Worker 를 부른다.

- [ ] **Step 1: 실패하는 테스트** — `classifyQuestion` 4종(위 정의, 각각 경계 사례 1개: answer 에 ` - ` 없는 유튜브 문제는 `other`, CC 표기 없는 사진은 `other`), `toPoolQ keeps slug and play_count`.
- [ ] **Step 2:** `node --test test/promo_pool.test.js` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** → PASS. 실제 실행 `node scripts/promo_pool.mjs pool <스크래치>/pool.json` → `song`·`year`·`photo` 가 각각 0보다 많음(읽기만 하므로 승인 불필요).
- [ ] **Step 5:** 커밋 `feat: promo pool reader for public quiz questions`

### Task 4: 고르기와 상태 — `promo/pick.py`, `promo/state.py`, 이모지 표

**Files:**
- Create: `pipeline/alias_pipeline/promo/__init__.py`, `promo/state.py`, `promo/pick.py`, `promo/chosung.py`
- Create: `content/promo/deny_artists.json` (`["가수", ...]`)
- Create: `content/promo/emoji_songs.json` — `[{"artist","title","emoji"}]` 약 150곡, **Task 3 pool 의 `song` 문제에 있는 곡만**(정규화 키 `alias_pipeline.text.norm` 로 일치)
- Test: `pipeline/tests/test_promo_pick.py`

**Interfaces:**
- Produces:
  - `PromoState(BaseModel)`: `used: dict[str, str]`(question_id → YYYY-MM-DD), `next_a: int`(A 형식 순번), `next_cm: int`, `last_success_day: str|None`. `load_state(path) -> PromoState`, `save_state(path, st)`(원자적 쓰기, `generate/state.py` 의 `_write_atomic` 재사용).
  - `A_FORMATS = ("emoji","chosung","mosaic","year")`, `CM_REFS = ("cm_kpop","cm_anime")`, `REUSE_DAYS = 60`.
  - `chosung(title: str) -> str|None` — 한글 음절만 초성으로, 공백 유지, 한글이 2자 미만이면 None.
  - `eligible(pool: list[dict], st: PromoState, today: date, suspects: set[str], deny: set[str]) -> list[dict]` — 60일·의심·DENY 가수 제외.
  - `pick_pack(pool, st, today, suspects, deny, emoji_table, prefer_quiz_id: str|None) -> PackPlan`
    `PackPlan(BaseModel)`: `a: list[AItem]`(0~2), `b: list[dict]`(본곡+예비 0~2), `cm: CmItem|None`, `short: list[str]`(부족 사유).
    `AItem`: `format`, `questions: list[dict]`(3개, 각 PoolQ + 형식별 `prompt` 필드: emoji 문자열 / 초성 / 보기 연도 4개). `CmItem`: `ref`, `questions`(3개).
  - B 고르기 순서: `prefer_quiz_id`(그날 P5 가 공개한 퀴즈)의 `song` → 이모지 표에 있는 곡 → `play_count` 높은 퀴즈의 `song`. 커뮤니티 `cm_kpop` 은 `song`(초성 또는 이모지 프롬프트), `cm_anime` 은 퀴즈 제목에 `애니|애니메이션|만화|게임` 이 있는 문제, 없으면 `photo`.
- `pick_pack` 는 상태를 바꾸지 않는다(사용 기록은 Task 7 이 성공한 항목만 넣는다).

- [ ] **Step 1: 실패하는 테스트**:
  - `chosung_converts_hangul_and_skips_english` (`"벚꽃 엔딩"→"ㅂㄲ ㅇㄷ"`, `"Dynamite"→None`, `"Love 1"→None`)
  - `eligible_drops_used_within_60_days_but_not_61`
  - `eligible_drops_suspects_and_denied_artists`
  - `pick_rotates_a_formats_and_advances_two` (`next_a=3` → `year`,`emoji`)
  - `pick_skips_exhausted_format_and_notes_short` (emoji 표 전부 사용됨 → 다음 형식으로, `short` 에 사유)
  - `pick_never_takes_two_questions_from_one_quiz_in_a_pack`
  - `chosung_format_excludes_songs_without_hangul_title`
  - `year_prompt_uses_the_question_options`
  - `b_prefers_todays_p5_quiz_then_emoji_table`
  - `cm_alternates_and_anime_falls_back_to_photo`
- [ ] **Step 2:** `pytest pipeline/tests/test_promo_pick.py -q` → FAIL
- [ ] **Step 3:** 구현. 이모지 표는 Task 3 pool 을 보고 사람이 알아볼 유명곡 150곡으로 만든다(곡마다 이모지 2~5개, 곡명 글자를 그대로 이모지로 옮기지 않는다).
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `feat: promo picking, 60-day reuse rule and emoji song table`

### Task 5: 영상 만들기 — `promo/render.py`

**Files:**
- Modify: `pipeline/requirements.txt` (`Pillow>=11`, `imageio>=2.34`, `imageio-ffmpeg>=0.5`) → `.venv` 에 설치
- Create: `pipeline/alias_pipeline/promo/render.py`
- Test: `pipeline/tests/test_promo_render.py`

**Interfaces:**
- Consumes: Task 4 의 `AItem`, B 항목 dict.
- Produces:
  - `Fonts(text: Path, emoji: Path)`; `load_fonts(env) -> Fonts`(Global Constraints 의 기본 경로).
  - `render_a(item: AItem, out: Path, fonts: Fonts, images: dict[str, Path]) -> RenderResult`
  - `render_b(song: dict, out: Path, fonts: Fonts) -> RenderResult`
  - `render_card(questions: list[dict], out_png: Path, fonts: Fonts, images: dict[str, Path]) -> None` (커뮤니티 이미지 1080×1350, 문제 3개, 정답은 넣지 않음)
  - `RenderResult(BaseModel)`: `path`, `seconds: float`, `frames: int`.
  - 장면 길이(초)는 Global Constraints 값을 상수 `A_Q_SEC=6, A_ANSWER_SEC=2, END_SEC=2, B_COUNT_SEC=10, B_ANSWER_SEC=3` 로 둔다.
  - mosaic: 문제 4초 동안 블록 크기 `[64, 32, 16, 8]` 순서로 1초씩 풀고, 정답 2초는 원본.
  - 프레임은 바뀌는 순간에만 새로 그리고 같은 프레임은 재사용해 쓴다(imageio `get_writer(fps=30, codec="libx264", pixelformat="yuv420p", macro_block_size=8)`).
  - 색·배치는 사이트 색(`css/` 의 주 색)에 맞춘다(구현자 판단).

- [ ] **Step 1: 실패하는 테스트**:
  - `render_a_makes_22_second_vertical_video` (imageio 로 다시 읽어 크기 1080×1920, 길이 22±0.1초)
  - `render_b_makes_15_second_video`
  - `first_second_already_shows_the_question` (0.5초 프레임이 빈 배경과 다름)
  - `emoji_font_draws_color` (`render_a` emoji 항목의 0.5초 프레임에서 회색이 아닌 픽셀 존재 — 실패하면 Ruling: 이모지 형식을 A_FORMATS 에서 빼고 사유를 ledger 에 적는다)
  - `render_card_is_1080x1350_png`
- [ ] **Step 2:** `pytest pipeline/tests/test_promo_render.py -q` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** → PASS. 만든 영상 하나를 사용자에게 보여 줄 수 있게 스크래치 폴더에 남긴다.
- [ ] **Step 5:** 커밋 `feat: render promo shorts and community card`

### Task 6: 사진 받기와 묶음 문서 — `promo/assets.py`, `promo/pack.py`

**Files:**
- Create: `pipeline/alias_pipeline/promo/assets.py`, `promo/pack.py`, `promo/copy.py`(문구 틀)
- Test: `pipeline/tests/test_promo_pack.py`

**Interfaces:**
- Consumes: 기존 `Http`(httpx 래퍼), Task 4 `PackPlan`.
- Produces:
  - `fetch_images(http, questions, cache_dir: Path) -> tuple[dict[str, Path], list[str]]` — question_id → 파일, 실패한 question_id 목록. 200 이고 Pillow 로 열리는 것만 성공. 크기 상한 10MB.
  - `play_url(q: dict, ref: str) -> str` (Global Constraints 의 링크 형식, slug 우선)
  - `write_pack(day_dir: Path, plan: PackPlan, files: dict[str, str], today: date, short: list[str]) -> Path` — `pack.md` 구성: 오늘 할 일 체크리스트 → A1·A2(제목, 설명, 해시태그, 고정 댓글, 사진 출처) → B1(붙일 곡, "앱에서 곡 시작 지점을 후렴 쪽으로 맞추고 카운트다운 10초 안에 들리게", 정답 공개 시점 10초, 예비 곡 B1b) → 커뮤니티 글(제목, 본문, 이미지, 링크, 어울리는 곳) → 부족 사유. 붙여넣을 값은 항목마다 코드 블록.
  - `copy.py`: 형식·ref 별 틀 목록(각 3개 이상)을 날짜로 돌려 쓴다. 문구 예: A 이모지 제목 `"이모지만 보고 노래 맞히기 🎵 3문제 | 몇 개 맞혀요?"`.
  - `sync_pack(day_dir: Path, sync_root: Path|None) -> str|None` — 복사한 경로 또는 None, 실패는 예외 대신 None + 사유 반환.

- [ ] **Step 1: 실패하는 테스트**:
  - `failed_image_is_reported_not_raised` (404, 이미지 아닌 본문, 너무 큼)
  - `play_url_prefers_slug_and_adds_ref`
  - `pack_md_has_each_video_section_and_links_with_ref` (`ref=yt_a` 2번, `ref=yt_b` 1번, `ref=cm_` 1번)
  - `pack_md_quotes_photo_credit_from_explanation`
  - `titles_are_at_most_100_chars_and_hashtags_3_to_5`
  - `pack_md_lists_shortages`
  - `sync_copies_folder_and_survives_missing_root`
- [ ] **Step 2:** `pytest pipeline/tests/test_promo_pack.py -q` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `feat: promo pack document, copy templates and photo fetch`

### Task 7: 실행 흐름 — `promo/run.py`

**Files:**
- Create: `pipeline/alias_pipeline/promo/run.py`, `pipeline/alias_pipeline/promo/__main__.py`(`python -m alias_pipeline.promo run [--force]`, 사람이 직접 돌릴 때)
- Modify: `pipeline/alias_pipeline/generate/deps.py` — `LocalGenDeps.node` 가 다른 CLI 도 부를 수 있게 `cli` 인자(기본 기존 값) 추가, 또는 `promo` 전용 `LocalPromoDeps(LocalGenDeps)`(구현자 선택, 테스트는 가짜 deps 로)
- Test: `pipeline/tests/test_promo_run.py`

**Interfaces:**
- Consumes: Task 3 CLI, Task 4·5·6 함수, `generate/state.py`(그날 공개된 P5 퀴즈 id), `auto/audit.py` `load_audit_state` + `SUSPECT`.
- Produces:
  - `PromoSummary(BaseModel)`: `run_id`, `status: Literal["running","succeeded","skipped","failed"]`, `step`, `started_at`, `finished_at`, `reason`, `day_dir: str|None`, `videos: list[str]`(파일 이름), `community: str|None`(ref), `short: list[str]`, `synced_to: str|None`, `error`.
  - `run_promo(deps, *, runs_dir: Path, run_id: str, force: bool=False, progress=lambda s: None, deadline_s: int = 1800) -> PromoSummary` — 순서: 하루 1회 확인 → pool → refstats(실패해도 계속, `ref_stats.json` 은 성공했을 때만 갱신) → pick → 사진 → 영상 → 카드 → pack.md → 상태 저장(만든 항목의 question_id 만 `used` 에) → sync → `promo_runs.jsonl` 에 한 줄.
  - 결과: A·B·커뮤니티 중 하나라도 있으면 `succeeded`, 하나도 없으면 `failed`(`reason="no_material"`). 단계마다 deadline 을 넘었으면 `failed`(`reason="timeout"`), 만든 것은 폴더에 남긴다.

- [ ] **Step 1: 실패하는 테스트**:
  - `skips_when_succeeded_today_unless_forced`
  - `records_only_rendered_questions_as_used` (영상 하나 렌더 실패 → 그 문제들은 `used` 에 없음)
  - `succeeds_with_partial_pack_and_lists_shortage` (A 0개, B·커뮤니티 있음)
  - `fails_when_nothing_was_made`
  - `refstats_failure_does_not_fail_the_run`
  - `deadline_passed_fails_with_timeout`
  - `does_not_touch_alias_or_gen_logs`
  - `scrubs_secrets_from_error`
- [ ] **Step 2:** `pytest pipeline/tests/test_promo_run.py -q` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** → PASS, `pytest -q` 전체 통과
- [ ] **Step 5:** 커밋 `feat: daily promo run`

### Task 8: 서비스 `/promo`, 리포트 "유입" 섹션

**Files:**
- Modify: `pipeline/alias_pipeline/service/app.py` (`create_app(..., promoter: Promoter|None=None)`, `POST /promo`, `GET /runs/{id}` 가 `promo-` 접두사면 `promo_runs.jsonl` 에서 찾기)
- Modify: `pipeline/alias_pipeline/service/__main__.py` (promoter 연결)
- Modify: `pipeline/alias_pipeline/auto/monitor.py` (`build_promo_section(promo_runs, ref_stats, now) -> list[str]`, `write_report` 에서 생성 섹션 뒤에, 깨져도 별칭 리포트는 쓴다)
- Test: `pipeline/tests/test_service.py`, `pipeline/tests/test_auto_monitor.py`

**Interfaces:**
- Produces: `Promoter = Callable[[str, bool, Callable[[str], None]], PromoSummary]`. `POST /promo {force?: bool}` → 202 `{run_id:"promo-YYYYMMDD-HHMMSS"}` | 409 `{error:"running"}` | 503 `{error:"promoter_not_configured"}`. 인증·잠금은 `/generate` 와 같다(같은 `state["current"]`).
- 리포트 섹션 `## 홍보·유입`: 최근 홍보 실행 7개(날짜, 상태, 영상 수, 부족 사유), 출처별 표 `| 출처 | 7일 플레이 | 7일 세션 | 28일 플레이 | 28일 세션 |`, `ref_stats.json` 의 `generated_at`. 둘 다 없으면 섹션 없음.

- [ ] **Step 1: 실패하는 테스트** — `promo_returns_202_and_finishes`, `promo_conflicts_with_running_generate` (409), `promo_exception_releases_lock_and_logs_failure`, `promo_without_promoter_is_503`, `get_run_finds_promo_from_log`; monitor: `promo_section_lists_runs_and_ref_table`, `promo_section_absent_without_data`, `broken_promo_log_does_not_break_report`.
- [ ] **Step 2:** `pytest pipeline/tests/test_service.py pipeline/tests/test_auto_monitor.py -q` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** → PASS, `pytest -q` 전체 통과
- [ ] **Step 5:** 커밋 `feat: /promo endpoint and promo/traffic report section`

### Task 9: n8n — 생성 뒤 홍보, 디스코드 알림

**Files:**
- Modify: `pipeline/n8n/alias-pipeline-daily.json`
- Test: `pipeline/tests/test_n8n_workflow.py`

**Interfaces:**
- Consumes: Task 8 `/promo`, `/runs/{id}`.
- 노드(생성 노드들과 같은 모양): `홍보 요청`(POST `http://127.0.0.1:8765/promo`) → `홍보 응답 판단` → `홍보 시작됨?` → `홍보 30초 대기` ↔ `홍보 진행 확인` → `홍보 결과 판단` → `홍보 아직 실행 중?` → `홍보 디스코드 알림`. 생성 흐름이 끝나는 모든 갈래(생성 알림 뒤, 생성 skipped·실패 갈래)가 `홍보 요청` 으로 이어진다.
- 알림 문구: 성공 `"📦 오늘 홍보 묶음 준비됨 (영상 N개, 커뮤니티: cm_kpop) — docs/private/promo/YYYYMMDD/pack.md"` + 부족 사유 + `synced_to` 가 있으면 "드라이브에도 복사됨". 실패 `"⚠️ 홍보 묶음 실패: <reason>"`. skipped 는 알림 없음. 웹후크 URL 은 기존과 같이 환경변수에서.

- [ ] **Step 1: 실패하는 테스트** — `promo_follows_every_generate_ending`, `promo_nodes_poll_like_generate`, `promo_skip_sends_no_discord`, `workflow_has_no_secret_literals`(기존 검사 재사용).
- [ ] **Step 2:** `pytest pipeline/tests/test_n8n_workflow.py -q` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** → PASS
- [ ] **Step 5:** 커밋 `feat: n8n runs promo after generation and notifies Discord`
- [ ] **Step 6:** 서비스 재시작·n8n 재import·첫 실제 홍보 실행은 사용자 승인 후(운영 가이드 §8 의 재import 절차).

### Task 10: 문서 — 운영 가이드, 심사 신청서, 채널 문구

**Files:**
- Create: `docs/p6-marketing-ops-guide.md` (설계 §6-8 의 처음 한 번·매일·주 1회 단계를 그대로 풀어 쓴다. 채널 정보: A `UCkqbOUXJblp5f4k149JP0ZA`, B `UCeHdVv6UYXkm34VLeNzP4kA`, 채널 이름·설명·링크 문구, Cloudflare Pages 에서 Web Analytics 켜는 법, `PROMO_SYNC_DIR` 설정, 실패 표, 수동 실행 `python -m alias_pipeline.promo run --force`)
- Create: `docs/p6-youtube-api-audit.md` (짧게: 앱 이름, 목적, 범위 `https://www.googleapis.com/auth/youtube.upload` 만, 데이터 처리, 사용자 = 운영자 본인 채널, 개인정보처리방침 링크, 필요한 화면 캡처 목록. "통과 못 해도 직접 올리기로 계속" 명시)
- Modify: `docs/alias-pipeline-ops-guide.md` (§2-2 비밀값 표에 `PROMO_SYNC_DIR`·`PROMO_FONT`·`PROMO_EMOJI_FONT`, n8n 흐름 그림에 홍보 단계)
- Test: 없음(문서). 링크·경로가 실제 파일과 맞는지 `grep` 으로 확인.

- [ ] **Step 1:** 작성.
- [ ] **Step 2:** `grep -n "promo" docs/p6-marketing-ops-guide.md docs/alias-pipeline-ops-guide.md` 로 경로·명령이 Task 7·8 과 같은지 확인.
- [ ] **Step 3:** 커밋 `docs: P6 promo ops guide and YouTube API audit notes`
