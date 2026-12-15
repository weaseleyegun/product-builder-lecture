# QuizRank 별칭 파이프라인 (pipeline/)

영상 문제 정답의 한국 통용명 별칭을 **근거 수집 → 로컬 LLM → 결정론적 검증**으로 만든다.
Python은 DB를 건드리지 않는다(대상 곡은 `node scripts/alias_targets.mjs`가 내보내고, 반영은 Worker 엔드포인트 `POST /api/admin/aliases/apply`가 한다).

- 설계: `docs/superpowers/specs/2026-11-25-quizrank-local-llm-alias-pipeline-design.md`
- 계획: `docs/superpowers/plans/2026-11-25-quizrank-alias-pipeline-p0-p2.md`

## 설치 (Windows PowerShell)

```powershell
cd pipeline
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:PYTHONUTF8 = "1"        # 콘솔에서 한글이 깨지지 않게
```

Ollama(로컬 LLM): `winget install Ollama.Ollama` 후 모델을 받는다. 기본 후보는 `qwen3:8b`, `exaone3.5:7.8b`, `gemma3:4b`(RTX 3070 Ti 8GB 기준 7~9B급 4bit) —
`https://ollama.com/library` 에서 더 새로운 ≤9B 한국어 가능 모델이 있으면 바꾸고 이유를 여기에 적는다. Ollama 는 `127.0.0.1:11434` 에만 열려 있어야 한다(`netstat -ano | findstr 11434`).

```powershell
ollama pull qwen3:8b
.\.venv\Scripts\python -m alias_pipeline.cli ping --model qwen3:8b     # 응답·속도 확인
```

## 실행 순서

```powershell
# 0) (저장소 루트에서) 대상 곡 내보내기 — 공개 읽기만 쓴다, 관리자 비밀번호 사용 안 함
node scripts/alias_targets.mjs                                          # → docs/private/alias_targets.json

# 1) 골든셋: 초안을 뽑아 사람이 accept/reject 를 채워 golden/golden_set.json 으로 옮긴다
.\.venv\Scripts\python -m alias_pipeline.cli golden-draft --n 50 --seed 7

# 2) 모델 비교 (같은 근거로 모델마다 채점 → docs/alias-pipeline/model-comparison.md)
.\.venv\Scripts\python -m alias_pipeline.eval.run_eval --models qwen3:8b,gemma3:4b

# 3) 별칭 만들기 (DB 변경 없음) → docs/private/alias-runs/<시각>-<모델>/ 에 results.jsonl · summary.json · review.md · approve.template.json
.\.venv\Scripts\python -m alias_pipeline.cli enrich --model qwen3:8b --limit 100 --priority-max 1
#    중단됐을 때 이어서 하려면 **같은 폴더를 --out 으로 지정**해 다시 실행한다(폴더를 지정하지 않으면 매번 새 폴더에서 처음부터 시작한다).
#    오류(Ollama 응답 없음·JSON 오류)가 연속 3곡이면 자동 중단하고 --out 명령을 알려 준다. 오류로 기록된 곡·근거 소스를 못 쓴 곡까지 다시 하려면 --retry-errors.
#    results.jsonl 마지막 줄이 쓰다 만 상태(PC 꺼짐)여도 이어하기가 그 줄만 버리고 계속한다.

# 4) 반영 — 기본은 DRY-RUN(서버가 검증만). --apply 가 있어야 실제 반영, --live 는 운영 Worker
node scripts/alias_apply.mjs docs/private/alias-runs/<폴더>                 # dry-run
node scripts/alias_apply.mjs docs/private/alias-runs/<폴더> --apply --live  # HIGH 별칭만 실제 반영
#    운영 Worker 가 가끔 Cloudflare 503 을 돌려주므로 5xx·429·연결 오류는 2·4·8·16초 기다렸다가 다시 보낸다(반영이 멱등이라 안전).
#    그래도 멈추면 같은 명령을 다시 실행하면 된다 — 이미 들어간 별칭은 unchanged 로 건너뛴다.
#    HIGH 를 사람이 빼야 하면 run 폴더를 복사해 그 곡의 grade 를 LOW 로 바꾼 뒤 그 폴더로 반영한다(폴더 이름이 batch_id).

# 5) 되돌리기 — alias_changes 에서 되돌리는 SQL 을 출력만 한다(실행은 사람이 Supabase SQL 편집기에서)
node scripts/alias_apply.mjs --rollback-sql <batch_id>
```

LOW 별칭·표시 이름은 `review.md` 로 눈으로 확인한 뒤 `approve.template.json` 의 `"approve": true` 로 바꾸고 `--approve <파일>` 로 넘긴다.

## 테스트

```powershell
.\.venv\Scripts\python -m pytest                    # 이 폴더에서
node --test "test/*.test.js"                         # 저장소 루트에서(Worker·CLI·마이그레이션 정책)
```

`tests/norm_vectors.json` 은 JS(`test/alias_norm_vectors.test.js`)와 공유하는 정규화 벡터다 — 두 언어의 `norm`이 같아야 한다.

## 보안·예절·알려진 한계

- 공식 유튜브 근거: 공식 아티스트 배지, 또는 인증 배지 + `config.py` 의 `OFFICIAL_YT_CHANNELS`(소속사·유통사)에 있는 채널이 제목에 "원제 (별칭)"·"별칭 (원제)" 로 적은 것만 인정한다. 채널 이름만 보거나 인증 배지만 보지 않는다(사칭·개인 채널).
- Ollama·로컬 서비스는 `127.0.0.1`에만 바인딩한다. 관리자 비밀번호·토큰은 Python 코드에서 쓰지 않는다(Node CLI 가 `.dev.vars` 에서 읽고 출력하지 않는다).
- 외부 API는 캐시(`docs/private/alias-cache/`)와 속도 제한을 쓴다. User-Agent 는 일반 클라이언트 이름만(개인정보 금지).
- **Wikimedia(한국어 위키백과)는 연락처 없는 일반 User-Agent 를 로봇 정책으로 403 차단할 수 있다.** 그 경우 위키 근거 없이 계속한다(차단 우회 금지). 연락처를 넣을지는 사용자가 정한다.
- MusicBrainz 는 503 으로 거절할 수 있다. iTunes 는 `country=kr`(소문자)·`media=music` 이어야 한국 스토어 결과가 나온다.
- 유튜브 검색은 비공식 HTML 스크레이핑(약관상 회색지대)이다. 소량·저속·캐시로만 쓰고, 막히면 공식 근거만으로 LOW 까지만 나온다.
- Worker 엔드포인트의 DB 호출 수 = 1 + (같은 퀴즈 문제 페이지 수, 최대 10) + 1 + 바뀐 문제 수다. Cloudflare 무료 플랜(요청당 서브요청 50회)에서는 `--chunk 30`(기본) 이하로 보낸다.
- 자동 적용(HIGH)은 `review.md` 아래쪽 "자동 적용 예정(HIGH)" 목록을 눈으로 훑어본 뒤 `--apply` 한다(가수·채널·앨범 이름이 섞였는지). 검증기는 근거로 트랙명·문서 제목·영상 제목만 세고 서로 다른 유튜브 채널 2곳 이상을 요구하지만, 마지막 확인은 사람이다.
- 표시 이름(정답에 "(한국 이름)" 병기)은 객관식에서 정답 보기만 길어져 단서가 될 수 있다. 사람이 승인한 것만 적용하고, 파일럿에서는 쓰지 않는 것을 권한다.
