# 별칭 파이프라인 P3 (n8n 자동 실행) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 매일(04:00, 그리고 PC 시작 시) n8n 이 로컬 FastAPI 서비스를 불러 새·변경 곡만 별칭을 만들고 HIGH 를 자동 반영·검증하며, 결과를 디스코드로 알린다.

**Architecture:** 로직은 `pipeline/alias_pipeline/auto/`(순수 Python, 외부 호출은 주입)와 `service/`(FastAPI, 127.0.0.1, Bearer 토큰). DB 쓰기는 지금처럼 Node CLI(`alias_apply.mjs`)가 Worker 관리자 API 로만 한다. n8n 은 HTTP 요청·대기·분기·알림만.

**Tech Stack:** Python 3.13, FastAPI·uvicorn, pydantic, pytest; Node 24(`node:test`); n8n(npm 전역); Discord 웹후크.

**Spec:** `docs/superpowers/specs/2026-12-15-alias-pipeline-p3-automation-design.md` (상위: `2026-11-25-quizrank-local-llm-alias-pipeline-design.md`)

## Global Constraints
- 서비스·n8n 은 `127.0.0.1` 에만 바인딩. 서비스의 모든 엔드포인트는 `Authorization: Bearer <PIPELINE_TOKEN>` 필수(`.dev.vars`).
- 비밀값(관리자 비밀번호, PIPELINE_TOKEN, 디스코드 웹후크)은 로그·응답 본문·runs.jsonl·워크플로 JSON·커밋에 넣지 않는다.
- 외부 프로세스는 `subprocess.run([...], shell=False)` 고정 인자만. 사용자 입력을 명령에 넣지 않는다.
- 운영 출력은 `docs/private/alias-runs/` 아래(커밋 제외). 자동 실행 폴더 이름 `auto-YYYYMMDD-HHMM`(batch_id 규칙 `[A-Za-z0-9_-]{6,64}`).
- HIGH 자동 반영 안전장치: 이번 실행의 HIGH 곡 수 > 40 또는 > 처리 곡 수의 30% 이면 반영하지 않고 `needs_review`.
- 20시간 규칙: 최근 20시간 안에 `succeeded` 실행이 있으면 `force` 없이는 건너뛴다.
- 테스트: Python `pipeline/.venv/Scripts/python -m pytest`, JS `npm test`. 둘 다 녹색이어야 태스크 완료.
- 시스템 변경(npm 전역 설치, 작업 스케줄러 등록)은 사용자 승인 후에만.

## Review Focus
1. 서비스가 실행 중 죽거나 PC 가 꺼져 run 이 `running` 으로 남음 → 다음 시작 때 오래된 `running` 은 `failed(interrupted)` 로 바꾸고 새 실행을 허용해야 한다 (Task 5 테스트).
2. `alias_apply.mjs` 가 503 재시도 끝에 실패(exit≠0) → run 은 failed, state.json 에 그 곡을 '처리함'으로 넣지 않아야 다음 실행이 다시 시도한다 (Task 4 테스트).
3. 새 문제가 기존 곡에 추가됨(같은 곡 키, 문제 id 증가) → 다시 처리 대상이어야 한다; 문제가 삭제돼 줄어든 곡은 대상이 아니다 (Task 2 테스트).
4. 대상 곡 0개 → enrich·apply 를 건너뛰고 succeeded(처리 0) 로 끝나야 한다(빈 폴더로 apply 를 부르지 않음) (Task 4 테스트).
5. HIGH 가 0개인데 LOW 만 있음 → apply 를 부르지 않고 LOW 검토 목록만 만든다 (Task 4 테스트).

---

### Task 1: 반영 검증 스크립트 `alias_verify`

**Files:**
- Create: `scripts/lib/alias_verify.mjs`, `scripts/alias_verify.mjs`, `test/alias_verify.test.js`

**Interfaces:**
- Produces: `verifyChange({ prevOptions, liveOptions, quizRows }) → { ok: boolean, problems: string[] }` — `quizRows` 는 같은 퀴즈의 `[{id, options}]`. 검사: (a) 새로 생긴 별칭 각각이 정답으로 인정, (b) 그 별칭이 이전 상태(prev aliases)로는 인정되지 않았음, (c) 원제(정답 제목) 계속 정답, (d) 같은 퀴즈의 다른 곡(정답 제목 plainKey 가 다른 문제) 어느 것도 그 별칭을 정답으로 인정하지 않음, (e) 별칭 외 필드(text·isCorrect·id·순서) 불변.
- CLI: `node scripts/alias_verify.mjs <batch_id>` — 관리자 로그인으로 `alias_changes` 를 batch 로 읽고(최신 변경만, 문제당 1건), 공개 읽기로 현재 행·같은 퀴즈 행을 읽어 검사. stdout 에 JSON 한 줄 `{"batch_id","checked","failed":[{"question_id","problems"}]}`. 실패가 있으면 exit 1.

- [ ] **Step 1: 실패하는 테스트** — `test/alias_verify.test.js`:
  - `verifyChange passes when only a working alias was added` (Nappa + aliases ['나빠'], 같은 퀴즈 'Too Bad' 행) → `{ok:true, problems:[]}`
  - `fails when the alias does not match` (aliases ['전혀다른말']) → problems 에 `not_accepted:전혀다른말`
  - `fails when another song in the quiz also accepts it` (다른 행 정답 '나빠요') → `accepted_by_other:...`
  - `fails when a non-alias field changed` (live 의 B 보기 text 변경) → `other_fields_changed`
- [ ] **Step 2:** `npm test` → 새 테스트 FAIL(모듈 없음).
- [ ] **Step 3:** 구현. 채점은 `js/utils/answer-match.js` + `js/data/phon-en.js`(setPhoneticDict), 제목은 `src/quality/alias.js` 의 `answerTitle`/`poolTitles` 재사용. CLI 의 .dev.vars 읽기·로그인은 `scripts/alias_apply.mjs` 와 같은 방식(비밀값 출력 금지).
- [ ] **Step 4:** `npm test` PASS. 실데이터 확인: `node scripts/alias_verify.mjs low-review` → `checked:210, failed:[]`.
- [ ] **Step 5:** 커밋 `feat: alias_verify checks applied aliases against the live grader`.

### Task 2: 상태 파일과 새·변경 곡 고르기

**Files:**
- Create: `pipeline/alias_pipeline/auto/__init__.py`, `pipeline/alias_pipeline/auto/state.py`, `pipeline/tests/test_auto_state.py`

**Interfaces:**
- Produces:
  - `State = dict[str, list[str]]` (곡 키 → 처리한 문제 id 정렬 목록)
  - `load_state(path: Path) -> State` (없으면 `{}`), `save_state(path: Path, state: State) -> None` (임시 파일 후 교체)
  - `seed_from_runs(run_dirs: list[Path]) -> State` — 각 폴더 results.jsonl 의 곡(오류 없는 것)의 문제 id
  - `select_new(targets: list[Song], state: State, max_songs: int) -> list[Song]` — 키가 없거나 `set(question ids) - set(state[key])` 가 비지 않은 곡, targets 순서 유지, 앞에서 max_songs 개
  - `mark_done(state: State, results: list[EnrichResult]) -> State` — `error` 없는 결과만 반영(문제 id 합집합)

- [ ] **Step 1:** 테스트: `select_new_picks_unknown_and_grown_songs`(새 곡·문제 늘어난 곡 선택, 문제 줄어든 곡·같은 곡 제외), `select_new_respects_max_songs`, `mark_done_skips_errored_results`, `seed_from_runs_reads_results`(tmp_path 에 results.jsonl 2줄), `save_then_load_roundtrip`.
- [ ] **Step 2:** pytest → FAIL. **Step 3:** 구현. **Step 4:** pytest PASS(전체).
- [ ] **Step 5:** 커밋 `feat: auto-run state picks only new or grown songs`.

### Task 3: LOW 검토 목록 자동화 `review.py`

**Files:**
- Create: `pipeline/alias_pipeline/auto/review.py`, `pipeline/tests/test_auto_review.py`

**Interfaces:**
- Produces:
  - `prefilter_reason(row: LowRow, other_titles: dict[str, dict[str, str]]) -> str | None` — `LowRow`(pydantic: key, artist, title, text, warnings) ; 반환 `meta | other_song | fragment | has_artist | has_title | too_long | None`. 규칙은 2026-12-15 수작업과 같다: warnings 에 meta_text/looks_like_credit → meta; 같은 가수의 다른 곡 제목·HIGH 별칭과 같음 → other_song; 기호 `| ' " ‘ ’ “ ” ( ) [ ] 【 】 「 」 『 』 : / – —`, ` - `, `#` 포함 → fragment; 가수명(정규화, 또는 3자 이상 라틴 낱말) 포함 → has_artist; 라틴 3자 이상 + 원제 앞 4자 포함 → has_title; 정규화 길이 > 15 → too_long.
  - `low_candidates(results: list[EnrichResult], other_titles) -> list[LowRow]` — LOW 별칭 중 prefilter 통과분
  - `other_titles_from(results) -> dict[가수 norm, dict[제목·HIGH별칭 norm, 곡키]]`
  - `write_review(rows: list[LowRow], dryrun_ok: set[tuple[str,str]], out_dir: Path) -> int` — 서버 dry-run 에서 새로 추가되는(song_key, alias)만 `review.md` 와 `approve.template.json`(approve:false) 로 쓰고 개수 반환.
- [ ] **Step 1:** 테스트(2026-12-15 실제 사례): `IVE 아이브 'Payback' MV`→fragment, `레드벨벳 'Feel My Rhythm' MV`→meta(검증기 경고), Hellevator 의 `소리꾼`(같은 가수 Thunderous 의 HIGH)→other_song, `에픽하이 – Fan`→fragment, `아이브 Either Way`→has_artist, `봄날`→None, `퀸카`→None; `write_review` 는 dryrun_ok 에 든 것만 쓴다.
- [ ] **Step 2–4:** FAIL → 구현 → PASS.
- [ ] **Step 5:** 커밋 `feat: automated LOW review list (prefilter + server dry-run)`.

### Task 4: 자동 실행 오케스트레이터 `run_auto`

**Files:**
- Create: `pipeline/alias_pipeline/auto/run.py`, `pipeline/alias_pipeline/auto/node.py`, `pipeline/tests/test_auto_run.py`

**Interfaces:**
- Consumes: Task 2·3 함수, `run_enrich`, `load_targets`, `load_known_titles`.
- Produces:
  - `class Deps(Protocol)`: `export_targets() -> Path`; `enrich(targets: list[Song], out_dir: Path) -> dict`(run_enrich 요약); `apply(out_dir: Path, *, apply: bool, approve: Path | None) -> dict`(apply 리포트 JSON: `{"items":[...]}`); `verify(batch_id: str) -> dict`; `rollback_sql(batch_id: str) -> str`; `now() -> datetime`.
  - `node.py`: `NodeDeps(repo: Path)` — 위를 `subprocess.run(["node", "scripts/…", …], cwd=repo, shell=False, timeout=…)` 로 구현. apply 는 실행 후 폴더의 최신 `apply-*.json` 을 읽는다. exit≠0 이면 `StepFailed(step, stderr 마지막 500자, 비밀값 없음)`.
  - `RunSummary`(pydantic): `run_id, status(succeeded|failed|needs_review|skipped), step, started_at, finished_at, songs, high_songs, applied, unchanged, rejected, low_review, errors, latency_mean_s, latency_p95_s, out_dir, rollback_sql_path, high_list: list[str](최대 15, "가수 - 원제 → 별칭"), error: str | None`
  - `run_auto(deps: Deps, *, runs_dir: Path, max_songs: int = 300, run_id: str, progress: Callable[[str,int,int],None] = noop) -> RunSummary` — 단계: 대상 → select_new(state 없으면 seed_from_runs(runs_dir 의 auto-* 외 기존 폴더)) → 0곡이면 succeeded → enrich → HIGH 안전장치 → (HIGH>0) apply(apply=True) → verify(실패면 failed) → rollback_sql 저장 → LOW: low_candidates → (있으면) 임시 approve-all 로 apply(apply=False) dry-run → write_review → mark_done+save_state → runs.jsonl 한 줄.
- [ ] **Step 1:** 가짜 Deps 로 테스트: `no_new_songs_succeeds_without_enrich_or_apply`, `high_guard_blocks_apply_and_marks_needs_review`(10곡 중 HIGH 4곡 → 40% > 30%), `apply_failure_fails_run_and_keeps_state`(state 불변), `verify_failure_fails_run`, `low_only_skips_apply_and_writes_review`, `success_appends_runs_jsonl_without_secrets`(runs.jsonl 에 `Bearer`/`PASSWORD` 문자열 없음), `state_seeded_from_existing_runs_on_first_run`.
- [ ] **Step 2–4:** FAIL → 구현 → PASS.
- [ ] **Step 5:** 커밋 `feat: run_auto orchestrates daily enrich, guarded HIGH apply, verify, review`.

### Task 5: FastAPI 서비스

**Files:**
- Create: `pipeline/alias_pipeline/service/__init__.py`, `service/app.py`, `service/__main__.py`, `pipeline/tests/test_service.py`
- Modify: `pipeline/requirements.txt` (+`fastapi>=0.115`, `uvicorn>=0.30`)

**Interfaces:**
- Produces: `create_app(*, token: str, runner: Callable[[str, int], RunSummary], runs_dir: Path, clock=datetime.now) -> FastAPI`
  - `GET /health` → `{ok, ollama: bool, last_run: RunSummary|None}` (ollama 확인 함수 주입 가능)
  - `POST /runs` 본문 `{max_songs: int = 300 (1~1000), force: bool = false}` → 202 `{run_id}` / 200 `{skipped: true, reason: "recent_success", last_run_id}` / 409 `{error: "running", run_id}`
  - `GET /runs/{run_id}` → RunSummary(진행 중이면 status running, step, done, total) / 404
  - 실행은 백그라운드 스레드 1개, 전역 락. 시작 시 runs.jsonl 에 `running` 으로 남은 오래된 run 은 `failed(interrupted)` 로 기록.
  - 토큰 비교는 `hmac.compare_digest`, 없거나 틀리면 401(본문에 토큰 정보 없음).
- `python -m alias_pipeline.service` → `.dev.vars` 의 `PIPELINE_TOKEN` 필수(없으면 종료), `uvicorn.run(app, host="127.0.0.1", port=8765)`.
- [ ] **Step 1:** 테스트(TestClient, 가짜 runner): `requires_bearer_token`, `post_runs_starts_and_get_reports_progress`, `second_post_while_running_is_409`, `recent_success_is_skipped_unless_force`, `stale_running_marked_interrupted_on_startup`, `max_songs_out_of_range_is_422`.
- [ ] **Step 2–4:** FAIL → `pip install -r requirements.txt` → 구현 → PASS.
- [ ] **Step 5:** 실제 기동 확인: `.dev.vars` 에 PIPELINE_TOKEN 생성(값은 출력하지 않음) → 서비스 실행 → `curl -H "Authorization: Bearer …" 127.0.0.1:8765/health` 200, 토큰 없으면 401, `netstat` 으로 0.0.0.0 바인딩 아님 확인.
- [ ] **Step 6:** 커밋 `feat: local FastAPI service for the daily alias run`.

### Task 6: n8n 설치와 워크플로 (사용자 승인·디스코드 웹후크 필요)

**Files:**
- Create: `pipeline/n8n/alias-pipeline-daily.json`(비밀값 없음), `pipeline/n8n/README.md`

- [ ] **Step 1 (승인):** `npm i -g n8n` 설치. 라이선스(Sustainable Use) 확인. 환경: `N8N_HOST=127.0.0.1`, `N8N_LISTEN_ADDRESS=127.0.0.1`, `N8N_DIAGNOSTICS_ENABLED=false`, `N8N_PERSONALIZATION_ENABLED=false`.
- [ ] **Step 2:** n8n 첫 실행·소유자 계정 생성은 **사용자가 직접**(비밀번호를 Claude 가 다루지 않음). 디스코드 웹후크 주소도 사용자가 n8n credential 에 직접 넣는다.
- [ ] **Step 3:** 워크플로: Schedule Trigger(매일 04:00) + n8n Trigger(Instance started) → HTTP Request(POST 127.0.0.1:8765/runs, Header Auth credential, 재시도 3회·30초) → IF skipped → 끝 / 202 → Loop: Wait 30s → GET /runs/{id} (최대 4시간) → Switch(status): succeeded → Discord 요약, needs_review → Discord 검토 필요, failed/연결 실패 → Discord 실패. Error Trigger 워크플로도 Discord 실패로.
- [ ] **Step 4:** JSON export → 비밀값 없음 grep 확인(`webhook`, `Bearer`, 토큰 값) → 커밋 `feat: n8n workflow for the daily alias run`.

### Task 7: 자동 시작과 종단 확인

- [ ] **Step 1 (승인):** 작업 스케줄러에 로그인 시 실행 항목 2개(서비스: `pipeline\.venv\Scripts\pythonw.exe -m alias_pipeline.service`, n8n: `n8n start`), 사용자 권한·창 없음. 등록 명령은 `pipeline/n8n/README.md` 에 기록.
- [ ] **Step 2:** 종단: n8n 에서 `max_songs: 5` 수동 실행 → 디스코드 요약 수신, `docs/private/alias-runs/auto-*` 생성, verify 0 실패, rollback.sql 생성, runs.jsonl 한 줄. 실패 경로: 서비스 끈 상태로 실행 → 디스코드 실패 알림.
- [ ] **Step 3:** 재부팅(또는 로그아웃·로그인) 후 시작 실행이 20시간 규칙으로 건너뛰는지 확인.
- [ ] **Step 4:** `pipeline/README.md` 에 P3 운영 절차(켜기·끄기·강제 실행·되돌리기) 추가, 커밋 `docs: P3 operations`.
