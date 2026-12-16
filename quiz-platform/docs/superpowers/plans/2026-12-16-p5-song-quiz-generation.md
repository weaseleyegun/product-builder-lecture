# P5 노래 퀴즈 자동 생성 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 매일 노래 퀴즈 1개를 자동으로 만들어 초안으로 올리고, 사람 검수 결과를 쌓아 형식별 자동 공개로 넘어갈 수 있게 한다.

**Architecture:** 기존 별칭 서비스(FastAPI, `pipeline/alias_pipeline`)에 `generate` 패키지와 `POST /generate` 를 붙인다. Python 이 주제·곡 목록(LLM)·근거 대조·판정·기록을 맡고, 영상 찾기·초안 조립·관리자 API 호출은 Node CLI(`scripts/gen_song_quiz.mjs`)가 기존 라이브러리로 한다. Worker 에 관리자 API 두 개(퀴즈 읽기, 비공개)를 더한다.

**Tech Stack:** Python 3.13 + FastAPI + pydantic + httpx(기존 `Http`), Ollama qwen3:8b(기존 `OllamaClient`), Node 24(node:test), Cloudflare Worker + Supabase, n8n.

**Spec:** `docs/superpowers/specs/2026-12-16-p5-content-generation-design.md`

## Global Constraints

- 하루 1개. 그날 성공한 생성(초안 등록까지)이 있으면 `force` 없이는 건너뛴다(별칭의 20시간 규칙과 같은 방식, 기준은 "같은 날짜").
- LLM 곡 후보 약 45개 → 통과 곡 **30곡 미만이면 그 주제 실패**, 다음 후보 주제로 **최대 3번**.
- 검수 대기 중인 P5 초안이 **5개 이상**이면 생성하지 않고 "검수 대기 N개" 를 알린다. 초안 API 가 429(대기열 상한 30)면 그날 "대기열 가득" 으로 건너뛴다. 상한은 바꾸지 않는다.
- 기존 퀴즈와 곡이 **50% 넘게** 겹치거나 제목이 같으면 그 주제를 버린다.
- 구간: 시작 = `max(10, min(round(dur*0.28), dur-30))`, 끝 = 시작+10. 보기 4개(같은 퀴즈의 다른 곡 3개). 기존 `buildDraft` 와 같은 규칙.
- 약한 매칭(가수명 확인 실패) 영상은 쓰지 않는다. LLM 은 영상 ID 를 만들지 않는다.
- 근거 판정은 곡마다 `confirmed | contradicted | none`. `contradicted` 는 버린다. `none` 이 하나라도 있으면 기계 판정은 "자동 공개 불가".
- 설명(약 300자)에는 근거로 확인된 사실만. 검사기를 통과 못 하면 틀 문구로 대체한다.
- 초안 등록은 `POST /api/admin/drafts {kind:'quiz', draft}`(source 는 서버가 `daily` 로 저장). P5 생성물 구분은 `auto/generate_state.json` 의 퀴즈 ID 로만 한다. DB 스키마는 바꾸지 않는다.
- 사람 결과: 문제 추가·삭제, `video_id`, `start_time`·`end_time`, `answer`, 보기 텍스트·정답 표시가 하나라도 바뀌면 `edited`. 별칭은 비교에서 뺀다. 제목·설명만 바뀐 것은 `as_is`. 공개 안 된 채 `hidden` 이거나 404 면 `rejected`.
- 연속 통과: 기계 판정 `ok` 인 초안이 `as_is` 로 공개되면 +1, `edited`/`rejected` 면 0. 기계 판정 `not_ok` 초안은 영향 없음. 14일 넘게 `pending` 인 `ok` 초안은 건너뛴다(끊지도 늘리지도 않음). 기준 **20**.
- 자동 공개 스위치: `docs/private/alias-runs/auto/generate_config.json` 의 `{"auto_publish": {"song_quiz": false}}`. 켜는 경로는 사람이 실행하는 `python -m alias_pipeline.generate enable song_quiz` 하나뿐이며 연속 수 < 20 이면 거부한다. 서비스·n8n 코드에는 켜는 경로가 없다(끄는 경로만).
- 자동 공개 뒤: P5 공개 퀴즈에 점검 의심(`audit_state` 의 열린 의심)이 생기면 `unpublish` + 디스코드. 자동 공개된 퀴즈를 사람이 고치거나 내리면 스위치를 끈다.
- 비밀값(토큰·웹후크·관리자 비밀번호)은 `.dev.vars` → 환경변수로만. 로그·리포트·실행 폴더·커밋에 남기지 않는다(기존 `LocalDeps._scrub` 사용).
- 생성 실패는 별칭 실행 기록(`runs.jsonl`)을 바꾸지 않는다. 생성 기록은 `auto/gen_runs.jsonl`.
- Worker 배포, n8n 재import, 실제 초안 등록은 사용자 승인 뒤에 한다(실행자가 멈추고 묻는다).

## Review Focus

1. LLM 이 같은 곡을 표기만 다르게 두 번 내놓음 → 정규화 키(`alias_pipeline.text` 의 `norm`)로 합쳐 한 번만 검사·출제. (Task 5 테스트)
2. 서로 다른 곡이 같은 영상 ID 로 풀림 → 두 번째 곡은 버린다. (Task 3 테스트)
3. 주제 3개가 모두 실패 → 초안 없음, `gen_runs.jsonl` 에 실패와 주제별 사유, 디스코드 실패 알림, 별칭 기록 불변. (Task 9 테스트)
4. 사람이 P5 초안을 반려했거나 퀴즈가 사라짐(404) → `rejected` 로 기록, 연속 0. (Task 8 테스트)
5. Ollama 꺼짐·근거 소스 장애(403/503) → 곡 목록 단계는 실패로 기록(초안 없음), 근거 소스 장애는 해당 곡 `none`(자동 공개 불가) — 소스 장애로 `ok` 판정이 나오는 일은 없다. (Task 6·9 테스트)

---

### Task 1: Worker 관리자 API — 퀴즈 읽기·비공개

**Files:**
- Create: `src/routes/admin_content.js`
- Modify: `src/index.js` (라우팅: `/api/admin/content/` 로 시작하는 경로 → `handleAdminContent`)
- Test: `test/admin_content.test.js` (기존 `test/drafts.test.js` 의 가짜 supabase·요청 패턴을 따른다)

**Interfaces:**
- Produces: `GET /api/admin/content/quiz/:id` → 200 `{id, title, status, hidden_reason, questions:[{id, video_id, start_time, end_time, answer, options}]}` | 404. `POST /api/admin/content/quiz/:id/unpublish {reason}` → 200 `{id, status:'hidden'}`; `published` 가 아니면 409. 둘 다 관리자 전용(drafts.js 의 `authenticateAdmin` 과 같은 규칙 — 공용 함수로 옮겨 재사용).

- [ ] **Step 1: 실패하는 테스트** — `test/admin_content.test.js`:
  - `get returns status and questions for admin` (200, questions 길이·필드)
  - `get is 404 for unknown id`
  - `non-admin gets 403 on both routes`, `missing token gets 401`
  - `unpublish sets hidden with reason` (업데이트 호출에 `{status:'hidden', hidden_reason:'p5:<reason>'}`)
  - `unpublish on a draft or hidden quiz is 409`
- [ ] **Step 2:** `node --test test/admin_content.test.js` → FAIL(모듈 없음)
- [ ] **Step 3:** `handleAdminContent(request, env, path)` 구현. `hidden_reason` 은 `'p5:' + reason`(최대 200자).
- [ ] **Step 4:** `node --test test/admin_content.test.js` → PASS, `npm test` 전체 통과
- [ ] **Step 5: 커밋** `feat: admin API to read and unpublish a quiz`
- 배포(`wrangler deploy`)는 하지 않는다. Task 11 에서 사용자 승인 뒤 한다.

### Task 2: 노래 퀴즈 초안 조립을 공용 함수로 분리

**Files:**
- Create: `scripts/lib/song_draft.mjs`
- Modify: `scripts/build_song_quizzes.mjs` (자체 `buildDraft` 를 공용 함수 호출로 교체, 동작 불변)
- Test: `test/song_draft.test.js`

**Interfaces:**
- Produces: `buildSongDraft({ title, blurb, songs: [{answer, id, dur}], max = 30 }) → { title, description, questions }` (질문 형식은 기존과 같음: `{answer, options[{id,text,isCorrect}], videoId, startTime, endTime}`).

- [ ] **Step 1: 실패하는 테스트**: `clip start follows 28 percent rule` (dur 200 → start 56, end 66; dur 30 → start 10), `each question has 4 options with exactly one correct`, `duplicate video ids keep the first song only`, `caps at 30 songs`, `description mentions song count`.
- [ ] **Step 2:** `node --test test/song_draft.test.js` → FAIL
- [ ] **Step 3:** 기존 `buildDraft` 본문을 옮기고(캐시 조회·약한 매칭 판단은 호출 쪽에 남김), `build_song_quizzes.mjs` 는 이것을 부른다.
- [ ] **Step 4:** 새 테스트 PASS, `node scripts/build_song_quizzes.mjs build --dry` 의 출력(곡 수·✅/❌)이 바꾸기 전과 같음, `npm test` 통과
- [ ] **Step 5: 커밋** `refactor: share song quiz draft assembly`

### Task 3: Node CLI `gen_song_quiz.mjs`

**Files:**
- Create: `scripts/gen_song_quiz.mjs`, `scripts/lib/watch_info.mjs`
- Test: `test/gen_song_quiz.test.js`, `test/watch_info.test.js`

**Interfaces:**
- Consumes: `buildSongDraft`(Task 2), `resolveSong`·`oembedOk`(`lib/yt_resolve.mjs`), `strictMatch`(`lib/video_quality.mjs`), `classify`(`lib/answer_audit.mjs`), `validateQuizDraft`(`src/quality/validate.js`), Task 1 API.
- Produces (모두 `node scripts/gen_song_quiz.mjs <cmd> <in.json> <out.json>`, 성공 exit 0):
  - `resolve`: in `[{artist, title}]` → out `[{artist, title, ok, why, video_id, dur, channel, video_title, released}]`. `ok` 는 채택(약한 매칭 아님) + oEmbed 통과 + `classify` 가 `ok` + 같은 영상 ID 가 앞서 안 쓰였을 때만. `released` 는 watch 페이지 설명의 `Released on: YYYY-MM-DD` 또는 null.
  - `assemble`: in `{title, blurb, description?, songs:[{answer, id, dur}]}` → out `{draft, valid, errors}` (`description` 이 주어지면 그것을 쓴다).
  - `submit`: in `{draft, publish:false|true}` → out `{status:'created'|'duplicate'|'queue_full'|'error', id?, http}`. 429 → `queue_full`, 422 duplicate_title → `duplicate`. `publish:true` 면 등록 직후 `/api/admin/drafts/quiz/:id/publish`.
  - `status`: in `[id]` → out `[{id, found, status, hidden_reason, questions}]` (Task 1 GET).
  - `unpublish`: in `{id, reason}` → out `{ok, http}`.
- 로그인은 `build_song_quizzes.mjs` 와 같은 방식(.dev.vars, 출력 안 함). 네트워크 함수는 모듈 경계에서 주입 가능하게 해 테스트에서 가짜로 바꾼다.

- [ ] **Step 1: 실패하는 테스트**: `watch_info.test.js` — `parses Released on date from description`, `null when absent`, `reads owner channel name`. `gen_song_quiz.test.js` — `resolve drops weak matches`, `resolve drops second song with the same video id`, `resolve drops audit mismatch`, `submit maps 429 to queue_full`, `submit maps duplicate_title to duplicate`, `secrets never appear in output json`.
- [ ] **Step 2:** `node --test test/watch_info.test.js test/gen_song_quiz.test.js` → FAIL
- [ ] **Step 3:** 구현. watch 페이지는 기존 `playableInEmbed` 확인과 같은 HTML 에서 `shortDescription`·`ownerChannelName` 을 읽는다.
- [ ] **Step 4:** 두 테스트 PASS, `npm test` 통과
- [ ] **Step 5: 커밋** `feat: node CLI for song quiz generation steps`

### Task 4: 주제 틀·표·트렌드

**Files:**
- Create: `pipeline/alias_pipeline/generate/__init__.py`, `generate/templates.py`, `generate/trends.py`, `generate/data/agency_channels.json`, `generate/data/debut_years.json`
- Test: `pipeline/tests/test_gen_topics.py`

**Interfaces:**
- Produces:
  - `class Template(BaseModel)`: `key: str`, `fact: Literal["release_year","agency","generation"] | None`, `values: list[str]`, `title_fmt: str`, `blurb_fmt: str`.
  - `TEMPLATES: list[Template]` — 초기 4개: `year_hits`(fact `release_year`, 값 `"2000"`~작년, 제목 "{v}년 K-POP 히트곡 노래 맞히기"), `agency_hits`(fact `agency`, 값은 `agency_channels.json` 의 소속사들), `generation_idols`(fact `generation`, 값 `"2"`,`"3"`,`"4"`), `mood`(fact `None` — 자동 공개 대상 아님, 값 예: "비 오는 날","여름","겨울","드라이브").
  - `class Topic(BaseModel)`: `template: str`, `value: str`, `title: str`, `blurb: str`, `fact: str | None`, `share_score: float`, `verify_score: float`, `trend: str | None`.
  - `pick_topics(existing: ExistingIndex, trends: list[str], artist_index: dict[str, str], today: date, n: int = 3) -> list[Topic]` — 점수 높은 순 n개. `verify_score`: fact 있음 1.0 / 없음 0.2. `share_score`: 트렌드 일치 +1.0, 계절 일치(mood 값과 월) +0.5. 정렬 키 `(verify_score, share_score)` 내림차순, 동점은 `(template, value)` 로 결정적.
  - `class ExistingIndex`: `titles: set[str]`, `quiz_songs: dict[str, set[str]]`(quiz_id → 곡 키). `load_existing(targets_path: Path, extra_titles: set[str], extra_songs: dict[str, set[str]]) -> ExistingIndex` 는 `alias_targets.json` 의 `songs[].questions[].quiz_id` 별 곡 키에, 호출 쪽(Task 9)이 생성 기록에서 넘긴 제목·곡을 합친다.
  - `overlaps(index: ExistingIndex, song_keys: set[str]) -> bool` — 어떤 기존 퀴즈와 곡이 50% 넘게(`|교집합| / |song_keys| > 0.5`) 겹치면 True.
  - `fetch_trends(http: Http) -> list[str]` — 구글 트렌드 일간 RSS `https://trends.google.com/trending/rss?geo=KR` 의 `<title>` 들. 실패하면 `[]`.
  - `match_trends(trends, artist_index) -> list[str]` — 정규화 후 완전 일치하는 가수 이름(별칭 포함 `artist_index`: 정규화 이름 → 표시 이름).
  - 표: `agency_channels.json` = `{"SMTOWN": "SM", "JYP Entertainment": "JYP", "HYBE LABELS": "HYBE", "YG ENTERTAINMENT": "YG", ...}`(채널 표시 이름 → 소속사), `debut_years.json` = `{"정규화 가수명": 2009, ...}`. 세대 규칙: 데뷔 ~2004 → 1, 2005~2011 → 2, 2012~2017 → 3, 2018~ → 4 (`generation_of(year) -> str`).

- [ ] **Step 1: 실패하는 테스트**: `generation_boundaries` (2004→"1", 2005→"2", 2011→"2", 2012→"3", 2018→"4"), `topics_with_a_fact_rank_above_mood`, `trend_match_raises_share_score`, `trend_fetch_failure_still_returns_topics`, `existing_title_is_never_picked`, `overlap_over_half_is_detected`(16/30 True, 15/30 False), `pick_is_deterministic_for_the_same_day`.
- [ ] **Step 2:** `cd pipeline && PYTHONUTF8=1 .venv/Scripts/python -m pytest -q tests/test_gen_topics.py` → FAIL
- [ ] **Step 3:** 구현. 표는 처음에 주요 소속사 8개 안팎, 데뷔 연도는 DB 에 자주 나오는 아이돌 50팀 안팎으로 시작(손으로 관리하는 작은 표).
- [ ] **Step 4:** PASS, 전체 pytest 통과
- [ ] **Step 5: 커밋** `feat: P5 topic templates, tables and trends`

### Task 5: 곡 목록 생성(LLM)

**Files:**
- Create: `pipeline/alias_pipeline/generate/songlist.py`
- Test: `pipeline/tests/test_gen_songlist.py`

**Interfaces:**
- Consumes: `LLMClient.chat_json`(기존 `llm/base.py`), `Topic`(Task 4), `norm`(`alias_pipeline.text`).
- Produces: `class Candidate(BaseModel)`: `artist: str`, `title: str`, `key: str`, `claim: dict`. `propose_songs(llm: LLMClient, topic: Topic, avoid: set[str], n: int = 45) -> list[Candidate]` — 형식 오류는 `LLMFormatError` 를 그대로 올린다. 결과는 `key` 로 중복 제거, `avoid` 의 키 제외, 가수 1명이 전체의 1/3 넘으면 초과분 제거(한 가수 퀴즈 방지).
- 시스템 프롬프트 요지: 주제에 맞는 실제 발매곡만, JSON `{"songs":[{"artist","title","claim":{...}}]}`, 영상·링크 금지, 영어 제목은 영어 그대로·영어가 아닌 외국어 제목은 한국어 표기.

- [ ] **Step 1: 실패하는 테스트**(가짜 LLM): `duplicate_spellings_collapse_to_one`(예: "BTS - Spring Day" 와 "bts - spring day"), `avoid_keys_are_removed`, `one_artist_is_capped_at_a_third`, `format_error_propagates`, `prompt_contains_topic_title_and_no_video_request`.
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `feat: P5 song list proposal via LLM`

### Task 6: 근거 대조

**Files:**
- Create: `pipeline/alias_pipeline/generate/evidence.py`
- Modify: `pipeline/alias_pipeline/evidence/musicbrainz.py` (발매 연도 함수 추가)
- Test: `pipeline/tests/test_gen_evidence.py`

**Interfaces:**
- Consumes: Task 3 `resolve` 결과 행(dict), `Topic`, 표(Task 4), `Http`.
- Produces: `fetch_release_year(artist: str, title: str, http: Http) -> int | None`(musicbrainz.py; recording 검색, score ≥ 90 인 첫 결과의 `first-release-date` 연도; `SourceUnavailable` 이면 None). `check_song(topic: Topic, row: dict, http: Http) -> tuple[Literal["confirmed","contradicted","none"], str]`:
  - `release_year`: `row["released"]` 연도, 없으면 MusicBrainz. 값과 같으면 confirmed, 다르면 contradicted, 둘 다 없으면 none.
  - `agency`: `row["channel"]` → 표 → 소속사. 표에 있고 같으면 confirmed, 표에 있고 다르면 contradicted, 표에 없으면 none.
  - `generation`: 가수 정규화명 → 데뷔 연도 표 → 세대. 같으면 confirmed, 다르면 contradicted, 없으면 none.
  - fact 없음(mood): 항상 none.

- [ ] **Step 1: 실패하는 테스트**: 사실별 confirmed/contradicted/none 각 1개, `musicbrainz_outage_yields_none_not_confirmed`, `youtube_released_on_wins_over_musicbrainz`, `mood_topic_is_always_none`.
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS, 전체 pytest 통과
- [ ] **Step 5: 커밋** `feat: P5 evidence check for topic facts`

### Task 7: 설명 문단

**Files:**
- Create: `pipeline/alias_pipeline/generate/describe.py`
- Test: `pipeline/tests/test_gen_describe.py`

**Interfaces:**
- Produces: `write_description(llm: LLMClient | None, topic: Topic, songs: list[str], artists: list[str]) -> str` — LLM 이 약 300자 소개를 쓰고 `check_description(text, allowed: set[str]) -> list[str]`(문제 목록)가 비면 그것을, 아니면 틀 문구(`topic.blurb` + 곡 수 + 가수 예시)를 돌려준다. 검사 규칙: 숫자는 `allowed`(주제 값, 곡 수) 밖이면 문제; "1위·최초·역대·밀리언·수상·차트" 같은 단정어가 있으면 문제; 길이 200~600자 밖이면 문제; URL 이 있으면 문제.

- [ ] **Step 1: 실패하는 테스트**: `unknown_number_is_rejected`, `superlative_is_rejected`, `topic_value_and_song_count_are_allowed`, `llm_failure_falls_back_to_template`, `fallback_mentions_song_count`.
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `feat: P5 quiz description with fact check`

### Task 8: 생성 기록·사람 결과·연속 수·스위치

**Files:**
- Create: `pipeline/alias_pipeline/generate/state.py`, `pipeline/alias_pipeline/generate/__main__.py`
- Test: `pipeline/tests/test_gen_state.py`

**Interfaces:**
- Produces:
  - `class GenEntry(BaseModel)`: `quiz_id: str`, `kind: str = "song_quiz"`, `title: str`, `created_at: str`, `machine_ok: bool`, `machine_why: list[str]`, `auto_published: bool`, `snapshot: list[dict]`(Task 3 status 의 questions 형식), `song_keys: list[str]`, `outcome: Literal["pending","as_is","edited","rejected"] = "pending"`, `outcome_at: str | None`.
  - `class GenState(BaseModel)`: `entries: list[GenEntry]`. `load_state(path) / save_state(path, state)`.
  - `classify_outcome(entry: GenEntry, status_row: dict) -> Literal["pending","as_is","edited","rejected"]` — Global Constraints 의 경계 그대로(별칭 제외, 제목·설명 무시, hidden 또는 `found:false` → rejected, draft → pending).
  - `streak(state: GenState, kind: str, now: datetime) -> int` — 생성 순서대로 `machine_ok` 만 보고, 14일 넘은 pending 은 건너뛰고, 가장 최근 끊김 이후의 as_is 수.
  - `pending_count(state, kind) -> int`.
  - `load_config(path) -> dict`, `disable(path, kind, reason)`(서비스가 쓰는 유일한 쓰기), 그리고 `__main__.py` 의 `enable <kind>` 명령만 `auto_publish[kind] = True` 를 쓴다(연속 수 < 20 이면 exit 1, 메시지 출력).
  - `__main__.py` 명령: `enable <kind>`, `status`(연속 수·대기 수·스위치 출력), `measure`(Task 10), `run [--force]`(서비스 없이 한 번 실행, 디버그용).

- [ ] **Step 1: 실패하는 테스트**: `start_time_change_is_edited`, `alias_only_change_is_as_is`, `title_only_change_is_as_is`, `hidden_or_missing_is_rejected`, `streak_counts_as_is_and_resets_on_edit`, `not_ok_entries_do_not_affect_streak`, `pending_over_14_days_is_skipped`, `enable_refuses_below_20`, `enable_writes_switch_at_20`, `no_module_other_than_main_writes_true`(소스에서 `auto_publish` 에 True 를 쓰는 곳이 `__main__.py` 의 enable 하나뿐임을 `ast` 로 확인).
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `feat: P5 generation state, outcomes and auto-publish switch`

### Task 9: 생성 실행(오케스트레이터)

**Files:**
- Create: `pipeline/alias_pipeline/generate/run.py`, `pipeline/alias_pipeline/generate/deps.py`
- Test: `pipeline/tests/test_gen_run.py`

**Interfaces:**
- Consumes: Task 3 CLI, Task 4~8 함수, 기존 `audit_state.json`(열린 의심), `StepFailed`(auto/run.py).
- Produces:
  - `class GenDeps(Protocol)`: `now()`, `llm() -> LLMClient`, `http() -> Http`, `node(cmd: str, payload, out_dir: Path) -> Any`(Task 3 CLI 호출), `targets_path() -> Path`. 알림은 서비스가 보내지 않고 n8n 이 결과(GenSummary)로 보낸다. 실구현 `LocalGenDeps` 는 `LocalDeps._node` 와 같은 방식(스크럽·타임아웃)으로 `scripts/gen_song_quiz.mjs` 를 부른다.
  - `class GenSummary(BaseModel)`: `run_id`, `status: Literal["running","succeeded","skipped","failed"]`, `step`, `started_at`, `finished_at`, `kind`, `reason: str | None`(skipped/failed 사유: `already_today | pending_backlog | queue_full | no_topic | llm_unavailable | ...`), `topic: dict | None`, `attempts: list[dict]`(주제별 `{title, stage_failed, why, counts:{proposed, evidence_ok, contradicted, none, video_ok}}`), `quiz_id`, `title`, `songs: int`, `machine_ok: bool | None`, `machine_why: list[str]`, `published: bool`, `streak: int`, `pending: int`, `unpublished: list[str]`, `switch_disabled: str | None`, `error: str | None`.
  - `run_generate(deps: GenDeps, *, runs_dir: Path, run_id: str, kind: str = "song_quiz", force: bool = False, progress=lambda s: None) -> GenSummary` 순서:
    1. 동기화: 기록의 모든 P5 ID 로 `status` → `classify_outcome` 갱신. 자동 공개된 항목이 `edited/rejected` 가 되면 `disable` + `switch_disabled`.
    2. 안전망: 스위치가 켜져 있을 때, P5 공개 퀴즈의 문제 ID 중 `audit_state` 에 열린 의심이 있으면 `unpublish(reason="audit")` 하고 `unpublished` 에 기록.
    3. 건너뛰기: 오늘 이미 `succeeded`(force 아니면) → `skipped/already_today`; `pending_count ≥ 5` → `skipped/pending_backlog`.
    4. 주제 최대 3개에 대해: 곡 목록 → 근거 대조(`contradicted` 제거) → `resolve` → 통과 30곡 미만이면 다음 주제. 30곡 넘으면 `confirmed` 우선으로 30곡. 겹침 50% 초과면 다음 주제.
    5. 설명 → `assemble`(valid 아니면 다음 주제) → 기계 판정(`machine_ok` = 모든 곡 confirmed ∧ 설명 검사 통과 ∧ 겹침 없음, `machine_why` 에 어긋난 이유).
    6. `submit(publish = 스위치 켜짐 ∧ machine_ok)` → `queue_full` 이면 `skipped/queue_full`; `created` 면 기록에 `GenEntry` 추가(스냅샷은 바로 `status` 로 읽어 저장).
    7. `gen_runs.jsonl` 에 요약 추가, 실행 폴더 `alias-runs/gen-YYYYMMDD-HHMMSS/` 에 주제 후보·곡 목록·근거·영상 판정·초안·판정을 JSON 으로 남긴다.
  - `LLMUnavailable` → `failed/llm_unavailable`(초안 없음). 다른 예외는 `failed` + 스크럽된 메시지.

- [ ] **Step 1: 실패하는 테스트**(가짜 deps): `happy_path_creates_one_draft_and_records_entry`, `already_today_skips_unless_force`, `five_pending_drafts_skip_with_backlog`, `queue_full_is_skipped_not_failed`, `three_failed_topics_fail_with_reasons_and_no_draft`, `contradicted_songs_never_reach_resolve`, `machine_ok_false_when_any_song_has_no_evidence`, `publish_only_when_switch_on_and_machine_ok`, `audit_suspect_unpublishes_auto_published_quiz`, `human_edit_of_auto_published_quiz_disables_switch`, `ollama_down_fails_without_draft`, `alias_runs_log_is_untouched`.
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS, 전체 pytest 통과
- [ ] **Step 5: 커밋** `feat: P5 generation run`

### Task 10: 측정 관문 (실모델, 초안 등록 없음)

**Files:**
- Modify: `pipeline/alias_pipeline/generate/__main__.py` (`measure`)
- Create: `pipeline/alias_pipeline/generate/measure.py`
- Test: `pipeline/tests/test_gen_measure.py`

**Interfaces:**
- Produces: `measure(deps, topics: list[Topic], out_path: Path) -> list[dict]` — 주제마다 곡 목록 → 근거 → resolve 까지만 하고 `{title, proposed, contradicted, none, confirmed, video_ok, usable}` 를 표(Markdown)로 쓴다. `submit` 은 부르지 않는다.

- [ ] **Step 1: 실패하는 테스트**: `measure_never_calls_submit`, `table_has_one_row_per_topic`.
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `feat: P5 measurement command`
- [ ] **Step 6: 실측** — `python -m alias_pipeline.generate measure`(틀 4개 × 값 2개 = 8주제, 실제 Ollama·유튜브). 결과 표를 `docs/private/alias-runs/gen-measure-YYYYMMDD.md` 에 두고 사용자에게 보여 준다. `usable ≥ 30` 인 주제 비율이 낮으면 클라우드 모델 전환 여부를 **사용자에게 묻는다**(답을 기다리는 동안 Task 11 은 진행).

### Task 11: 서비스·n8n·리포트·가이드 연결

**Files:**
- Modify: `pipeline/alias_pipeline/service/app.py`, `service/__main__.py`, `pipeline/alias_pipeline/auto/monitor.py`, `pipeline/n8n/alias-pipeline-daily.json`, `docs/alias-pipeline-ops-guide.md`
- Test: `pipeline/tests/test_service.py`, `pipeline/tests/test_auto_monitor.py`

**Interfaces:**
- Consumes: `run_generate`(Task 9), 기존 실행 큐(`state["current"]`, `lock`), Ollama 대기(이미 있음).
- Produces: `POST /generate {kind:"song_quiz", force:false}` → 202 `{run_id:"gen-..."}` | 409(무엇이든 실행 중) | 400(모르는 kind). `GET /runs/{id}` 가 `gen-` 실행도 돌려준다(`gen_runs.jsonl` 도 찾음). `create_app(..., generator: Callable | None = None)`. 리포트에 "생성" 섹션(최근 생성 3회, 단계별 탈락 합계, 기계 판정 ok 비율, 사람 결과 분포, 노래 퀴즈 연속 수 / 20, 대기 수, 스위치 상태).

- [ ] **Step 1: 실패하는 테스트**: `post_generate_runs_generator_and_get_reports_it`, `generate_while_alias_run_is_409`, `unknown_kind_is_400`, `generate_failure_does_not_touch_runs_jsonl`, `report_has_generation_section_with_streak`.
- [ ] **Step 2:** pytest → FAIL
- [ ] **Step 3:** 구현. n8n: 기존 "디스코드 알림" 뒤에 `POST /generate` → 30초 폴링 → 생성 결과 디스코드 알림(성공: 제목·곡 수·기계 판정과 이유·연속 수 / 실패·건너뜀: 사유) 노드를 잇는다. 별칭 실행의 성공·실패와 상관없이 잇는다. 가이드에 생성 단계, `enable` 명령, 비공개 처리, 장애 대응(대기열 가득·백로그·Ollama)과 n8n 재import 후 첫 시작 트리거 재시작 주의를 쓴다.
- [ ] **Step 4:** PASS, 전체 pytest·`npm test` 통과
- [ ] **Step 5: 커밋** `feat: wire P5 generation into the service, n8n, report and guide`
- [ ] **Step 6: 배포(사용자 승인 뒤)** — Worker `wrangler deploy`(Task 1 API), 서비스 재시작(실행 중이 아닐 때), n8n 워크플로 재import + node 재시작 두 번. `POST /generate {"force":true}` 로 1회 실제 생성해 초안이 관리자 화면에 보이는지 확인.
