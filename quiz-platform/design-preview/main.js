// Quiz-Rank.com 홈 시안: 첫 화면의 맛보기 퀴즈(모자이크로 가려진 앨범 포스터 + 자동 재생 노래), 진행 방식 아코디언, 타일 등장, 사진 움직임.
// 맛보기 점수는 실제 사진 퀴즈(js/utils/reveal.js)와 같은 규칙이다: 20초에 걸쳐 선명해지고, 점수는 100점에서 20점까지 선형으로 줄어든다.
// 시계는 노래가 실제로 재생되는 동안에만 간다. 노래는 실제 노래 퀴즈와 같은 YouTube 공식 영상 플레이어(화면은 가림)로 재생한다.
(function () {
  'use strict';
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ───────── 맛보기 퀴즈 ─────────
  var art = function (path) { return 'https://is1-ssl.mzstatic.com/image/thumb/' + path + '/1000x1000bb.jpg'; };
  var ROUNDS = [
    { art: art('Music112/v4/4e/64/34/4e64344b-3ac6-c503-2c41-257a15401416/192641873096_Cover.jpg'), vid: '9wUKhEgnllc', start: 52, end: 62, who: '뉴진스', title: 'Hype Boy', cover: '1집 EP ‘New Jeans’', opts: ['뉴진스 - Hype Boy', '뉴진스 - Ditto', '르세라핌 - ANTIFRAGILE', '아일릿 - Magnetic'], ans: 0 },
    { art: art('Music211/v4/07/7a/aa/077aaab2-d536-adc3-3e9b-297435c22ff8/00888735947483_Cover.jpg'), vid: 'phuiiNCxRMg', start: 54, end: 64, who: '에스파', title: 'Supernova', cover: '싱글 ‘Supernova’', opts: ['에스파 - Supernova', '에스파 - Next Level', '아이브 - After LIKE', '스테이씨 - ASAP'], ans: 0 },
    { art: art('Music112/v4/67/f8/16/67f8164a-bfc2-f29b-e241-800426a968ef/cover_KM0015013_1.jpg'), vid: 'Y8JFxS1HlDo', start: 50, end: 60, who: '아이브', title: 'LOVE DIVE', cover: '싱글 ‘LOVE DIVE’', opts: ['아이브 - LOVE DIVE', '아이브 - ELEVEN', '있지 - WANNABE', '(여자)아이들 - Queencard'], ans: 0 },
    { art: art('Music125/v4/6d/2e/c9/6d2ec954-d8d8-b26a-1a8f-def6026815c5/mzi.orccormf.jpg'), vid: 'jeqdYqsrsA0', start: 100, end: 110, who: '아이유', title: '좋은 날', cover: '앨범 ‘Real’', opts: ['아이유 - 좋은 날', '아이유 - 밤편지', '태연 - 사계', '에이핑크 - LUV'], ans: 0 }
  ];
  var TIME_MS = 20000, MAX = 100, MIN = 20, REDUCED_CELLS = 24;

  var photo = document.querySelector('.hero-photo');
  var canvas = document.getElementById('shot');
  var qEl = document.getElementById('duel-q');
  var optsEl = document.getElementById('duel-opts');
  var scoreEl = document.getElementById('duel-score');
  var noteEl = document.getElementById('duel-note');
  var nextBtn = document.getElementById('duel-next');
  var soundBtn = document.getElementById('duel-sound');
  var playBtn = document.getElementById('hero-play');
  var NOTE = noteEl ? noteEl.textContent : '';

  // YouTube IFrame API 는 처음 필요할 때 한 번만 불러온다.
  var apiState = 0, apiWaiters = [];
  function withYT(ok, fail) {
    if (window.YT && window.YT.Player) { ok(); return; }
    apiWaiters.push({ ok: ok, fail: fail });
    if (apiState) return;
    apiState = 1;
    var prev = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = function () { if (prev) prev(); apiState = 2; apiWaiters.splice(0).forEach(function (w) { w.ok(); }); };
    var s = document.createElement('script');
    s.src = 'https://www.youtube.com/iframe_api'; s.async = true;
    s.onerror = function () { apiState = 3; apiWaiters.splice(0).forEach(function (w) { if (w.fail) w.fail(); }); };
    document.head.appendChild(s);
  }

  // (YouTube 불러오기 변수가 만들어진 다음에 시작해야 한다)
  if (canvas && canvas.getContext && optsEl) initDuel();

  function initDuel() {
    var ctx = canvas.getContext('2d');
    var off = document.createElement('canvas');
    var octx = off.getContext('2d');
    var imgs = ROUNDS.map(function (r) { var im = new Image(); im.src = r.art; return im; });
    var round = -1, timer = 0, answered = false;
    var player = null, ready = false, startedOnce = false, replays = 0, errors = 0, audioDead = false;
    var running = false, elapsed = 0, lastT = 0, blockedT = 0, advanceT = 0, probed = false;

    function size() {
      var dpr = Math.min(2, window.devicePixelRatio || 1);
      var w = Math.max(2, Math.round(canvas.clientWidth * dpr)), h = Math.max(2, Math.round(canvas.clientHeight * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    }

    // 포스터를 칸 수(cells)만큼 뭉개서 그린다. cells 가 충분히 크면 원본으로.
    function draw(cells) {
      var im = imgs[round];
      if (!im || !im.complete || !im.naturalWidth) return;
      size();
      var W = canvas.width, H = canvas.height;
      var iw = im.naturalWidth, ih = im.naturalHeight, ratio = W / H;
      var sw = iw, sh = iw / ratio;
      if (sh > ih) { sh = ih; sw = ih * ratio; }
      var sx = (iw - sw) / 2, sy = (ih - sh) * 0.2;
      if (cells >= 150) { ctx.imageSmoothingEnabled = true; ctx.drawImage(im, sx, sy, sw, sh, 0, 0, W, H); return; }
      var cw = Math.max(2, Math.round(cells)), ch = Math.max(2, Math.round(cells * H / W));
      off.width = cw; off.height = ch;
      octx.drawImage(im, sx, sy, sw, sh, 0, 0, cw, ch);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(off, 0, 0, cw, ch, 0, 0, W, H);
    }

    function points(ms) { return reduce ? MAX : Math.round(MAX - (MAX - MIN) * Math.min(1, ms / TIME_MS)); }
    function cellsAt(ms) { if (reduce) return REDUCED_CELLS; var t = Math.min(1, ms / TIME_MS); return 8 + 160 * Math.pow(t, 1.7); }
    function shuffle(a) { for (var i = a.length - 1; i > 0; i--) { var j = Math.floor(Math.random() * (i + 1)); var t = a[i]; a[i] = a[j]; a[j] = t; } return a; }
    function setScore(html) { scoreEl.innerHTML = html; }
    function setNote(t) { noteEl.textContent = t; noteEl.hidden = false; }
    function showPlay() { if (playBtn && !answered && !audioDead) playBtn.hidden = false; }
    function hidePlay() { if (playBtn) playBtn.hidden = true; }

    // 시계: 노래가 나오는 동안에만 흐른다(소리를 못 내는 환경에서는 바로 흐른다).
    function clockOn() { if (!running) { running = true; lastT = performance.now(); } }
    function clockOff() { if (running) { elapsed += performance.now() - lastT; running = false; } }
    function now() { return elapsed + (running ? performance.now() - lastT : 0); }

    function begin(i) {
      clearInterval(timer); clearTimeout(blockedT); clearTimeout(advanceT);
      round = i % ROUNDS.length;
      var r = ROUNDS[round];
      answered = false; startedOnce = false; replays = 0; elapsed = 0; running = false;
      qEl.textContent = '이 노래 제목은?';
      canvas.setAttribute('aria-label', '모자이크로 가려진 앨범 포스터');
      var order = shuffle(r.opts.map(function (t, k) { return { t: t, ok: k === r.ans }; }));
      optsEl.innerHTML = '';
      order.forEach(function (o) {
        var b = document.createElement('button');
        b.type = 'button'; b.dataset.ok = o.ok ? '1' : '0';
        var cut = o.t.indexOf(' - ');   // '가수 - 곡명' 을 두 칸으로 나눠 좁은 화면에서는 가수 아래 곡명으로 쌓는다
        [['o-who', cut < 0 ? '' : o.t.slice(0, cut)], ['o-dash', cut < 0 ? '' : ' - '], ['o-title', cut < 0 ? o.t : o.t.slice(cut + 3)]].forEach(function (p) {
          if (!p[1]) return;
          var s = document.createElement('span'); s.className = p[0]; s.textContent = p[1]; b.appendChild(s);
        });
        b.addEventListener('click', function () { answer(b); });
        optsEl.appendChild(b);
      });
      nextBtn.hidden = true;
      setNote(NOTE);
      var go = function () {
        photo.classList.add('is-ready');
        draw(cellsAt(0));
        setScore(reduce ? '맞히면 <b id="duel-pts" class="nums">100</b>점' : '지금 맞히면 <b id="duel-pts" class="nums">100</b>점');
        if (audioDead) clockOn();
        timer = setInterval(tick, 100);
      };
      var im = imgs[round];
      if (im.complete && im.naturalWidth) go();
      else { im.addEventListener('load', go, { once: true }); im.addEventListener('error', function () { advanceT = setTimeout(function () { begin(round + 1); }, 300); }, { once: true }); }
      playRound();   // YouTube 불러오기는 포스터 이미지와 동시에 시작한다
      if (!probed) { probed = true; probeAutoplay().then(function (ok) { if (!ok) showBlocked(); }); }
    }

    function tick() {
      if (answered) return;
      var ms = now();
      draw(cellsAt(ms));
      var el = document.getElementById('duel-pts');
      if (el && !reduce) el.textContent = points(ms);
    }

    // ───── 소리 ─────
    function loadClip() {
      var r = ROUNDS[round];
      player.loadVideoById({ videoId: r.vid, startSeconds: r.start, endSeconds: r.end });
    }
    // 브라우저는 사용자가 한 번도 누르지 않은 페이지의 소리 있는 자동 재생을 막는다(Chrome·Safari·Firefox 공통, 사이트가 바꿀 수 없다).
    // 막힌 것을 최대한 빨리 알아채서 '노래 듣기' 버튼을 바로 보여 준다: ① 시작하자마자 무음 소리를 재생해 보는 검사 ② YouTube 의 onAutoplayBlocked ③ 안전망 타이머.
    var BLOCKED_NOTE = '브라우저가 소리 자동 재생을 막았어요. 포스터의 ‘노래 듣기’를 눌러 주세요.';
    function showBlocked() { if (startedOnce || answered || audioDead) return; showPlay(); setNote(BLOCKED_NOTE); }
    function armBlockedCheck() { clearTimeout(blockedT); blockedT = setTimeout(showBlocked, 1500); }
    function probeAutoplay() {
      return new Promise(function (resolve) {
        try {
          var n = 800, buf = new ArrayBuffer(44 + n), v = new DataView(buf);
          var w = function (o, s) { for (var i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
          w(0, 'RIFF'); v.setUint32(4, 36 + n, true); w(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
          v.setUint32(24, 8000, true); v.setUint32(28, 8000, true); v.setUint16(32, 1, true); v.setUint16(34, 8, true); w(36, 'data'); v.setUint32(40, n, true);
          for (var k = 0; k < n; k++) v.setUint8(44 + k, 128);   // 8비트 무음
          var url = URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
          var a = new Audio(url), p = a.play();
          if (!p || !p.then) { resolve(true); return; }
          p.then(function () { a.pause(); URL.revokeObjectURL(url); resolve(true); }, function (err) { URL.revokeObjectURL(url); resolve(!(err && err.name === 'NotAllowedError')); });
        } catch (e) { resolve(true); }
      });
    }
    function noAudio() {
      audioDead = true; hidePlay(); soundBtn.hidden = true;
      if (!answered) { clockOn(); setNote('이 환경에서는 노래를 재생할 수 없어요. 포스터만 보고 맞혀 보세요.'); }
    }
    function playRound() {
      if (audioDead) return;
      if (player) { if (ready) { loadClip(); armBlockedCheck(); } return; }
      var r = ROUNDS[round];
      withYT(function () {
        player = new YT.Player('yt-player', {
          width: '640', height: '360', videoId: r.vid,
          playerVars: { autoplay: 1, controls: 0, disablekb: 1, fs: 0, rel: 0, playsinline: 1, modestbranding: 1, iv_load_policy: 3, start: r.start, end: r.end, origin: location.origin },
          events: { onReady: onReady, onStateChange: onState, onError: onError, onAutoplayBlocked: showBlocked }
        });
      }, noAudio);
    }
    function onReady(e) { ready = true; e.target.playVideo(); armBlockedCheck(); }
    function onState(e) {
      var s = e.data;
      if (s === 1) {                                   // 재생 중
        startedOnce = true; hidePlay(); soundBtn.hidden = false;
        if (!answered) { clockOn(); setNote(NOTE); }
      } else if (s === 0) {                            // 구간이 끝남: 정답을 고를 때까지 되풀이, 정답 뒤에는 한 번 더 들려 주고 멈춘다
        if (!answered) loadClip();
        else if (replays > 0) { replays--; loadClip(); }
      } else if (s === 2 || s === 3) {                 // 멈춤·버퍼링
        clockOff();
      }
    }
    function onError() {
      errors++;
      if (errors >= ROUNDS.length) { noAudio(); return; }
      if (answered) return;
      setNote('이 곡은 재생할 수 없어서 다음 곡으로 넘어갈게요.');
      clockOff();
      advanceT = setTimeout(function () { if (player && ready) { begin(round + 1); } }, 1400);
    }
    function pauseAudio() { clockOff(); if (player && ready && startedOnce && player.pauseVideo) player.pauseVideo(); }
    function resumeAudio() { if (player && ready && startedOnce && !answered && !audioDead && player.playVideo) player.playVideo(); }

    if (playBtn) playBtn.addEventListener('click', function () {
      hidePlay();
      if (player && ready) { loadClip(); } else if (!player) { playRound(); }
      armBlockedCheck();
    });
    soundBtn.addEventListener('click', function () {
      if (!player || !ready) return;
      if (player.isMuted()) { player.unMute(); soundBtn.textContent = '소리 끄기'; } else { player.mute(); soundBtn.textContent = '소리 켜기'; }
    });

    function answer(btn) {
      if (answered) return;
      var ms = now();
      answered = true;
      clearInterval(timer); clearTimeout(blockedT); hidePlay(); clockOff();
      var r = ROUNDS[round];
      var right = btn.dataset.ok === '1';
      var pts = right ? points(ms) : 0;
      Array.prototype.forEach.call(optsEl.children, function (b) {
        b.disabled = true;
        if (b.dataset.ok === '1') b.classList.add('is-right');
        else if (b === btn) b.classList.add('is-wrong');
        else b.classList.add('is-dim');
      });
      draw(999);
      canvas.setAttribute('aria-label', r.who + ' ‘' + r.title + '’ 앨범 포스터');
      setNote(r.who + ' - ' + r.title + ' · 포스터는 ' + r.cover + ' 커버예요.');
      if (right) setScore('정답! <b class="nums">' + pts + '</b>점');
      else setScore('아쉬워요! 정답은 노란 보기예요');
      nextBtn.hidden = false;
      nextBtn.focus({ preventScroll: true });
      if (player && ready && startedOnce) { replays = 1; loadClip(); }   // 정답을 확인한 뒤 같은 구간을 한 번 더 들려 준다
    }

    nextBtn.addEventListener('click', function () { begin(round + 1); });
    var rz = 0;
    window.addEventListener('resize', function () { clearTimeout(rz); rz = setTimeout(function () { if (round >= 0) draw(answered ? 999 : cellsAt(now())); }, 120); });

    // 첫 화면이 화면에서 벗어나거나 탭이 가려지면 소리와 시계를 멈추고, 돌아오면 이어서 재생한다.
    var heroEl = document.getElementById('top'), heroVisible = true;
    if (heroEl && 'IntersectionObserver' in window) {
      new IntersectionObserver(function (es) { heroVisible = es[0].isIntersecting; if (heroVisible) { if (!document.hidden) resumeAudio(); } else pauseAudio(); }, { threshold: 0.15 }).observe(heroEl);
    }
    document.addEventListener('visibilitychange', function () { if (document.hidden) pauseAudio(); else if (heroVisible) resumeAudio(); });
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
