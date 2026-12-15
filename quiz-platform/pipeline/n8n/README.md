# n8n 자동 실행 (P3)

매일 04:00, 그리고 n8n 이 시작될 때(PC 로그인) 로컬 서비스(127.0.0.1:8765)에 별칭 자동 실행을 요청하고 결과를 디스코드로 알린다.
설계: `docs/superpowers/specs/2026-12-15-alias-pipeline-p3-automation-design.md`

## 구성
- `alias-pipeline-daily.json` — 워크플로(비밀값 없음). 토큰·웹후크는 실행 시 `$env.PIPELINE_TOKEN`, `$env.DISCORD_WEBHOOK_URL` 로 읽는다.
- `start-n8n.ps1` — `.dev.vars` 에서 두 값을 환경변수로 넘기고 n8n 을 127.0.0.1:5678 에서만 띄운다(텔레메트리 끔).
- 서비스: `pipeline\.venv\Scripts\python.exe -m alias_pipeline.service` (127.0.0.1:8765, Bearer 토큰). 창 없이 띄우려면 `pythonw.exe` — 로그는 `docs/private/alias-runs/auto/service.log`.

## .dev.vars 에 필요한 값
- `PIPELINE_TOKEN` — 서비스 토큰(16자 이상, 무작위).
- `DISCORD_WEBHOOK_URL` — 디스코드 채널 설정 → 연동 → 웹후크 → URL 복사.

## 처음 설치
```powershell
npm i -g n8n
n8n import:workflow --input=pipeline\n8n\alias-pipeline-daily.json
n8n publish:workflow --id=hEV9o12ZZY7JfDbk
powershell -ExecutionPolicy Bypass -File pipeline\n8n\start-n8n.ps1
```
http://127.0.0.1:5678 에서 소유자 계정을 만든다(AI 도우미 "Connect a model" 은 필요 없음).

## 로그인 시 자동 시작 (작업 스케줄러)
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

## 운영
- 수동 실행: n8n 워크플로 화면에서 "수동 실행(5곡, 강제)" → Execute workflow (20시간 규칙 무시, 5곡).
- 20시간 규칙: 최근 20시간 안에 끝난(succeeded/needs_review) 실행이 있으면 시작 시 실행은 건너뛴다(알림 없음).
- 이미 실행 중(409)이면 조용히 끝낸다: 그 실행을 시작한 쪽이 결과를 알린다.
- 계속 오류 나는 곡: 생성 오류가 3번 난 곡은 `auto/failures.json` 에 남고 더 이상 고르지 않는다. 그 곡 줄을 지우면 다음 실행에서 다시 시도한다.
- 실행 기록: `docs/private/alias-runs/auto/runs.jsonl`, 처리한 곡: `auto/state.json`, 실행별 폴더: `auto-YYYYMMDD-HHMMSS/`.
- 되돌리기: 실행 폴더의 `rollback.sql` 을 Supabase SQL 편집기에서 실행.
- LOW 검토: 실행 폴더의 `review.md` 를 보고 `approve.template.json` 에서 승인 → `node scripts/alias_apply.mjs <폴더> --approve <폴더>\approve.template.json --live --apply`.
- 검토 필요(needs_review): HIGH 곡이 처리 곡의 30% 초과(10곡 이상일 때)면 HIGH 를 자동 반영하지 않는다(LOW 검토 목록은 만들고, 곡은 처리함으로 기록). 폴더의 results.jsonl 을 보고 괜찮으면 `node scripts/alias_apply.mjs <폴더> --live --apply` 로 반영.
