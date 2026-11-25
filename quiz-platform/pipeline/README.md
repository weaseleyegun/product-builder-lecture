# QuizRank 별칭 파이프라인 (pipeline/)

영상 문제 정답의 한국 통용명 별칭을 **근거 수집 → 로컬 LLM → 결정론적 검증**으로 만든다.
Python은 DB를 건드리지 않는다(대상 곡은 `node scripts/alias_targets.mjs`가 내보내고, 반영은 Worker 엔드포인트가 한다).

설계: `docs/superpowers/specs/2026-11-25-quizrank-local-llm-alias-pipeline-design.md`
계획: `docs/superpowers/plans/2026-11-25-quizrank-alias-pipeline-p0-p2.md`

## 설치 (이 폴더에서, Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## 테스트

```powershell
.\.venv\Scripts\python -m pytest
```

`tests/norm_vectors.json` 은 JS(`test/alias_norm_vectors.test.js`)와 공유하는 정규화 벡터다 — 두 언어의 `norm`이 같아야 한다.

## 보안·예절

- Ollama·Python 서비스는 `127.0.0.1`에만 바인딩한다. 관리자 비밀번호·토큰은 이 폴더 코드에서 쓰지 않는다.
- 외부 API는 캐시(`docs/private/alias-cache/`)와 속도 제한을 쓴다. User-Agent 는 일반 클라이언트 이름만(개인정보 금지).
- 유튜브 검색은 비공식 HTML 스크레이핑(약관상 회색지대)이므로 소량·저속·캐시로만 쓴다.
