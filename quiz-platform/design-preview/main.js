// Quiz-Rank.com 홈 시안: 첫 화면의 맛보기 퀴즈(점점 선명해지는 사진), 진행 방식 아코디언, 타일 등장, 사진 움직임.
// 점수 규칙은 실제 사진 퀴즈(js/utils/reveal.js)와 같다: 20초에 걸쳐 선명해지고, 점수는 100점에서 20점까지 선형으로 줄어든다.
(function () {
  'use strict';
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ───────── 맛보기 퀴즈 ─────────
  var ROUNDS = [
    { src: 'img/hero-1.jpg', alt: '파리의 에펠탑을 아래에서 올려다본 사진', q: '이곳은 어디일까요?', opts: ['에펠탑', '도쿄타워', '롯데월드타워', '남산타워'], ans: 0 },
    { src: 'img/hero-2.jpg', alt: '아프리카 펭귄이 모래 위에 서 있는 사진', q: '이 동물의 이름은?', opts: ['펭귄', '바다표범', '갈매기', '북극곰'], ans: 0 },
    { src: 'img/hero-3.jpg', alt: '경복궁 근정전을 정면에서 찍은 사진', q: '이곳은 어디일까요?', opts: ['경복궁', '창덕궁', '덕수궁', '불국사'], ans: 0 },
    { src: 'img/hero-4.jpg', alt: '나폴리식 피자를 가까이에서 찍은 사진', q: '이 음식은 무엇일까요?', opts: ['피자', '라자냐', '키슈', '파이'], ans: 0 }
  ];
  var TIME_MS = 20000, MAX = 100, MIN = 20;

  var photo = document.querySelector('.hero-photo');
  var canvas = document.getElementById('shot');
  var fallback = document.getElementById('shot-img');
  var qEl = document.getElementById('duel-q');
  var optsEl = document.getElementById('duel-opts');
  var scoreEl = document.getElementById('duel-score');
  var noteEl = document.getElementById('duel-note');
  var nextBtn = document.getElementById('duel-next');
  if (canvas && canvas.getContext && optsEl) initDuel();

  function initDuel() {
    var ctx = canvas.getContext('2d');
    var off = document.createElement('canvas');
    var octx = off.getContext('2d');
    var imgs = ROUNDS.map(function (r) { var im = new Image(); im.src = r.src; return im; });
    var round = -1, started = 0, timer = 0, answered = false, view = null;

    function size() {
      var dpr = Math.min(2, window.devicePixelRatio || 1);
      var w = Math.max(2, Math.round(canvas.clientWidth * dpr)), h = Math.max(2, Math.round(canvas.clientHeight * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    }

    // 사진을 칸 수(cells)만큼 뭉개서 그린다. cells 가 충분히 크면 원본으로.
    function draw(cells) {
      var im = imgs[round];
      if (!im.complete || !im.naturalWidth) return;
      size();
      var W = canvas.width, H = canvas.height;
      var iw = im.naturalWidth, ih = im.naturalHeight, ratio = W / H;
      var sw = iw, sh = iw / ratio;
      if (sh > ih) { sh = ih; sw = ih * ratio; }
      var sx = (iw - sw) / 2, sy = (ih - sh) * 0.35;
      if (cells >= 150) { ctx.imageSmoothingEnabled = true; ctx.drawImage(im, sx, sy, sw, sh, 0, 0, W, H); return; }
      var cw = Math.max(2, Math.round(cells)), ch = Math.max(2, Math.round(cells * H / W));
      off.width = cw; off.height = ch;
      octx.drawImage(im, sx, sy, sw, sh, 0, 0, cw, ch);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(off, 0, 0, cw, ch, 0, 0, W, H);
    }

    function points(ms) { return Math.round(MAX - (MAX - MIN) * Math.min(1, ms / TIME_MS)); }
    function cellsAt(ms) { var t = Math.min(1, ms / TIME_MS); return 8 + 160 * Math.pow(t, 1.7); }

    function shuffle(a) { for (var i = a.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = a[i]; a[i] = a[j]; a[j] = t; } return a; }

    function setScore(html) { scoreEl.innerHTML = html; }

    function begin(i) {
      clearInterval(timer);
      round = i % ROUNDS.length;
      var r = ROUNDS[round];
      answered = false;
      qEl.textContent = r.q;
      fallback.alt = r.alt;
      var order = shuffle(r.opts.map(function (t, k) { return { t: t, ok: k === r.ans }; }));
      optsEl.innerHTML = '';
      order.forEach(function (o) {
        var b = document.createElement('button');
        b.type = 'button'; b.textContent = o.t; b.dataset.ok = o.ok ? '1' : '0';
        b.addEventListener('click', function () { answer(b); });
        optsEl.appendChild(b);
      });
      nextBtn.hidden = true;
      noteEl.hidden = false;
      var go = function () {
        photo.classList.add('is-ready');
        if (reduce) {
          draw(999);
          setScore('보기를 골라 보세요');
          return;
        }
        started = performance.now();
        draw(cellsAt(0));
        setScore('지금 맞히면 <b id="duel-pts" class="nums">100</b>점');
        timer = setInterval(tick, 100);
      };
      var im = imgs[round];
      if (im.complete && im.naturalWidth) go(); else im.addEventListener('load', go, { once: true });
    }

    function tick() {
      var ms = performance.now() - started;
      draw(cellsAt(ms));
      var el = document.getElementById('duel-pts');
      if (el) el.textContent = points(ms);
      if (ms >= TIME_MS) clearInterval(timer);
    }

    function answer(btn) {
      if (answered) return;
      answered = true;
      clearInterval(timer);
      var ms = performance.now() - started;
      var right = btn.dataset.ok === '1';
      var pts = right ? (reduce ? MAX : points(ms)) : 0;
      Array.prototype.forEach.call(optsEl.children, function (b) {
        b.disabled = true;
        if (b.dataset.ok === '1') b.classList.add('is-right');
        else if (b === btn) b.classList.add('is-wrong');
        else b.classList.add('is-dim');
      });
      draw(999);
      noteEl.hidden = true;
      if (right) setScore('정답! <b class="nums">' + pts + '</b>점');
      else setScore('아쉬워요. 정답은 ' + ROUNDS[round].opts[ROUNDS[round].ans]);
      nextBtn.hidden = false;
      nextBtn.focus({ preventScroll: true });
    }

    nextBtn.addEventListener('click', function () { begin(round + 1); });
    var rz = 0;
    window.addEventListener('resize', function () { clearTimeout(rz); rz = setTimeout(function () { if (round >= 0) draw(answered ? 999 : cellsAt(performance.now() - started)); }, 120); });
    document.addEventListener('visibilitychange', function () { if (document.hidden) clearInterval(timer); else if (!answered && !reduce && round >= 0) { timer = setInterval(tick, 100); } });
    begin(0);
  }

  // ───────── 짧은 영상: 움직임을 줄이는 설정이면 첫 장면만 ─────────
  var clip = document.getElementById('clip');
  if (clip) {
    if (reduce) { clip.removeAttribute('autoplay'); clip.pause(); }
    else if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { var p = clip.play(); if (p && p.catch) p.catch(function () {}); } else clip.pause(); }); }, { threshold: 0.2 }).observe(clip);
    } else { var p0 = clip.play(); if (p0 && p0.catch) p0.catch(function () {}); }
  }

  // ───────── 진행 방식 아코디언 ─────────
  var steps = document.getElementById('steps');
  if (steps) {
    var items = Array.prototype.slice.call(steps.querySelectorAll('.step'));
    items.forEach(function (it) {
      var openIt = function () {
        if (it.classList.contains('is-open')) return;
        items.forEach(function (o) { var open = o === it; o.classList.toggle('is-open', open); o.querySelector('h3 button').setAttribute('aria-expanded', open ? 'true' : 'false'); });
      };
      it.addEventListener('click', openIt);
    });
  }

  // ───────── 타일: 줄 단위로 차례대로 등장 ─────────
  var tiles = Array.prototype.slice.call(document.querySelectorAll('.wall .tile'));
  if (tiles.length && 'IntersectionObserver' in window && !reduce) {
    tiles.forEach(function (t, i) { t.setAttribute('data-in', ''); t.style.setProperty('--i', i % 4); });
    var tio = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('is-in'); tio.unobserve(e.target); } });
    }, { rootMargin: '0px 0px -10% 0px', threshold: 0.05 });
    tiles.forEach(function (t) { tio.observe(t); });
    window.addEventListener('load', function () { setTimeout(function () { tiles.forEach(function (t) { var r = t.getBoundingClientRect(); if (r.top < innerHeight && r.bottom > 0) t.classList.add('is-in'); }); }, 2500); });
  }

  // ───────── 사진 움직임: 스크롤에 따라 천천히(transform 만) ─────────
  var drifters = Array.prototype.slice.call(document.querySelectorAll('[data-drift]'));
  if (drifters.length && !reduce) {
    var ticking = false;
    var update = function () {
      ticking = false;
      drifters.forEach(function (el) {
        var host = el.classList.contains('show-object') ? el : el.parentNode;
        var r = host.getBoundingClientRect();
        if (r.bottom < -200 || r.top > innerHeight + 200) return;
        var p = (r.top + r.height / 2 - innerHeight / 2) / innerHeight;   // -1 … 1
        if (el.classList.contains('show-object')) el.style.transform = 'rotate(' + (-5 + p * 4).toFixed(2) + 'deg) translateY(' + (p * -28).toFixed(1) + 'px)';
        else if (el.closest('.foot-photo')) el.style.transform = 'scale(1.18) translateY(' + (p * 22).toFixed(1) + 'px)';
      });
    };
    window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
    update();
  }
})();
