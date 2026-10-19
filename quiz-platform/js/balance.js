// balance.js - 밸런스 게임 플레이: 문항마다 선택(1~3개) → 투표 → 다른 사람들의 선택 비율 → 끝 화면(다수와 일치율)
(function () {
    var params = new URLSearchParams(window.location.search);
    var gameKey = params.get('id');
    var $ = function (id) { return document.getElementById(id); };

    var game = null;
    var questions = [];
    var idx = 0;
    var picked = [];
    var busy = false;
    var tallies = {};          // 문항 id → 집계 {total, counts, mine}
    var started = false;

    function say(el, text) { if (el) el.textContent = text || ''; }
    function show(id, on) { var el = $(id); if (el) el.hidden = !on; }
    function safeUrl(u) { return typeof u === 'string' && /^https:\/\//i.test(u) ? u : ''; }

    // 합이 정확히 100이 되도록 (가장 큰 나머지 순으로 1씩 더한다). 여러 개 고르는 문항은 항목별 비율이라 그대로 반올림.
    function percents(q, tally) {
        var total = tally.total || 0;
        var out = {};
        q.options.forEach(function (o) { out[o.id] = 0; });
        if (!total) return out;
        var counts = tally.counts || {};
        if (q.pick_count > 1) {
            q.options.forEach(function (o) { out[o.id] = Math.round(((counts[o.id] || 0) / total) * 100); });
            return out;
        }
        var parts = q.options.map(function (o) {
            var exact = ((counts[o.id] || 0) / total) * 100;
            return { id: o.id, floor: Math.floor(exact), rem: exact - Math.floor(exact) };
        });
        var left = 100 - parts.reduce(function (s, p) { return s + p.floor; }, 0);
        parts.slice().sort(function (a, b) { return b.rem - a.rem; }).forEach(function (p, i) { if (i < left) p.floor += 1; });
        parts.forEach(function (p) { out[p.id] = p.floor; });
        return out;
    }

    // 가장 많이 선택된 선택지 id들 (고를 개수만큼, 동률이면 함께)
    function topIds(q, tally) {
        var counts = tally.counts || {};
        var sorted = q.options.map(function (o) { return { id: o.id, n: counts[o.id] || 0 }; }).sort(function (a, b) { return b.n - a.n; });
        var cut = sorted[Math.min(q.pick_count, sorted.length) - 1].n;
        if (cut === 0) return [];
        return sorted.filter(function (s) { return s.n >= cut; }).map(function (s) { return s.id; });
    }

    // 선택지가 4개 이상이면 '바둑판'(격자에 번호를 붙이고 체크한 뒤 선택 완료로 확정), 2~3개는 대결(VS)처럼 고르면 바로 집계한다
    function isBoard(q) { return q.options.length >= 4; }
    function needsConfirm(q) { return q.pick_count > 1 || isBoard(q); }

    // ── 화면 ─────────────────────────────
    function optionButton(o, n, i) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'bal-opt';
        b.dataset.id = o.id;
        b.setAttribute('aria-label', (i + 1) + '번 ' + o.label);

        var img = document.createElement('div');
        img.className = 'bal-img';
        var src = safeUrl(o.image_url);
        if (src) {
            var im = document.createElement('img');
            im.alt = o.label;
            im.loading = 'lazy';
            im.decoding = 'async';
            im.referrerPolicy = 'no-referrer';
            im.onerror = function () { im.remove(); };
            im.src = src;
            img.appendChild(im);
        } else {
            // 사진이 없으면 글자 카드: 큰 글씨로 선택지를 보여 준다(칸마다 색이 다르다)
            b.classList.add('text-card');
            b.dataset.i = String(i % 4);
            var big = document.createElement('div');
            big.className = 'bal-big';
            big.textContent = n >= 4 ? (i + 1) + '. ' + o.label : o.label;
            img.appendChild(big);
        }
        b.appendChild(img);

        var check = document.createElement('span');
        check.className = 'bal-check';
        check.textContent = '✓';
        b.appendChild(check);

        var badges = document.createElement('div');
        badges.className = 'bal-badges';
        b.appendChild(badges);

        var res = document.createElement('div');
        res.className = 'bal-result';
        res.innerHTML = '<div class="bal-pct"><span class="n">0</span><small>%</small></div><div class="bal-votes"></div><div class="bal-meter"><i></i></div>';
        img.appendChild(res);

        var label = document.createElement('div');
        label.className = 'bal-label';
        label.textContent = n >= 4 ? (i + 1) + '. ' + o.label : o.label;
        b.appendChild(label);

        b.addEventListener('click', function () { toggle(o.id); });
        return b;
    }

    function renderQuestion() {
        var q = questions[idx];
        picked = [];
        busy = false;
        $('bal-progress').textContent = (idx + 1) + ' / ' + questions.length;
        $('bal-bar-fill').style.width = ((idx) / questions.length * 100) + '%';
        $('bal-prompt').textContent = q.prompt;

        var box = $('bal-options');
        box.className = 'bal-options' + (isBoard(q) ? ' board' : '');
        box.dataset.n = String(q.options.length);
        box.innerHTML = '';
        q.options.forEach(function (o, i) { box.appendChild(optionButton(o, q.options.length, i)); });
        if (q.options.length === 2) {
            var vs = document.createElement('div');
            vs.className = 'bal-vs';
            vs.textContent = 'VS';
            box.appendChild(vs);
        }
        updateHint();
        $('bal-confirm').hidden = !needsConfirm(q);
        $('bal-confirm').disabled = true;
        $('bal-next').hidden = true;
        say($('bal-note'), '');
        say($('bal-total'), '');
        $('bal-stage').scrollIntoView({ block: 'start', behavior: 'smooth' });
    }

    function updateHint() {
        var q = questions[idx];
        var hint = $('bal-hint');
        if (q.pick_count === 1 && !isBoard(q)) { hint.textContent = '하나를 골라 주세요'; return; }
        hint.innerHTML = '';
        hint.appendChild(document.createTextNode((q.pick_count === 1 ? '딱 1개만' : '딱 ' + q.pick_count + '개만') + ' 골라 주세요 '));
        var b = document.createElement('b');
        b.textContent = '(' + picked.length + '/' + q.pick_count + ')';
        hint.appendChild(b);
    }

    function toggle(id) {
        if (busy) return;
        var q = questions[idx];
        var at = picked.indexOf(id);
        if (at >= 0) picked.splice(at, 1);
        else {
            if (q.pick_count === 1) picked = [id];
            else if (picked.length < q.pick_count) picked.push(id);
            else return;
        }
        Array.prototype.forEach.call($('bal-options').querySelectorAll('.bal-opt'), function (el) {
            el.classList.toggle('selected', picked.indexOf(el.dataset.id) >= 0);
        });
        updateHint();
        if (!needsConfirm(q)) submit();
        else $('bal-confirm').disabled = picked.length !== q.pick_count;
    }

    function submit() {
        var q = questions[idx];
        if (busy || picked.length !== q.pick_count) return;
        busy = true;
        $('bal-confirm').disabled = true;
        say($('bal-note'), '집계 중...');
        var mineNow = picked.slice();
        fetch(API_BASE_URL + '/api/balance-vote', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question: q.id, session: getPlaySession(), choices: mineNow })
        }).then(function (r) {
            if (!r.ok) throw new Error('vote ' + r.status);
            return r.json();
        }).then(function (tally) {
            tallies[q.id] = tally;
            reveal(q, tally, mineNow);
        }).catch(function () {
            busy = false;
            $('bal-confirm').disabled = needsConfirm(q) ? picked.length !== q.pick_count : true;
            say($('bal-note'), '집계를 불러오지 못했어요. ' + (needsConfirm(q) ? '다시 한 번 선택 완료를 눌러 주세요.' : '선택지를 다시 눌러 주세요.'));
            if (!needsConfirm(q)) {
                picked = [];
                Array.prototype.forEach.call($('bal-options').querySelectorAll('.bal-opt'), function (el) { el.classList.remove('selected'); });
            }
        });
    }

    function reveal(q, tally, mineNow) {
        var box = $('bal-options');
        var pct = percents(q, tally);
        var top = topIds(q, tally);
        var mine = (tally.mine && tally.mine.length) ? tally.mine : mineNow;
        var changed = mine.slice().sort().join() !== mineNow.slice().sort().join();

        box.classList.add('revealed');
        Array.prototype.forEach.call(box.querySelectorAll('.bal-opt'), function (el) {
            var id = el.dataset.id;
            var isMine = mine.indexOf(id) >= 0;
            var isTop = top.indexOf(id) >= 0;
            el.disabled = true;
            el.classList.toggle('selected', isMine);
            el.classList.toggle('is-top', isTop);
            var badges = el.querySelector('.bal-badges');
            badges.innerHTML = '';
            if (isMine) { var m = document.createElement('span'); m.className = 'bal-badge mine'; m.textContent = '내 선택'; badges.appendChild(m); }
            if (isTop) { var t = document.createElement('span'); t.className = 'bal-badge top'; t.textContent = '👑 1위'; badges.appendChild(t); }
            var n = (tally.counts && tally.counts[id]) || 0;
            el.querySelector('.bal-votes').textContent = n.toLocaleString() + '명';
            animateNumber(el.querySelector('.bal-pct .n'), pct[id] || 0);
            var fill = el.querySelector('.bal-meter i');
            requestAnimationFrame(function () { requestAnimationFrame(function () { fill.style.width = Math.max(pct[id] || 0, 2) + '%'; }); });
        });
        $('bal-bar-fill').style.width = ((idx + 1) / questions.length * 100) + '%';
        say($('bal-total'), (tally.total || 0).toLocaleString() + '명이 이 질문에 답했어요' + (q.pick_count > 1 ? ' · 항목별로 고른 사람의 비율이에요' : ''));
        say($('bal-note'), changed ? '이전에 투표한 선택이 집계에 반영되어 있어요.' : '');
        var next = $('bal-next');
        next.textContent = idx + 1 < questions.length ? '다음 질문 →' : '결과 보기 →';
        next.hidden = false;
        $('bal-confirm').hidden = true;
        next.focus({ preventScroll: true });
        busy = true;
    }

    function animateNumber(el, to) {
        if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) { el.textContent = String(to); return; }
        var start = performance.now(), dur = 700;
        function tick(now) {
            var p = Math.max(0, Math.min(1, (now - start) / dur));   // rAF 시각이 start 보다 앞서면 음수가 되어 '-1%'가 깜빡이므로 0으로 막는다
            el.textContent = String(Math.round(to * (1 - Math.pow(1 - p, 3))));
            if (p < 1) requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
    }

    function next() {
        if (idx + 1 < questions.length) { idx += 1; renderQuestion(); }
        else finish();
    }

    // ── 끝 화면 ──────────────────────────
    function finish() {
        show('bal-stage', false);
        show('bal-final', true);
        fetch(API_BASE_URL + '/api/balance-summary?id=' + encodeURIComponent(game.id) + '&session=' + encodeURIComponent(getPlaySession()))
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (d) {
                if (d && Array.isArray(d.results)) d.results.forEach(function (t) { if (t && t.question_id) tallies[t.question_id] = t; });
            })
            .catch(function () { /* 투표 때 받은 값으로 대체 */ })
            .then(renderFinal);
    }

    function renderFinal() {
        var sum = 0, answered = 0;
        var review = $('bal-review');
        review.innerHTML = '';
        questions.forEach(function (q) {
            var t = tallies[q.id];
            if (!t || !t.mine || !t.mine.length) return;
            answered += 1;
            var top = topIds(q, t);
            var hit = t.mine.filter(function (id) { return top.indexOf(id) >= 0; }).length / q.pick_count;
            sum += hit;
            var pct = percents(q, t);
            var avg = Math.round(t.mine.reduce(function (s, id) { return s + (pct[id] || 0); }, 0) / t.mine.length);
            var labels = t.mine.map(function (id) { var o = q.options.filter(function (x) { return x.id === id; })[0]; return o ? o.label : ''; }).join(' · ');

            var row = document.createElement('div');
            row.className = 'bal-row ' + (hit >= 0.5 ? 'major' : 'minor');
            var a = document.createElement('div'); a.className = 'q'; a.textContent = q.prompt;
            var b = document.createElement('div'); b.className = 'a'; b.textContent = labels;
            var c = document.createElement('div'); c.className = 'p'; c.textContent = avg + '%';
            var s = document.createElement('small'); s.textContent = '같은 선택'; c.appendChild(s);
            row.appendChild(a); row.appendChild(b); row.appendChild(c);
            review.appendChild(row);
        });
        var rate = answered ? Math.round(sum / answered * 100) : 0;
        $('bal-score').textContent = rate + '%';
        var type = rate >= 75 ? '🙌 대세를 읽는 다수파' : rate >= 50 ? '😎 적당히 섞인 균형파' : rate >= 25 ? '🧐 취향이 뚜렷한 개성파' : '🦄 아무도 못 말리는 소수파';
        $('bal-type').textContent = type;
        $('bal-sub').textContent = answered + '개 질문 중 다수의 선택과 일치한 정도예요.';
        shareState.text = '나는 "' + game.title + '" 밸런스 게임에서 다수와 ' + rate + '% 일치했어! (' + type.replace(/^\S+\s/, '') + ') 너는 뭘 골랐어?';
        $('bal-final').scrollIntoView({ block: 'start', behavior: 'smooth' });
    }

    // 이미지 출처 (CC BY 계열은 작성자·라이선스·원본 링크를 밝혀야 한다)
    function renderCredits(credits) {
        var list = $('bal-credits-list');
        if (!list || !Array.isArray(credits) || !credits.length) return;
        credits.forEach(function (c) {
            if (!c) return;
            var li = document.createElement('li');
            li.appendChild(document.createTextNode(String(c.label || '') + ' — ' + String(c.creator || '작성자 미상') + ', ' + String(c.license || '') + ' · '));
            if (safeUrl(c.page)) {
                var a = document.createElement('a');
                a.href = c.page; a.target = '_blank'; a.rel = 'noopener noreferrer nofollow';
                a.textContent = '원본 보기';
                li.appendChild(a);
            }
            list.appendChild(li);
        });
        $('bal-credits').hidden = false;
    }

    // ── 공유 ─────────────────────────────
    var shareState = { text: '' };
    function shareData() {
        var url = window.location.origin + '/balance-play?id=' + encodeURIComponent(game.slug || game.id);
        return { title: game.title, text: shareState.text || ('"' + game.title + '" 밸런스 게임, 너는 뭘 고를래?'), url: url };
    }
    function feedback(msg) { say($('bal-share-feedback'), msg); }

    // ── 시작 ─────────────────────────────
    function start() {
        if (started) return;
        started = true;
        if (typeof registerPlay === 'function') registerPlay('balance', game.id);
        if (game.kind === 'budget' && window.BalanceBudget) { window.BalanceBudget.begin(); return; }   // 예산 조합 세트는 balance-budget.js 가 진행한다
        show('bal-intro', false);
        show('bal-stage', true);
        idx = 0;
        renderQuestion();
    }

    function fail(msg) {
        $('bal-title').textContent = msg;
        say($('bal-desc'), '');
        $('bal-start').hidden = true;
        $('bal-meta').hidden = true;
    }

    function init() {
        if (!gameKey) { fail('잘못된 접근입니다.'); return; }
        fetch(API_BASE_URL + '/api/balance-play?id=' + encodeURIComponent(gameKey))
            .then(function (r) {
                if (r.status === 404) throw new Error('missing');
                if (!r.ok) throw new Error('api');
                return r.json();
            })
            .then(function (data) {
                game = data.game;
                questions = (data.questions || []).filter(function (q) { return q && Array.isArray(q.options) && q.options.length >= 2; });
                if (!questions.length) { fail('아직 준비 중인 밸런스 게임이에요.'); return; }
                $('bal-title').textContent = game.title;
                say($('bal-desc'), (game.description || '').replace(/\[[A-Z_]+:[^\]]*\]/g, ' ').trim());
                if (game.kind === 'budget' && window.BalanceBudget) {
                    window.BalanceBudget.init(game, data.questions || []);
                    $('bal-qcount').textContent = '예산 조합 · ' + window.BalanceBudget.summary();
                } else {
                    $('bal-qcount').textContent = questions.length + '개 질문';
                }
                renderCredits(game.credits);
                if (game.play_count >= 10) { $('bal-plays').textContent = '▶ ' + game.play_count.toLocaleString() + '회'; $('bal-plays').hidden = false; }
                if (typeof updateSEOMeta === 'function') updateSEOMeta(game.title, game.description, game.thumbnail_url);
                $('bal-start').disabled = false;
            })
            .catch(function (e) { fail(e && e.message === 'missing' ? '존재하지 않거나 비공개된 밸런스 게임이에요.' : '불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.'); });
    }

    document.addEventListener('DOMContentLoaded', function () {
        $('bal-start').addEventListener('click', start);
        $('bal-confirm').addEventListener('click', submit);
        $('bal-next').addEventListener('click', next);
        $('bal-share').addEventListener('click', function () { QRShare.nativeShare(shareData(), feedback); });
        $('bal-copy').addEventListener('click', function () { QRShare.copyLink(shareData(), feedback); });
        $('bal-tweet').addEventListener('click', function () { QRShare.twitter(shareData()); });
        $('bal-again').addEventListener('click', function () { window.location.reload(); });

        document.addEventListener('keydown', function (e) {
            if (e.ctrlKey || e.metaKey || e.altKey) return;
            if (!$('bal-stage') || $('bal-stage').hidden) return;
            var nextBtn = $('bal-next');
            if (e.key === 'Enter') {
                if (!nextBtn.hidden) { e.preventDefault(); next(); }
                else if (!$('bal-confirm').hidden && !$('bal-confirm').disabled) { e.preventDefault(); submit(); }
                return;
            }
            var n = parseInt(e.key, 10);
            if (n >= 1 && n <= 9 && !busy && questions[idx] && questions[idx].options[n - 1]) toggle(questions[idx].options[n - 1].id);
        });
        init();
    });
})();
