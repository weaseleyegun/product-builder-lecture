# YouTube API 업로드 메모

**결론 (2026-12-17 확인): 심사(감사) 없이도 API 로 공개 업로드가 된다.** 업로드 프로그램은 기본으로 바로 공개(`public`)로 올린다.

## 확인한 사실

- 미검증 프로젝트도 `privacyStatus` 를 `public` 으로 보내면 공개로 올라간다. 처음에 비공개로 올라간 것은 프로그램이 `private` 을 보냈기 때문이다. API 로 올린 영상을 스튜디오에서 "일부 공개" 로 바꿔 잠금이 없음을 확인했다.
- 업로드(`videos.insert`)는 1회 1포인트이고 하루 100회 별도 한도가 있다(예전 1,600포인트 기준이 아니다). 기본 할당량 10,000 은 건드리지 않는다.
- 스튜디오에 "비공개로 잠김" 이 뜨면 API 문제가 아니라 채널·콘텐츠 제한일 수 있다. 스튜디오에서 이의 신청을 한다.
- 2026-12-17 에 감사·할당량 신청서를 냈다가 Withdraw 로 답장해 철회했다(필요 없음).

## 설정 (이미 끝남)

| 항목 | 값 |
|---|---|
| Google Cloud 프로젝트 | `quiz-rank-promo`, YouTube Data API v3 사용 |
| OAuth 앱 이름 | `Quiz-Rank Promo Uploader` (2026-12-17 프로덕션으로 게시, 검증은 받지 않음 — 사용자는 운영자 1명이라 "확인되지 않은 앱" 경고만 뜬다) |
| 범위(scope) | `https://www.googleapis.com/auth/youtube.upload` **만** |
| OAuth 클라이언트 | 데스크톱 앱. `docs/private/youtube/client_secret.json` (git 제외) |
| 토큰 | `docs/private/youtube/token.json` (git 제외). 프로덕션 게시 뒤에는 만료되지 않는다(테스트 모드 때는 7일). 철회하거나 6개월 넘게 안 쓰면 다시 로그인 |

## 매일 자동 업로드

`.dev.vars` 에 `PROMO_AUTO_UPLOAD=1` 이 있으면 04:00 홍보 묶음을 만든 직후 A1·A2 를 퀴즈랭크 Quiz-Rank 에 올린다.

- **예약 공개**: A1 은 그날 12:00, A2 는 19:00 에 공개된다(그 전까지 비공개). 그 시각이 10분 안이거나 지났으면 바로 공개. 마음에 안 들면 공개 전에 스튜디오에서 지우거나 비공개로 바꾼다.
- 디스코드 알림에 영상 주소, 공개 시각, 고정 댓글 문구가 온다. **고정 댓글은 직접 단다**(댓글 권한까지 받지 않으려고).
- 올린 영상은 그날 폴더 `uploads.json` 에 적는다. `--force` 로 묶음을 다시 만들어도 같은 날 같은 영상(A1/A2)은 다시 올리지 않는다. 다시 올리려면 그 파일에서 해당 줄을 지운다.
- 서비스 안에서는 로그인 창을 띄우지 않는다. 로그인이 없거나 끊겼으면 알림에 `유튜브 로그인 필요` 가 오고, 영상 파일은 그대로 있다.

로그인만 다시 하기:

```
cd quiz-platform\pipeline
.\.venv\Scripts\python.exe -m alias_pipeline.promo.upload --login
```

## 직접 올리는 방법 (퀴즈랭크 Quiz-Rank 채널만)

```
cd quiz-platform\pipeline
.\.venv\Scripts\python.exe -m alias_pipeline.promo.upload --day 20261217 --item A1
```

- 제목·설명·해시태그는 그날 `pack.md` 에서 가져온다. 끝나면 영상 주소와 고정 댓글로 달 내용을 보여 준다(고정 댓글은 직접 단다).
- 먼저 확인만 하려면 `--privacy unlisted`(일부 공개) 또는 `--privacy private` 을 붙인다.
- 로그인 창의 계정 선택에서 **퀴즈랭크 Quiz-Rank 채널을 가진 계정**을 고른다. "퀴즈랭크 노래맞히기" 를 고르면 그 채널로 올라간다. 잘못 골랐으면 `docs/private/youtube/token.json` 을 지우고 다시 실행한다.
- **퀴즈랭크 노래맞히기** 채널 영상(B1)은 앱에서 사운드를 붙여야 하므로 계속 직접 올린다.

## 주의

- 범위는 `youtube.upload` 외에 넣지 않는다.
- 비밀값(클라이언트 비밀·토큰)은 캡처·채팅·커밋에 노출하지 않는다.
- 권한을 끊으려면 https://myaccount.google.com/permissions 에서 `Quiz-Rank Promo Uploader` 의 액세스 권한을 삭제하고 `token.json` 을 지운다.
- 개인정보처리방침에 YouTube 서비스 약관 링크, 토큰 보관·삭제, 권한 철회 방법을 넣었다(2026-12-17 배포).
- 심사용으로 만든 자료(다이어그램, 스크립트 PDF, OAuth 화면)는 `docs/private/youtube/audit/` 에 있다.
