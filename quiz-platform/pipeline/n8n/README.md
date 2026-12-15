# n8n 자동 실행

매일 04:00, 그리고 n8n 이 시작될 때(PC 로그인) 로컬 서비스(127.0.0.1:8765)에 별칭 자동 실행을 요청하고 결과를 디스코드로 알린다.

**설치·매일 운영·장애 대응·되돌리기는 `docs/alias-pipeline-ops-guide.md` 를 본다.**

## 이 폴더
- `alias-pipeline-daily.json` — 워크플로(id `hEV9o12ZZY7JfDbk`, 비밀값 없음). 토큰·웹후크는 실행 시 `$env.PIPELINE_TOKEN`, `$env.DISCORD_WEBHOOK_URL` 로 읽는다.
- `start-n8n.ps1` — `.dev.vars` 에서 두 값을 환경변수로 넘기고 n8n 을 127.0.0.1:5678 에서만 띄운다(텔레메트리 끔).

## 자주 쓰는 명령
```powershell
n8n import:workflow --input=pipeline\n8n\alias-pipeline-daily.json
n8n publish:workflow --id=hEV9o12ZZY7JfDbk
```
작업 스케줄러 작업: `QuizRank Alias Service`, `QuizRank n8n`(로그인 시). `Stop-ScheduledTask 'QuizRank n8n'` 은 node 프로세스를 끄지 못한다 — 가이드 4장 참고.
