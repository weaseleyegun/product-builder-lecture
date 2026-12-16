# 별칭 자동 파이프라인 운영 가이드

퀴즈 랭크(quiz-rank.com)의 영상 문제 정답에 **한국에서 통용되는 별칭**(예: "Dynamite" → "다이너마이트")을 붙이고, 정답과 영상이 어긋난 문제를 찾아내는 자동화 시스템의 운영 설명서다. 매일 새벽 사람이 손대지 않아도 돌고, 결과는 디스코드로 온다. 이 문서는 "평소에 무엇을 보고, 문제가 생기면 어떻게 하는가"를 다룬다.

- 설계 문서: `docs/superpowers/specs/2026-12-15-alias-pipeline-p3-automation-design.md`(자동화), `docs/superpowers/specs/2026-12-15-alias-pipeline-p4-audit-ops-design.md`(정답 점검·운영)
- 파이프라인 코드: `pipeline/alias_pipeline/` (생성·검증은 `pipeline/README.md`)

## 1. 구성

모든 구성 요소는 이 PC 안(127.0.0.1)에서만 서로 이야기한다. 밖으로 열린 포트는 없다.

```
 [Windows 작업 스케줄러]  로그인 시 시작
        |                        |
        v                        v
 [n8n  127.0.0.1:5678]  --->  [별칭 서비스  127.0.0.1:8765]  --->  [Ollama  127.0.0.1:11434]
  매일 04:00 / 시작 시             FastAPI + Bearer 토큰               모델 qwen3:8b (로컬 LLM)
  디스코드 알림                          |
        |                                | Node 스크립트 호출
        v                                v
   [디스코드 채널]            [Cloudflare Worker (운영 API)]  --->  [Supabase DB]
                              scripts/alias_apply.mjs            alias_changes 에 변경 기록
```

한 번의 실행 흐름:

1. n8n 이 서비스에 `POST /runs` 를 보낸다(Bearer 토큰). 서비스는 한 번에 하나만 돌린다.
2. 서비스가 운영 DB 에서 대상 곡을 내보내고(`scripts/alias_targets.mjs`), 새 곡·문제가 늘어난 곡만 고른다(최대 300곡).
3. 근거 수집 → Ollama 로 별칭 생성 → 규칙 검증으로 HIGH(자동 반영)/LOW(사람 검토) 등급을 나눈다.
4. 안전장치를 통과하면 HIGH 만 운영에 반영(`scripts/alias_apply.mjs`), 되돌리기 SQL 을 만들고, 반영 결과를 다시 읽어 검증한다(`scripts/alias_verify.mjs`).
5. 영상 문제의 **정답-영상 점검**: 영상 제목·채널을 가져와(`scripts/answer_audit.mjs`) 정답과 맞는지 보고, 애매한 것만 LLM 이 판정한다. 하루 최대 2,000문제, 같은 문제는 30일마다 다시 본다. 이 단계는 DB 를 고치지 않고 의심 목록만 만든다.
6. 결과를 `runs.jsonl`·`report.md` 에 기록하고, n8n 이 요약을 디스코드로 보낸다.

## 2. 처음부터 설치

저장소 루트: `C:\Users\main\Desktop\Dev\products\quiz-platform` (아래 명령은 루트에서 실행).

### 2-1. 파이썬·Ollama·Node

```powershell
cd pipeline
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
cd ..
npm install                      # 루트의 Node 의존성(scripts/ 가 쓴다)
winget install Ollama.Ollama
ollama pull qwen3:8b             # 기본 모델
```

Ollama 가 `127.0.0.1:11434` 에만 열려 있는지 확인: `netstat -ano | findstr 11434`.

### 2-2. 비밀값: `.dev.vars` (저장소 루트, git 에 올라가지 않음)

항목 **이름**만 적는다. 값은 이 문서·git·디스코드 어디에도 두지 않는다.

| 항목 | 용도 |
|---|---|
| `SUPABASE_URL` | Supabase 프로젝트 주소(관리자 로그인) |
| `SUPABASE_ANON_KEY` | Supabase 공개 키(로그인 요청용) |
| `ADMIN_EMAIL` | 관리자 계정 이메일(반영·검증 스크립트가 사용) |
| `ADMIN_PASSWORD` | 관리자 계정 비밀번호 |
| `PIPELINE_TOKEN` | 서비스 접속 토큰(16자 이상 무작위, 짧으면 서비스가 뜨지 않음) |
| `DISCORD_WEBHOOK_URL` | 디스코드 채널 → 연동 → 웹후크 URL |

n8n 에는 이 중 `PIPELINE_TOKEN`, `DISCORD_WEBHOOK_URL` 두 개만 **환경변수로** 전달된다(`pipeline/n8n/start-n8n.ps1` 이 `.dev.vars` 를 읽어 프로세스 환경에만 넣는다). 워크플로 JSON 에는 값이 없고 `$env.PIPELINE_TOKEN` 처럼 이름만 있다.

### 2-3. n8n

```powershell
npm i -g n8n                     # 현재 2.50.11
n8n import:workflow --input=pipeline\n8n\alias-pipeline-daily.json
n8n publish:workflow --id=hEV9o12ZZY7JfDbk
powershell -ExecutionPolicy Bypass -File pipeline\n8n\start-n8n.ps1
```

`http://127.0.0.1:5678` 에서 소유자 계정을 한 번 만든다("Connect a model" 은 필요 없음).

워크플로(`alias-pipeline-daily`)의 시작 방법은 세 가지다.

| 트리거 | 동작 |
|---|---|
| 매일 04:00 | 서비스에 실행 요청(최대 300곡) |
| n8n 시작 시 | 서비스가 뜰 시간을 주려고 90초 기다린 뒤 실행 요청. 잠자던 PC 가 04:00 을 놓쳤을 때를 메운다 |
| 수동 실행(5곡, 강제) | n8n 화면에서 Execute workflow. 20시간 규칙을 무시하고 5곡만 |

어느 쪽으로 시작하든 서비스는 실행 전에 Ollama 가 켜졌는지 확인하고, 꺼져 있으면 10초 간격으로 최대 5분 기다린다(단계 `waiting_ollama`). 부팅 직후 Ollama 가 서비스보다 늦게 떠서 실행이 enrich 단계에서 실패하던 문제(2026-12-16)를 막는다. 5분이 지나도 꺼져 있으면 그대로 시작하고, 기존처럼 'Ollama 연결 안 됨' 으로 실패를 알린다.

### 2-4. 로그인 시 자동 시작 (작업 스케줄러)

```powershell
$repo = 'C:\Users\main\Desktop\Dev\products\quiz-platform'
$svc = New-ScheduledTaskAction -Execute "$repo\pipeline\.venv\Scripts\pythonw.exe" -Argument '-m alias_pipeline.service' -WorkingDirectory "$repo\pipeline"
$n8n = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$repo\pipeline\n8n\start-n8n.ps1`"" -WorkingDirectory $repo
$trg = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$set = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'QuizRank Alias Service' -Action $svc -Trigger $trg -Settings $set
Register-ScheduledTask -TaskName 'QuizRank n8n' -Action $n8n -Trigger $trg -Settings $set
```

해제: `Unregister-ScheduledTask -TaskName 'QuizRank Alias Service','QuizRank n8n' -Confirm:$false`

서비스는 창 없이(`pythonw`) 도므로 출력은 `docs/private/alias-runs/auto/service.log` 로 간다. 서비스 상태 확인:

```powershell
$t = (Select-String -Path .dev.vars -Pattern '^PIPELINE_TOKEN\s*=\s*(.+)$').Matches[0].Groups[1].Value
Invoke-RestMethod http://127.0.0.1:8765/health -Headers @{ Authorization = "Bearer $t" }
```

`ok`, `ollama`(true 여야 함), `running`(실행 중인 run_id), `last_run` 이 나온다. 토큰 값을 화면·로그에 남기지 않도록 변수에만 담는다.

### 2-5. 결과가 쌓이는 곳

`docs/private/alias-runs/` (git 에 올라가지 않음)

| 파일 | 내용 |
|---|---|
| `auto/runs.jsonl` | 실행 1회당 1줄 요약(상태·곡 수·반영 수·오류…) |
| `auto/state.json` | 이미 처리한 곡과 문제 id |
| `auto/failures.json` | 생성 오류가 난 곡의 연속 오류 횟수 |
| `auto/audit_state.json` | 정답 점검 판정 기록(문제별) |
| `auto/audit-open.md` | **지금 열려 있는 의심 목록** |
| `auto/report.md` | 최근 14회 표·누적·진행·점검 지표 |
| `auto/service.log` | 서비스 로그 |
| `auto-YYYYMMDD-HHMMSS/` | 실행별 폴더: `results.jsonl`, `review.md`(LOW 검토), `approve.template.json`, `rollback.sql`, `apply-*.json`(반영 리포트), `audit.json`, `audit.md` |
| `auto/audit-sweep-*/` | 전수 점검(수동 CLI) 결과 |

## 3. 매일 운영

대부분의 날은 아무것도 안 해도 된다. 디스코드에 ✅ 가 오면 끝이다.

### 3-1. 디스코드 알림 읽기

```
✅ 별칭 자동 실행 완료 · auto-20261216-040001
처리 12곡 · HIGH 2곡 · 반영 3문제 · 이미 정답 1 · 거절 0
LOW 검토 대기 5개 · 생성 오류 0 · 지연 평균 8.1s / p95 14.2s
정답 점검 340문제 · 새 의심 2(영상 없음 1) · LLM 이 걸러낸 오탐 15
의심:
• 퀴즈 제목 · 정답 ↔ 영상 제목 (다른 곡)
HIGH:
• 가수 - 곡 → 별칭
폴더: ...\auto-20261216-040001
되돌리기 SQL: ...\rollback.sql
```

| 머리말 | 뜻 | 할 일 |
|---|---|---|
| ✅ 완료 | 정상 | 새 의심·LOW 대기가 있으면 3-3·3-4 |
| ⚠️ 검토 필요 | HIGH 곡이 너무 많아 **반영을 멈춤** | 3-2 |
| ❌ 실패 | 단계(`단계: …`)와 오류가 함께 표시됨 | 4장 대응표 |
| ❌ 시작하지 못했습니다 | 서비스에 연결 안 됨·HTTP 오류 | 4장 |

- 알림이 **없는** 날도 정상일 수 있다. 최근 20시간 안에 끝난 실행이 있으면 시작 시 실행은 조용히 건너뛴다(200 skipped). 이미 실행 중(409)이면 그 실행을 시작한 쪽이 결과를 알린다.
- 디스코드에는 **새** 의심 최대 5개만 나온다. 전체는 `auto/audit-open.md`.
- 메시지는 1,900자에서 잘린다. 전체는 실행 폴더에 있다.

### 3-2. needs_review: HIGH 를 사람이 확인하고 반영

처리 곡이 10곡 이상이고 HIGH 곡이 30% 를 넘으면(정상은 약 15%) 검증기 이상 징후로 보고 **HIGH 를 자동 반영하지 않는다.** 곡은 '처리함'으로 기록되므로 다음 실행은 뒤의 곡으로 넘어간다. 그 실행 폴더의 `results.jsonl`(또는 디스코드 HIGH 목록)을 눈으로 확인하고 괜찮으면 직접 반영한다.

```powershell
node scripts/alias_apply.mjs docs\private\alias-runs\<실행폴더>            # 먼저 DRY-RUN(아무것도 쓰지 않음)
node scripts/alias_apply.mjs docs\private\alias-runs\<실행폴더> --live --apply
node scripts/alias_apply.mjs --rollback-sql <실행폴더 이름> | Out-File -Encoding utf8 docs\private\alias-runs\<실행폴더>\rollback.sql
```

`--live` 는 운영 Worker, `--apply` 가 있어야 실제로 쓴다(없으면 검증만). 이상한 별칭이 많으면 반영하지 말고 프롬프트·검증 규칙 문제로 보고 개발자에게 넘긴다.

### 3-3. LOW 검토·승인

LOW 는 자동 반영되지 않는다. 사람이 고른 것만 들어간다.

1. 실행 폴더의 `review.md` 에서 후보를 읽는다(다른 곡 이름과 겹치는 것은 이미 걸러져 있다).
2. `approve.template.json` 에서 반영할 항목만 `"approve": true` 로 둔다.
3. 반영:

```powershell
node scripts/alias_apply.mjs docs\private\alias-runs\<실행폴더> --approve docs\private\alias-runs\<실행폴더>\approve.template.json --live --apply
```

### 3-4. 정답-영상 의심 목록 처리

`auto/audit-open.md` 에 열린 의심이 있다. 의심 종류:

| 종류 | 뜻 |
|---|---|
| 영상 없음(dead) | 영상이 삭제·비공개라 재생 불가 |
| 다른 곡(different) | 영상 제목·채널이 정답과 다르다고 LLM 이 판정 |
| 불확실(unsure) | LLM 이 판단하지 못했거나 오류 — 의심으로 남긴다 |

**자동으로 고치지 않는다.** 원인이 영상 교체인지 정답 오타인지는 사람이 봐야 하기 때문이다. 고칠 때의 순서:

1. 해당 문제를 유튜브에서 확인한다(영상이 맞는가, 정답이 맞는가).
2. **되돌리기 SQL 을 먼저 만들어 저장한다** — 고치기 전 값을 `UPDATE` 로 되돌리는 SQL 을 `docs/private/data-fixes/YYYY-MM-DD-설명-restore.sql` 에 저장한다(선례가 이 폴더에 있다).
3. Supabase SQL 편집기에서 고치는 SQL 을 실행한다.
4. 고친 문제는 다음 점검(최대 30일 이내, 영상·정답이 바뀐 문제는 곧바로)에서 다시 판정되어 목록에서 빠진다.

**LLM 이 틀린 경우(실제로는 맞는 문제)** 는 `auto/audit-ok.json` 에 적는다. 다음 실행부터 목록에서 빠지고 다시 판정하지 않는다. 그 문제의 정답이나 영상을 나중에 바꾸면 적어 둔 것은 효력을 잃고 다시 점검한다.

```json
{ "<question_id>": { "answer": "빅뱅 - Strong Baby", "video_id": "zDTsf5xw3Kg", "note": "승리 솔로곡" } }
```

question_id·answer·video_id 는 `audit-open.md` 나 `audit_state.json` 에서 그대로 옮긴다. 예: 그룹 멤버의 솔로곡, 일본 곡의 한자 제목과 로마자 표기(炎 = Homura). LLM 프롬프트에 이런 예외를 넣어 보았으나 8B 모델이 다른 곡(傘 ↔ SPECIALZ)까지 같은 곡으로 풀어 줘서 넣지 않았다.

유튜브가 제목·채널을 주지 않는 영상은 판단 근거가 없으므로 의심으로 올리지 않고 건너뛴다.

전수 점검(처음 한 번, 또는 기준을 바꾼 뒤)은 수동 CLI 다. 디스코드 알림도 `runs.jsonl` 기록도 없다.

```powershell
cd pipeline
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python -m alias_pipeline.auto.audit_cli --all      # --max N 으로 개수 제한 가능
```

서비스가 작업 중이면(`auto/current.json` 존재) 거절한다 — 끝난 뒤 다시 한다. 결과는 `auto/audit-sweep-*/` 와 `audit-open.md`.

## 4. 장애 대응표

| 증상 | 원인 | 조치 |
|---|---|---|
| 디스코드 "서비스 연결 실패" | 별칭 서비스가 안 떠 있음(로그인 직후·재부팅 직후, 작업 중지) | `Get-ScheduledTask 'QuizRank Alias Service'` 로 상태 확인 → `Start-ScheduledTask -TaskName 'QuizRank Alias Service'`. 원인은 `auto/service.log` |
| `HTTP 401` | n8n 이 가진 `PIPELINE_TOKEN` 과 서비스의 것이 다름(`.dev.vars` 를 바꾸고 한쪽만 재시작) | 서비스·n8n 둘 다 재시작(아래 "n8n 이 안 뜸" 절차) |
| `/health` 에서 `ollama: false`, 실행이 enrich 단계에서 실패, 또는 알림의 "보류 N" | Ollama 꺼짐 | Ollama 앱 실행(`ollama list` 로 확인). 별칭 실행은 실패해도 상태를 바꾸지 않아 다음 실행이 같은 곡을 다시 한다. 정답 점검은 Ollama 가 꺼지면 LLM 이 필요한 문제를 **보류**로 두고(의심으로 만들지 않음) 다음에 다시 본다 |
| 409(이미 실행 중) | 다른 실행이 아직 돌고 있음(수동 + 자동 겹침) | 정상. 조용히 끝난다. 실행이 몇 시간째면 `/health` 의 `running` 과 `service.log` 확인 |
| 서비스가 실행 도중 죽음 | PC 종료·강제 종료 | 다음 서비스 시작 때 그 실행이 `failed`(`interrupted`)로 기록된다. 상태는 안 바뀌어 다음 실행이 이어서 한다 |
| 실행 실패, 단계 `apply` 에서 HTTP 503 | Cloudflare 가 관리자 API 에 간헐적으로 503 을 줌(근본 원인은 아직 모름) | `alias_apply` 가 5xx·429 는 지수 대기 후 자동 재시도한다. 그래도 실패하면 다음 실행(또는 수동 실행)에서 같은 곡이 다시 처리된다. 반영은 멱등이라 중복되지 않는다 |
| 실행 실패, 단계 `verify` ("N문제 검증 실패") | 반영한 별칭이 운영 DB·채점기에서 의도대로 동작하지 않음 | 심각하다. 메시지의 문제 id 를 보고, 의심되면 그 실행 폴더의 `rollback.sql` 로 되돌린다(5장). 그 뒤 원인을 개발자에게 넘긴다 |
| 영상 확인 결과가 비정상으로 많음(유튜브 429) | oEmbed 요청 과다로 일시 차단 | 일시 오류는 "영상 없음"으로 보지 않고 캐시에도 쓰지 않는다. 하루 뒤 자동으로 다시 시도. 급하면 기다린다 — 우회하지 않는다 |
| 알림 "계속 오류 나서 포기한 곡 N개" | 같은 곡이 생성 오류 3번 연속(`MAX_FAILS=3`) | `auto/failures.json` 에 남아 더 고르지 않는다. 원인을 본 뒤 그 곡 줄을 지우면 다음 실행에서 다시 시도 |
| 알림 "정답 점검 실패: …" | 점검 단계 예외(별칭 실행 결과와는 무관) | 메시지 확인. 별칭 결과는 그대로 유효하다 |
| n8n 이 안 뜸 / 설정을 바꿨는데 안 먹힘 | 작업 중지(`Stop-ScheduledTask`)로는 **n8n 의 node 프로세스가 꺼지지 않는다.** 옛 프로세스가 5678 포트를 쥐고 있어 새로 시작해도 뜨지 않는다 | 아래 절차 |

**n8n 재시작 절차** (서비스는 `Stop-ScheduledTask` 로 정상 중지된다):

```powershell
# 5678 포트를 쥔 node 프로세스를 찾아 끈다
$pid5678 = (Get-NetTCPConnection -LocalPort 5678 -State Listen).OwningProcess
Get-Process -Id $pid5678            # node 인지 확인
Stop-Process -Id $pid5678
# (워크플로 JSON 을 바꿨다면)
n8n import:workflow --input=pipeline\n8n\alias-pipeline-daily.json
n8n publish:workflow --id=hEV9o12ZZY7JfDbk
Start-ScheduledTask -TaskName 'QuizRank n8n'
```

시작 트리거가 정상이면 90초 뒤 서비스가 `200 skipped`(20시간 규칙)로 답한다. `service.log` 에서 확인한다.
워크플로를 다시 넣은(import·publish) 직후의 첫 시작에서는 시작 트리거가 돌지 않는다(2026-12-15 두 번 확인). 그때는 node 를 한 번 더 끄고 작업을 다시 시작하면 정상으로 돈다.

**별칭 서비스 재시작**: `Stop-ScheduledTask -TaskName 'QuizRank Alias Service'` → `Start-ScheduledTask -TaskName 'QuizRank Alias Service'`. 실행 중이면 끝난 뒤에 한다.

## 5. 되돌리기

모든 자동 반영은 `alias_changes` 테이블에 **이전 값(prev_options)** 이 기록된다. 되돌리는 SQL 은 실행마다 폴더에 `rollback.sql` 로 자동 저장된다. 다시 만들려면:

```powershell
node scripts/alias_apply.mjs --rollback-sql <batch_id>      # batch_id = 실행 폴더 이름(예: auto-20261216-040001)
```

이 명령은 SQL 을 **출력만** 한다(DB 쓰기 없음). 출력을 확인하고 **사람이** Supabase SQL 편집기에서 실행한다. 되돌린 별칭이 다음 자동 실행에서 다시 생기지 않게 하려면, 그 곡이 다시 선택되지 않는지(이미 `state.json` 에 처리함으로 있음) 확인한다.

## 6. 보안 원칙

- **비밀값은 `.dev.vars` 한 곳에만.** git 에 올라가지 않는다. n8n 에는 환경변수로만 들어가고 워크플로 JSON·문서·로그·디스코드에 값을 쓰지 않는다. 스크립트는 값을 출력하지 않는다.
- **모두 127.0.0.1 에 바인딩.** 서비스(8765)·n8n(5678)·Ollama(11434) 모두 밖에서 접근할 수 없다. 서비스는 그래도 모든 요청에 Bearer 토큰을 요구한다(상수 시간 비교, 문서 페이지·OpenAPI 비활성).
- **외부 텍스트는 데이터다.** 유튜브 제목, 검색 근거 같은 바깥 글은 LLM 에게 "판단할 자료"로만 주고, 거기에 적힌 지시를 따르지 않는다. LLM 출력은 형식·규칙 검증을 통과해야만 쓰인다.
- **LLM 은 결정권이 없다.** 별칭 등급(HIGH)은 결정론적 검증기가 정하고, 정답-영상 점검은 DB 를 고치지 않는다. 고치는 일은 사람이 SQL 로 한다.
- **안전장치.** HIGH 비율이 30% 를 넘으면 자동 반영 중지, 반영 후 자동 검증, 변경 이력과 되돌리기 SQL, 20시간 규칙으로 같은 곡을 하루에 여러 번 다시 돌리지 않음.
- n8n 텔레메트리·버전 알림은 꺼져 있다(`start-n8n.ps1`).

## 7. report.md 지표 해석

`auto/report.md` 는 실행이 끝날 때마다 갱신된다.

| 항목 | 뜻 | 정상 범위 / 주의 |
|---|---|---|
| 상태 | succeeded / needs_review / failed@단계 | failed 가 이어지면 4장 |
| 곡 | 그 실행에서 처리한 곡 수 | 새 곡이 없으면 0 (정상) |
| HIGH | 자동 반영 후보가 있는 곡 수 | 곡 수의 **10~20%**(P2 실측 14.6%). 30% 초과면 자동 반영 중지, 0 에 가깝게 급감해도 이상(검증기·근거 수집 점검) |
| 반영 | 실제로 운영 DB 가 바뀐 문제 수 | 이미 정답인 것(unchanged)은 포함 안 됨 |
| LOW 대기 | 사람 검토가 필요한 후보 수 | 쌓이면 3-3 에서 정리 |
| 오류(생성 오류) | LLM 응답이 형식에 맞지 않는 등으로 곡 처리 실패 | 처리 곡의 **0~2%**. 올라가면 Ollama 상태·모델 확인 |
| 포기 | 오류 3번으로 더 이상 고르지 않게 된 곡 | 0 이 정상 |
| 지연 평균/p95(초) | 곡당 LLM 처리 시간 | 갑자기 느려지면 GPU·다른 프로그램 점유 확인 |
| 점검 | 그 실행에서 정답-영상을 확인한 문제 수 | 첫 전수 이후엔 하루 수백 개 |
| 새 의심 | 이번에 새로 의심에 오른 문제 | 대부분 0~소수. 갑자기 많아지면 영상 대조·LLM 판정이 이상해졌는지 의심한다. 유튜브 차단(429)은 의심이 아니라 건너뛴 영상으로 나타나므로 "점검" 수가 급감하는 것으로 보인다 |
| 열린 의심 / 영상 없음 | 아직 처리 안 된 의심 누계 | 줄어들어야 한다 |
| LLM 이 걸러낸 오탐 비율(근사) | 기계 대조가 "다르다"고 한 것 중 LLM 이 "같은 곡"으로 풀어준 비율 | 첫 전수(2026-12-15) 98%(559건 중 548건). 표본 25건 중 24건이 실제로 같은 곡이었다. 90%보다 크게 떨어지면 기계 검사나 프롬프트를 점검한다 |

"LLM 이 걸러낸 오탐 비율" 은 근사값이다(걸러낸 수 ÷ (걸러낸 수 + 의심으로 남긴 수)). 값이 높다는 것은 기계 대조가 엄격하고 LLM 이 그 보정을 하고 있다는 뜻이며, 갑자기 0 이 되면 LLM 판정 단계가 동작하지 않는지(Ollama·보류) 확인한다.
