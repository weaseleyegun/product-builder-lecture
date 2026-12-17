# P6 쇼츠 영상미 개편 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 매일 자동 생성되는 홍보 쇼츠(A·B 영상)를 30fps 애니메이션 + 새 테마 틀 + 첫 화면 자극 제목으로 바꾸고, 사진 형식 `silhouette`·`neon`을 추가한다.

**Architecture:** 기존 Pillow 렌더러(`pipeline/alias_pipeline/promo/render.py`)를 장면 함수가 시각 `t`를 받아 프레임을 그리는 구조로 바꾸고, 인코더는 프레임을 스트리밍으로 받는다(메모리에 다 올리지 않음). 테마 그리기(`theme.py`), 사진 효과(`effects.py`), 자극 문구(`hooks.py`)를 새 파일로 나눈다. 실루엣 오려 내기는 선택 의존성 rembg를 `deps.cutter()`로 주입하고, 실패하면 `run.py`가 같은 3문제를 mosaic로 바꿔 만든다.

**Tech Stack:** Python 3 (venv `pipeline/.venv`), Pillow, numpy, imageio-ffmpeg(libx264), pydantic, pytest; Node(`scripts/lib/promo_pool.mjs`, `node --test`); 선택: rembg.

**Spec:** `docs/superpowers/specs/2026-12-17-p6-shorts-visual-redesign-design.md`

## Global Constraints

- 1080×1920, 30fps. 영상 길이 불변: A = 3문제 × 6초(문제 4초 + 정답 2초) + 끝 질문 2초 + 아웃트로 2초 = **22초(660프레임)**, B = 카운트다운 10초 + 정답 3초 + 아웃트로 2초 = **15초(450프레임)**.
- 생성 시간: A 1편 **3분 이내**, B 1편 **2분 이내**(CPU, 캐시 없는 첫 실행 기준).
- 사진은 사이트 퀴즈 사진(`video_id` 이미지 주소)만. 외부 영상·앨범 표지·새 이미지 내려받기 금지. 외부 영상에 Content ID 회피 효과 금지.
- **지어낸 숫자 금지.** "정답률 N%"는 첫 문제의 퀴즈 `correct_rate`(0~100)가 있고 `play_count ≥ 30`일 때만.
- 글꼴: 제목은 Pretendard Black(`C:/Users/main/AppData/Local/Microsoft/Windows/Fonts/Pretendard-Black.otf`, 환경값 `PROMO_DISPLAY_FONT`로 덮어씀), 없으면 `fonts.text`(맑은 고딕 굵게)로 대신. 이모지는 `seguiemj.ttf` 그대로.
- 테마 3개 `blue`, `purple`, `pink`(시안 색값: blue `(24,64,255)→(12,20,120)`, 빛 `(90,160,255)`; purple `(168,85,247)→(88,28,135)`, 빛 `(236,170,255)`; pink `(255,64,160)→(120,16,90)`, 빛 `(255,170,220)`). 같은 날 A1·A2·B는 서로 다른 테마.
- rembg는 **선택 의존성**: 기본 `requirements`에 넣지 않는다. 없으면 silhouette → mosaic 대체, 실행은 실패하지 않는다. **rembg 설치와 모델 첫 내려받기는 운영자 승인 후**.
- 업로드·예약 공개·고정 댓글·배경음악·커뮤니티 카드 디자인은 바꾸지 않는다.
- 비밀값을 로그·커밋에 남기지 않는다. 음악 파일 커밋 금지. master 병합·푸시·서비스 재시작은 운영자 승인 후.
- 작업은 워크트리 브랜치 `feature/shorts-redesign`에서. 전체 테스트(`pipeline` pytest 468개 + Node `npm test`)는 계속 통과(기존 테스트 수정은 허용).
- 커밋 메시지 끝: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. 세로로 긴 사진/아주 작은 사진(예: 225×350 애니 캐릭터) — 틀(860×860)을 꽉 채워 가운데 잘라도 흐려지거나 깨지지 않고, 실루엣 품질 검사는 자르기 전 원본 기준이어야 한다. → Task 2 테스트 `test_cover_fills_box_from_tall_small_image`.
2. rembg가 설치돼 있지만 모델 파일 내려받기가 실패/오프라인 — 예외가 실행 밖으로 새지 않고 mosaic 대체 + notes 한 줄. → Task 6 테스트 `test_cutter_exception_falls_back_to_mosaic`.
3. 아주 긴 정답·문제 문구(예: 60자 곡명)가 새 틀에서도 화면 밖으로 넘치지 않음. → Task 4 기존 `test_very_long_answer_stays_inside_frame` 유지·갱신.
4. 상태 파일의 기존 `next_a` 값(4형식 시절 0~3)이 6형식에서도 그대로 유효. → Task 5 테스트 `test_old_next_a_values_still_work`.
5. `correct_rate`가 문자열(`"0.00"`)이나 `None`으로 와도 숫자 판정이 깨지지 않음. → Task 3 테스트 `test_rate_accepts_string_and_none`.

---

### Task 1: 테마 키트와 제목 글꼴

**Files:**
- Create: `pipeline/alias_pipeline/promo/theme.py`
- Modify: `pipeline/alias_pipeline/promo/render.py` (`Fonts`, `load_fonts`)
- Test: `pipeline/tests/test_promo_theme.py`

**Interfaces:**
- Produces:
  - `Fonts(text: Path, emoji: Path, display: Path)` — `display`는 제목용.
  - `load_fonts(env) -> Fonts` — `display` = `env["PROMO_DISPLAY_FONT"]` 또는 기본 Pretendard-Black 경로; 파일이 없으면 `text`와 같은 경로.
  - `THEMES: dict[str, Theme]`, `Theme(top: tuple, bottom: tuple, glow: tuple)`.
  - `theme_for(today: date, slot: int) -> str` — slot 0=A1, 1=A2, 2=B. `("blue","purple","pink")[(today.toordinal() + slot) % 3]`.
  - `background(theme: str) -> Image.Image` (1080×1920, 그라데이션+빛+사선 줄무늬+양옆 세로 `QUIZ-RANK.COM`, 테마별 캐시).
  - 그리기 함수(모두 `img`를 제자리 수정): `stroked_text(img, xy, text, font, fill, stroke=12, shadow=True)`, `hook_title(img, fonts, line1, line2, pill, pill_color)`, `number_badge(img, fonts, n: int)`, `photo_frame(img, pic: Image.Image, offset_x: int = 0)`(틀 `(110,590)-(970,1450)`, 흰 테두리 22px, 둥근 모서리), `progress_bar(img, fonts, frac: float, seconds_left: int, color, pop: float = 0.0)`(y≈1580), `bottom_line(img, fonts, text)`(y≈1760).

- [ ] **Step 1: Write the failing tests** — `test_theme_rotates_by_day`(연속 3일 slot 0이 3테마를 한 번씩), `test_same_day_slots_differ`(slot 0·1·2 테마가 모두 다름), `test_display_font_falls_back_when_missing`(`load_fonts({"PROMO_DISPLAY_FONT": "nope.otf"}).display == load_fonts({}).text`), `test_background_is_full_size_and_cached`(크기 `(1080,1920)`, 두 번 호출 시 같은 픽셀), `test_progress_bar_fill_shrinks`(frac 0.9와 0.2로 그린 그림에서 막대 색 픽셀 수가 줄어듦).
- [ ] **Step 2: Run** `cd pipeline && .venv/Scripts/python -m pytest tests/test_promo_theme.py -q` — Expected: FAIL (모듈 없음).
- [ ] **Step 3: Implement** `theme.py`와 `Fonts.display`/`load_fonts`. 그리기 수치는 시안(`spike/mock.py`의 레이아웃)과 위 좌표를 따른다. `Fonts`를 만드는 기존 테스트 픽스처가 깨지면 `display`를 넘기도록 고친다.
- [ ] **Step 4: Run** `pytest tests/test_promo_theme.py tests/test_promo_render.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(promo): theme kit and display font for shorts redesign`

### Task 2: 사진 효과

**Files:**
- Create: `pipeline/alias_pipeline/promo/effects.py`
- Modify: `pipeline/alias_pipeline/promo/render.py` (`pixelate` 를 effects로 옮기고 render 에서 import)
- Create: `pipeline/requirements-promo-extra.txt` (내용: `rembg`)
- Test: `pipeline/tests/test_promo_effects.py`

**Interfaces:**
- Produces:
  - `cover(pic: Image.Image, w: int, h: int) -> Image.Image` — 비율 유지 확대 후 가운데 잘라 정확히 w×h.
  - `pixelate(im, block: int) -> Image.Image`(기존과 동일 동작).
  - `mosaic_block(t: float, dur: float) -> int` — t=0에서 64, t=dur에서 6, 그 사이 단조 감소(이징은 자유).
  - `neon(pic: Image.Image, color: tuple, phase: float = 0.0) -> Image.Image` — 어두운 바탕 + 윤곽선 네온(phase로 밝기 약하게 깜빡임).
  - `Cutter = Callable[[Image.Image], Image.Image]` — RGB 사진 → 같은 크기 `L` 마스크(255=주인공).
  - `load_cutter() -> Cutter | None` — rembg import 실패 시 None. 성공 시 `rembg.remove(..., only_mask=True)` 래퍼(세션 재사용).
  - `cutout_ok(mask: Image.Image) -> bool` — 마스크 흰 픽셀 비율이 **0.05 이상 0.85 이하**.
  - `silhouette(pic: Image.Image, mask: Image.Image) -> Image.Image` — 주인공은 `(12,10,20)`, 바탕은 밝은 노랑→주황 그라데이션, 위쪽에 큰 `?`.

- [ ] **Step 1: Write the failing tests** — `test_cover_fills_box_from_tall_small_image`(225×350 → `cover(...,860,860).size == (860,860)`), `test_mosaic_block_shrinks_smoothly`(`mosaic_block(0,4)==64`, `mosaic_block(4,4)==6`, 0~4초 120개 표본이 단조 비증가이고 서로 다른 값이 10개 이상), `test_cutout_ok_bounds`(비율 0.04→False, 0.05→True, 0.85→True, 0.9→False), `test_silhouette_paints_mask_dark`(마스크 안 픽셀이 `(12,10,20)`), `test_neon_is_mostly_dark_with_bright_edges`(체크무늬 그림 → 어두운 픽셀 비율 > 0.5, 밝은 픽셀 존재), `test_load_cutter_none_without_rembg`(`monkeypatch.setitem(sys.modules, "rembg", None)` → `load_cutter() is None`).
- [ ] **Step 2: Run** `pytest tests/test_promo_effects.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement** `effects.py`. neon 순서: 흑백 → GaussianBlur(≈1.2) → FIND_EDGES → 임계값 → MaxFilter(3) → 빛 번짐(GaussianBlur ≈6) 합성.
- [ ] **Step 4: Run** `pytest tests/test_promo_effects.py tests/test_promo_render.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(promo): photo effects (cover, smooth mosaic, neon, silhouette)`

### Task 3: 자극 문구와 실제 정답률

**Files:**
- Create: `pipeline/alias_pipeline/promo/hooks.py`
- Modify: `scripts/lib/promo_pool.mjs` (`quizzes` select에 `correct_rate` 추가, `toPoolQ`에 `correct_rate: quiz.correct_rate ?? null`)
- Test: `pipeline/tests/test_promo_hooks.py`, `test/promo_pool.test.js`

**Interfaces:**
- Produces:
  - `Hook(line1: str, line2: str, pill: str, pill_color: tuple, bottom: str)` (pydantic).
  - `HOOKS: dict[str, list[tuple[str, str]]]` — 6형식 모두 2~3개. 확정 문구: silhouette `("실루엣만 보고","맞히면 천재")`, `("그림자만 보고","3초 컷?")`; neon `("선만 보고","이 캐릭터는?")`, `("윤곽선만 남았다","누구게?")`; mosaic `("모자이크 속","누구게?")`, `("점점 선명해진다","언제 알았어?")`. 나머지 형식은 구현자가 같은 톤으로.
  - `PILLS = ("찐팬만 아는 문제", "오타쿠 판별기", "3초 안에 맞혀 봐요")`, 하단 문구 형식별 고정(예: silhouette "3초 안에 맞혀 봐요", mosaic "점점 선명해져요", neon "몇 초 만에 맞혔어요?").
  - `real_rate(q: dict) -> int | None` — `play_count`(int 변환) ≥ 30 이고 `correct_rate`가 숫자로 바뀌면 `round(float(...))`, 아니면 None.
  - `hook_for(fmt: str, today: date, salt: int, rate: int | None) -> Hook` — 날짜+salt로 회전. `rate`가 있으면 pill = `f"정답률 {rate}%"`, 없으면 PILLS 회전.

- [ ] **Step 1: Write the failing tests** — `test_every_format_has_hooks`(6형식 키 모두, 각 ≥2개), `test_no_number_without_enough_plays`(`play_count` 29, rate 40 → `real_rate` None → `hook_for(...).pill`에 숫자 없음: `not re.search(r"\d", pill)`), `test_real_rate_shown_when_enough_plays`(play_count 30, correct_rate 7.4 → pill `"정답률 7%"`), `test_rate_accepts_string_and_none`(`"40"`→40, `"0.00"`→0, None→None, `"abc"`→None), `test_hook_rotates_by_day`(같은 날 같은 결과, 연속 날짜에 한 번 이상 바뀜). Node: `toPoolQ` 결과에 `correct_rate` 포함·없으면 null.
- [ ] **Step 2: Run** `pytest tests/test_promo_hooks.py -q` 와 `node --test test/promo_pool.test.js` — Expected: FAIL.
- [ ] **Step 3: Implement** `hooks.py`와 `promo_pool.mjs` 변경.
- [ ] **Step 4: Run** 같은 두 명령 + `npm test` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(promo): hook copy with real accuracy only`

### Task 4: 30fps 렌더러

**Files:**
- Modify: `pipeline/alias_pipeline/promo/render.py`
- Test: `pipeline/tests/test_promo_render.py`

**Interfaces:**
- Consumes: Task 1 `theme.*`, `Fonts.display`; Task 2 `cover`, `pixelate`, `mosaic_block`, `neon`, `silhouette`; Task 3 `Hook`.
- Produces:
  - `_encode(frames: Iterable[Image.Image], out: Path) -> RenderResult` — **스트리밍**(제너레이터를 그대로 받아 한 장씩 씀). 같은 그림 반복이 필요하면 호출 쪽이 같은 객체를 여러 번 내보낸다.
  - `a_question_frame(fmt, q, idx, count, fonts, images, theme: str, t: float, hook: Hook | None, mask: Image.Image | None = None) -> Image.Image` — t는 문제 안 경과 초(0~4). `hook`은 idx 0일 때만 넘긴다; None이면 제목 자리에 문제 문구, 알약 자리에 `f"{idx+1}/{count}"`.
  - `a_answer_frame(fmt, q, fonts, images, theme, t: float, mask=None) -> Image.Image` — t는 0~2. silhouette: 첫 4프레임 흰 번쩍 후 컬러 원본; neon: 0~0.5초 원본으로 서서히 바뀜; 모두 "정답!" 도장 + 정답 글자 올라옴.
  - `render_a(item, out, fonts, images, theme: str, hook: Hook, masks: dict[str, Image.Image] | None = None) -> RenderResult` — masks 키는 `video_id`.
  - `render_b(song, out, fonts, theme: str) -> RenderResult` — 가짜 이퀄라이저(시간 기반), 10초 진행 막대, 정답 3초, 아웃트로 2초.
  - 움직임 규칙: 진행 막대 `frac = 1 - t/4`; 초가 바뀔 때 숫자 pop(약 6프레임); 마지막 3초 사진 틀 좌우 흔들림 `|offset_x| ≤ 8`; mosaic는 `mosaic_block(t, 4)`.
  - 끝 질문·아웃트로도 같은 테마 배경(아웃트로는 첫 화면과 같은 테마 → 반복 재생이 이어짐).

- [ ] **Step 1: Update/write failing tests** — 기존 `test_render_a_makes_22_second_vertical_video`(660프레임)·`test_render_b_makes_15_second_video`(450프레임)를 새 시그니처로; `test_first_second_already_shows_the_question`은 남색 `BG` 비교 대신 "0.5초 프레임과 `background(theme)`의 차이 픽셀 비율 > 0.02"로; 새로: `test_frames_actually_move`(0.1초와 2.9초 프레임이 다름), `test_hook_only_on_first_question`(monkeypatch로 `a_question_frame` 호출을 기록 → idx 0만 `hook is not None`), `test_shake_stays_within_8px`(흔들림 함수 또는 offset 값 범위 검사), `test_silhouette_answer_reveals_color`(정답 1초 프레임이 문제 프레임보다 채도 높음), `test_encode_streams_without_list`(제너레이터를 넘겨도 동작), `test_very_long_answer_stays_inside_frame` 유지.
- [ ] **Step 2: Run** `pytest tests/test_promo_render.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement** 렌더러. 정적 레이어(배경, 테마별 1장; 문제별 틀 속 사진 베이스)는 문제 단위로 한 번만 만들고 프레임마다 복사 후 위에 그린다.
- [ ] **Step 4: Run** `pytest tests/test_promo_render.py -q` 후 시간 확인: `python -c` 로 실제 크기 사진 3장의 silhouette A 1편 렌더 시간 출력 — Expected: PASS, A ≤ 180초, B ≤ 120초.
- [ ] **Step 5: Commit** `feat(promo): 30fps animated renderer with theme kit`

### Task 5: 6형식 순서와 업로드 문구

**Files:**
- Modify: `pipeline/alias_pipeline/promo/pick.py` (`A_FORMATS`, `_a_maker`), `pipeline/alias_pipeline/promo/copy.py` (`A_COPY`에 `silhouette`, `neon` 각 3개)
- Test: `pipeline/tests/test_promo_pick.py`, 문구 테스트 파일(있으면 그 파일)

**Interfaces:**
- Produces: `A_FORMATS = ("silhouette", "emoji", "neon", "chosung", "mosaic", "year")`(사진·글자 번갈아; 평소 2칸 전진이라 하루 = 사진 1 + 글자 1). `PHOTO_FORMATS = ("silhouette", "neon", "mosaic")`(pick.py에 정의, run.py가 import). `_a_maker`: silhouette·neon은 `_mosaic_prompt`와 같은 조건(사진 문제).
- 업로드 제목은 화면 자극 문구와 같은 톤, 낚시·사실과 다른 문구 금지(기존 `copy.py` 규칙), 제목 100자 이내, 해시태그 3~5개.

- [ ] **Step 1: Update/write failing tests** — 기존 `A_FORMATS` 고정 단언과 순번 기대값(예: `next_a == 5`, `["mosaic","year"]`)을 6형식 기준으로 고친다; 새로 `test_old_next_a_values_still_work`(next_a 0~5 모두 예외 없이 2개), `test_day_is_one_photo_one_text`(큰 풀에서 next_a 0·2·4 → 각 날 형식 하나는 PHOTO_FORMATS, 하나는 아님), `test_every_format_has_copy`(`A_FORMATS` 전부 `a_copy` 동작).
- [ ] **Step 2: Run** `pytest tests/test_promo_pick.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest tests/test_promo_pick.py tests/test_promo_pack.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(promo): add silhouette and neon formats to rotation`

### Task 6: 실행 흐름 연결

**Files:**
- Modify: `pipeline/alias_pipeline/promo/run.py`, `pipeline/alias_pipeline/promo/deps.py`
- Test: `pipeline/tests/test_promo_run.py`

**Interfaces:**
- Consumes: `PHOTO_FORMATS`, `theme_for`, `hook_for`, `real_rate`, `cutout_ok`, `Cutter`, `load_cutter`, 새 `render_a`/`render_b` 시그니처.
- Produces:
  - `LocalPromoDeps.cutter() -> Cutter | None` (= `load_cutter()`), 테스트 `FakeDeps.cutter()`는 주입 가능.
  - `_photo_questions`는 `PHOTO_FORMATS` 전체를 본다; "사진이 없어 건너뜀" 검사도 `PHOTO_FORMATS` 기준.
  - silhouette 항목: 렌더 직전 각 문제 원본 사진에 cutter 적용 → 모두 `cutout_ok`면 `masks`로 넘김. cutter가 None이거나, 예외가 나거나, 하나라도 품질 미달이면 **같은 문제로** `it = it.model_copy(update={"format": "mosaic"})` 후 렌더하고 notes에 `"A silhouette: 실루엣 오려 내기 실패 → 모자이크로 대신"` 한 줄. 오려 낸 마스크는 `.cache/<question_id>.mask.png`로 저장·재사용.
  - 테마: A k번째(만든 순서) = `theme_for(today, k)`, B = `theme_for(today, 2)`. 훅: `hook_for(it.format, today, k, real_rate(it.questions[0]))`.
  - `made_a`·pack.md·알림에는 실제로 만든 형식(대체됐으면 mosaic)이 기록된다.

- [ ] **Step 1: Write the failing tests** — `test_silhouette_uses_masks_when_cutter_ok`(FakeDeps cutter가 30% 마스크 → render_a에 masks 전달, 형식 silhouette 유지), `test_silhouette_falls_back_to_mosaic_without_cutter`(cutter None → made 형식 mosaic, notes 문구 포함, 같은 question_id), `test_cutter_exception_falls_back_to_mosaic`(cutter가 예외 → 실행 성공, mosaic, notes), `test_bad_cutout_falls_back`(2% 마스크 → mosaic), `test_neon_and_silhouette_fetch_photos`(사진 받기 대상에 포함), `test_themes_differ_per_slot`(render 호출 인자 기록 → A1·A2·B 테마 서로 다름). 기존 FakeDeps에 `cutter()` 추가.
- [ ] **Step 2: Run** `pytest tests/test_promo_run.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** 전체 `cd pipeline && .venv/Scripts/python -m pytest -q` 와 루트 `npm test` — Expected: 전부 PASS.
- [ ] **Step 5: Commit** `feat(promo): wire themes, hooks and silhouette fallback into daily run`

### Task 7: 샘플 영상, 운영 문서, 운영자 확인

**Files:**
- Create: `pipeline/alias_pipeline/promo/samples.py` (개발용 CLI, 업로드 없음)
- Modify: `docs/p6-marketing-ops-guide.md`, `docs/alias-pipeline-ops-guide.md` (rembg 선택 설치, `PROMO_DISPLAY_FONT`, 새 형식, 대체 규칙)
- Test: `pipeline/tests/test_promo_samples.py`

**Interfaces:**
- `python -m alias_pipeline.promo.samples --out <dir> --photos <dir>` — `--photos`의 그림 파일로 가짜 사진 문제 3개를 만들어 silhouette·neon·mosaic·emoji·chosung·year A 영상 6편과 B 1편을 `<dir>`에 렌더한다. 네트워크·DB·업로드·상태 파일을 건드리지 않는다. 각 편의 렌더 시간을 출력.

- [ ] **Step 1: Write the failing test** — `test_samples_renders_all_without_network`(tmp 사진 3장 → 7개 mp4 생성, `socket` 연결 시도 시 실패하도록 monkeypatch, cutter None이면 silhouette 샘플은 mosaic로 대체되고 파일 이름에 표시).
- [ ] **Step 2: Run** `pytest tests/test_promo_samples.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement** `samples.py`와 문서 갱신.
- [ ] **Step 4: Run** 전체 테스트 — Expected: PASS.
- [ ] **Step 5: Commit** `feat(promo): sample renderer and ops docs for shorts redesign`
- [ ] **Step 6: STOP — 운영자 승인 필요:** rembg 설치(`pip install -r requirements-promo-extra.txt`)와 모델 첫 내려받기(약 170MB). 승인 후 설치하고, 사이트 사진 퀴즈 사진 몇 장(DB `quiz_questions.video_id`, 기존 `fetch_images`로)을 `docs/private/promo/samples/photos/`에 받아 샘플 7편을 `docs/private/promo/samples/`에 렌더, 시간(A ≤ 180초, B ≤ 120초) 확인.
- [ ] **Step 7: STOP — 운영자 눈 확인:** 샘플 영상을 운영자에게 보내고 승인받는다. master 병합·서비스 재시작은 그 뒤 별도 승인.
