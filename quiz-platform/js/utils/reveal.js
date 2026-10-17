// reveal.js - 이미지 퀴즈의 단계별 공개(줌·블러·모자이크·실루엣·일부 가림) 계산. DOM을 건드리지 않는 순수 함수라 Node에서 테스트한다.
//
// 타임어택: 문제가 뜬 순간부터 시간이 지날수록 사진이 저절로 선명해지고(progressAt), 빨리 맞힐수록 점수가 덜 깎인다(timePoints).
//   - TIME_LIMIT_MS(20초)에 걸쳐 완전히 선명해지고, 점수는 100점에서 20점까지 선형으로 줄어든다(그 뒤로는 20점 유지).
// 단계 방식(stage 0~3)은 호환을 위해 남겨 두었다: 0(처음) → 1 → 2 → 3(완전 공개: 정답을 고른 뒤).
(function (root) {
    var MODES = ['zoom', 'blur', 'mosaic', 'silhouette', 'mask'];
    var POINTS = [100, 70, 40];
    var FULL = 3;                       // 완전 공개 단계

    var ZOOM_SCALE = [4, 2.4, 1.5, 1];
    var BLUR_PX = [26, 13, 5, 0];
    var MOSAIC_CELLS = [12, 24, 48, 0]; // 가로 칸 수 (0 = 원본)
    var SILHOUETTE_BRIGHTNESS = [0, 0.2, 0.55, 1];
    var MASK_SCALE = [1, 0.6, 0.3, 0];

    var TIME_LIMIT_MS = 20000;          // 이 시간이 지나면 사진이 완전히 선명해진다
    var MAX_POINTS = 100;
    var MIN_POINTS = 20;

    function num(v, lo, hi, dflt) {
        v = typeof v === 'number' ? v : parseFloat(v);
        if (!isFinite(v)) return dflt;
        return Math.min(hi, Math.max(lo, v));
    }

    // 문제 설정(q.reveal)과 퀴즈 기본 방식을 합쳐 안전한 설정으로 만든다. 방식이 없으면 null(일반 이미지 문제).
    function normalize(quizMode, questionReveal) {
        var r = questionReveal && typeof questionReveal === 'object' ? questionReveal : {};
        var mode = MODES.indexOf(r.mode) !== -1 ? r.mode : (MODES.indexOf(quizMode) !== -1 ? quizMode : null);
        if (!mode) return null;
        return {
            mode: mode,
            x: num(r.x, 0, 100, 50),   // 초점(%) — 줌의 중심, 가림 상자의 중심
            y: num(r.y, 0, 100, 35),
            w: num(r.w, 5, 100, 40),   // 가림 상자 크기(%)
            h: num(r.h, 5, 100, 30)
        };
    }

    function clampStage(stage) {
        stage = parseInt(stage, 10);
        if (!isFinite(stage) || stage < 0) return 0;
        return stage > FULL ? FULL : stage;
    }

    // 단계별 CSS 값. 반환: { transform, transformOrigin, filter, mosaicCells, mask: {x,y,w,h}|null }
    function styleFor(cfg, stage) {
        stage = clampStage(stage);
        var out = { transform: 'none', transformOrigin: '50% 50%', filter: 'none', mosaicCells: 0, mask: null };
        if (!cfg || stage >= FULL) return out;
        if (cfg.mode === 'zoom') {
            out.transform = 'scale(' + ZOOM_SCALE[stage] + ')';
            out.transformOrigin = cfg.x + '% ' + cfg.y + '%';
        } else if (cfg.mode === 'blur') {
            out.filter = BLUR_PX[stage] > 0 ? 'blur(' + BLUR_PX[stage] + 'px)' : 'none';
        } else if (cfg.mode === 'mosaic') {
            out.mosaicCells = MOSAIC_CELLS[stage];
        } else if (cfg.mode === 'silhouette') {
            out.filter = 'brightness(' + SILHOUETTE_BRIGHTNESS[stage] + ')';
        } else if (cfg.mode === 'mask') {
            var k = MASK_SCALE[stage];
            if (k > 0) out.mask = { x: cfg.x, y: cfg.y, w: cfg.w * k, h: cfg.h * k };
        }
        return out;
    }

    // ── 타임어택 ──
    function lerp(a, b, t) { return a + (b - a) * t; }
    // 배열 [단계0, 단계1, 단계2, 단계3] 사이를 progress(0~1)로 부드럽게 보간
    function sample(arr, p) {
        var x = p * (arr.length - 1);
        var i = Math.min(arr.length - 2, Math.floor(x));
        return lerp(arr[i], arr[i + 1], x - i);
    }
    function clamp01(p) { p = parseFloat(p); return !isFinite(p) ? 0 : Math.min(1, Math.max(0, p)); }

    // 경과 시간(ms) → 공개 진행도 0(가장 흐림) ~ 1(완전 선명)
    function progressAt(elapsedMs) { return clamp01(elapsedMs / TIME_LIMIT_MS); }

    // 경과 시간(ms) → 지금 맞혔을 때의 점수 (100 → 20, 선형)
    function timePoints(elapsedMs) {
        return Math.round(lerp(MAX_POINTS, MIN_POINTS, progressAt(elapsedMs)));
    }

    // 진행도(0~1)별 CSS 값. styleFor 와 같은 모양을 돌려주되 중간값을 연속적으로 만든다.
    function styleAt(cfg, progress) {
        var p = clamp01(progress);
        var out = { transform: 'none', transformOrigin: '50% 50%', filter: 'none', mosaicCells: 0, mask: null };
        if (!cfg || p >= 1) return out;
        if (cfg.mode === 'zoom') {
            out.transform = 'scale(' + sample(ZOOM_SCALE, p).toFixed(3) + ')';
            out.transformOrigin = cfg.x + '% ' + cfg.y + '%';
        } else if (cfg.mode === 'blur') {
            var px = sample(BLUR_PX, p);
            out.filter = px > 0.4 ? 'blur(' + px.toFixed(1) + 'px)' : 'none';
        } else if (cfg.mode === 'mosaic') {
            out.mosaicCells = Math.max(8, Math.round(lerp(10, 80, p)));   // 가로 칸 수를 늘려 가며 원본에 가까워진다
        } else if (cfg.mode === 'silhouette') {
            out.filter = 'brightness(' + sample(SILHOUETTE_BRIGHTNESS, p).toFixed(3) + ')';
        } else if (cfg.mode === 'mask') {
            var k = 1 - p;
            if (k > 0.02) out.mask = { x: cfg.x, y: cfg.y, w: cfg.w * k, h: cfg.h * k };
        }
        return out;
    }

    function pointsFor(stage) { return POINTS[Math.min(clampStage(stage), POINTS.length - 1)]; }
    function lastHintStage() { return POINTS.length - 1; }
    // 다음 힌트를 보면 줄어드는 점수 (더 볼 힌트가 없으면 0)
    function nextHintCost(stage) {
        stage = clampStage(stage);
        if (stage >= lastHintStage()) return 0;
        return POINTS[stage] - POINTS[stage + 1];
    }

    var api = { TIME_LIMIT_MS: TIME_LIMIT_MS, MAX_POINTS: MAX_POINTS, MIN_POINTS: MIN_POINTS, progressAt: progressAt, timePoints: timePoints, styleAt: styleAt, MODES: MODES, FULL: FULL, normalize: normalize, styleFor: styleFor, pointsFor: pointsFor, nextHintCost: nextHintCost, lastHintStage: lastHintStage };
    root.Reveal = api;
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
