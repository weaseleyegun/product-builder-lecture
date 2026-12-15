# 별칭 파이프라인 P3 — n8n 자동 실행 설계

상위 설계: `2026-11-25-quizrank-local-llm-alias-pipeline-design.md` (6.7 의 P3). 이 문서는 P3 만 다룬다.

## 1. 의도
지금은 사람이 명령을 하나씩 돌린다(대상 내보내기 → 별칭 생성 → HIGH 검토 → 반영 → 검증). P3 는 이걸 **매일 자동으로** 돌려
새로 추가·변경된 퀴즈 문제에도 한국 제목이 붙게 하고, 결과와 실패를 디스코드로 알린다.
면접 대응: "트리거 → 액션 → 오류 처리" 자동화(n8n ≈ Power Automate), API 기반 LLM 파이프라인, 운영 모니터링.

## 2. 목표 / 비목표 / 반목표
- 목표: 매일 1회 자동 실행, 새·변경 곡만 처리, HIGH 자동 반영, LOW 는 검토 목록, 디스코드 알림(성공 요약·실패), 실행 지표 기록.
- 비목표: LOW 자동 반영, 표시 이름(display) 적용, 영어 제목 한글 발음 채점 보강(별도 보류 작업), PC 가 꺼져 있을 때 실행(클라우드 이전).
- 반목표(이렇게 되면 실패): 자동 반영이 오답을 대량으로 정답 처리, 비밀값(관리자 비밀번호·웹후크 주소)이 로그·워크플로 JSON·디스코드에 노출, 로컬 서비스가 외부 네트워크에 열림.

## 3. 사용자가 정한 것 (2026-12-15)
- **HIGH 는 사람 확인 없이 자동 반영.** 반영 결과와 되돌리기 방법을 알림으로 보낸다. LOW 는 검토 목록만.
- **알림은 디스코드**(웹후크).
- **구조 A**: Python API 서버(FastAPI)를 두고 n8n 이 HTTP 로 부른다(Execute Command 노드 안 씀).

## 4. 접근 (검토한 것)
- **A. FastAPI 서비스 + n8n HTTP (선택)** — 로직은 Python(pytest), n8n 은 스케줄·분기·재시도·알림. 상위 설계와 같다.
- B. n8n Execute Command 로 기존 CLI 실행 — 코드가 가장 적지만 n8n 이 기본으로 꺼 둔 위험한 노드를 켜야 하고 결과 해석이 문자열 파싱이 된다.
- C. 파이썬 + Windows 작업 스케줄러만 — n8n 학습 목적에 맞지 않는다.

## 5. 설계

### 5.1 흐름
```
[n8n] 스케줄(매일 04:00) ─┐
[n8n] n8n 시작 시 ────────┴→ POST /runs  (Bearer 토큰)
                              ├ 202 {run_id}        → 30초마다 GET /runs/{id} 로 끝날 때까지 기다림(최대 4시간)
                              ├ 200 {skipped: 최근 20시간 안에 성공한 실행 있음} → 끝
                              └ 409 (이미 실행 중) / 연결 실패 → 디스코드 '실패' 알림
                           → 결과 status=succeeded → 디스코드 '요약' 알림 / failed → '실패' 알림
```
n8n 은 PC 가 꺼져 있던 동안의 스케줄을 몰아서 돌리지 않는다. 그래서 **n8n 시작 시에도** 실행을 요청하고, 서비스가 "최근 20시간 안에 성공한 실행이 있으면 건너뜀"으로 중복을 막는다.

### 5.2 Python 서비스 (`pipeline/alias_pipeline/service/`)
- FastAPI + uvicorn, **127.0.0.1:8765 에만 바인딩**. 모든 요청에 `Authorization: Bearer <PIPELINE_TOKEN>`(`.dev.vars`, n8n credential 에만 저장).
- `GET /health` — 서비스·Ollama 응답 여부, 마지막 실행 요약.
- `POST /runs` — 한 번에 하나만 실행(진행 중이면 409). 본문 `{ "max_songs": 300, "force": false }`.
- `GET /runs/{id}` — `queued|running|succeeded|failed`, 단계, 진행 곡 수, 요약.
- 실행(run) 단계, 각 단계는 다시 돌려도 같은 결과(멱등):
  1. **대상 내보내기** — `node scripts/alias_targets.mjs` 를 고정 인자로 실행(쉘 없이, 공개 읽기 키만 씀).
  2. **새·변경 곡 고르기** — 상태 파일 `docs/private/alias-runs/auto/state.json`(곡 키 → 처리한 문제 id 목록)과 비교해 새 곡, 또는 문제 id 가 늘어난 곡만 고른다. 한 번에 최대 `max_songs`곡(밀린 곡이 많으면 여러 날에 나눠 처리).
     처음 켤 때는 지금까지 사람이 처리한 실행(kall-qwen3-8b, pilot100b 등)의 곡을 '처리함'으로 채워 넣는다(같은 곡을 다시 돌리지 않게).
  3. **별칭 생성·검증** — 기존 `run_enrich`(이어하기 포함)를 그대로 부른다. 출력 폴더 `docs/private/alias-runs/auto-YYYYMMDD-HHMM/`(이름이 batch_id).
  4. **HIGH 자동 반영** — `node scripts/alias_apply.mjs <폴더> --live --apply`(재시도 내장). 안전장치: 이번 실행의 HIGH 가 **곡 수의 30% 초과 또는 40곡 초과**면 반영하지 않고 "검토 필요"로 알린다(검증기 이상 징후).
  5. **반영 검증** — 반영된 문제를 다시 읽어 채점기로 확인하는 기존 검증 스크립트를 정식 스크립트로 옮겨 실행(`scripts/alias_verify.mjs <batch_id>`: 새 별칭이 정답·원제 유지·다른 문제 오인정 없음). 실패가 하나라도 있으면 run 은 failed, 되돌리기 SQL 을 만든다.
  6. **LOW 검토 목록** — 2026-12-15 에 손으로 한 거르기(영상 제목 조각·부가 설명·다른 곡 제목·가수명 포함 제거 → 서버 dry-run 으로 이미 정답인 것 제거)를 `review.py` 로 옮겨 `review.md` + `approve.template.json` 을 만든다. 승인은 지금처럼 사람이 `--approve` 로 반영.
  7. **되돌리기 SQL** — `node scripts/alias_apply.mjs --rollback-sql <batch_id>` 결과를 폴더에 저장.
  8. **상태·지표 기록** — 처리한 곡을 state.json 에 추가, 실행 지표를 `docs/private/alias-runs/auto/runs.jsonl` 에 한 줄(상위 설계 6.5: 시작·종료, 곡 수, HIGH/LOW/탈락 사유별 수, 반영·거절 수, 지연 평균·p95, 오류).
- 비밀: 관리자 비밀번호는 Node CLI 가 `.dev.vars` 에서 읽는다(서비스는 다루지 않음). 로그·응답·알림에 비밀값을 넣지 않는다.

### 5.3 n8n
- `npm` 전역 설치, 127.0.0.1:5678, 소유자 계정(로그인) 켬, 텔레메트리 끔. 라이선스(Sustainable Use)는 개인 내부 자동화로 허용 범위 — 설치 시 확인.
- 워크플로 1개 `alias-pipeline-daily`: Schedule Trigger + n8n Trigger(시작 시) → HTTP Request(POST /runs, 재시도 3회) → Wait/Loop(GET /runs/{id}) → IF(status) → Discord(웹후크) 요약/실패.
- 워크플로 JSON 은 비밀값을 뺀 채 `pipeline/n8n/alias-pipeline-daily.json` 로 커밋한다.
- 디스코드 메시지: 날짜, 처리 곡 수, HIGH 반영 수와 곡 목록(최대 15개), 거절·이미 정답 수, LOW 검토 대기 수와 파일 경로, 되돌리기 SQL 경로, 오류·지연. 실패 시 단계·오류 요약.

### 5.4 자동 시작
- Windows 로그인 시 서비스와 n8n 을 띄우는 작업 스케줄러 항목 2개(사용자 권한, 창 없이). Ollama 는 이미 자동 시작.
- 설치·등록 명령은 운영 가이드(P4)에 남긴다.

## 6. 테스트
- 서비스: pytest + FastAPI TestClient. 토큰 없으면 401, 동시 실행 409, 20시간 안 성공 시 건너뜀, 새·변경 곡 고르기, HIGH 안전장치 임계값, 단계 실패 시 failed 와 이유. 외부(Node CLI·Ollama·HTTP)는 주입해서 가짜로 바꾼다.
- `review.py`: 2026-12-15 의 실제 검토 결과(제외 이유별 예)로 회귀 테스트.
- 종단: 실제 n8n 에서 `max_songs: 5` 로 한 번 돌려 디스코드 알림·반영·검증·되돌리기 SQL 생성까지 확인.

## 7. 위험
- **HIGH 자동 반영 오류** → 안전장치(비율·개수 상한), 반영 직후 검증, 매 실행 되돌리기 SQL, 디스코드에 반영 목록.
- **영어·J-pop 곡은 사람이 아직 안 본 분야** → 첫 몇 번은 알림의 HIGH 목록을 사용자가 훑는다. 골든셋에는 영어 곡도 있고 HIGH 100% 였다.
- **Worker 간헐 503** → 반영 CLI 재시도, 그래도 실패하면 failed 알림(다시 돌려도 안전).
- **PC 꺼짐·절전** → 시작 시 실행 + 20시간 규칙. 실행 중 꺼지면 다음 실행이 이어하기.

## 8. 빌더 몫
포트 번호, 폴링 간격, 디스코드 메시지 세부 문구, review.py 의 규칙 구현 세부, 작업 스케줄러 등록 방식.
