// balance-budget.js - 예산 조합 밸런스 게임
//   칸(행)마다 선택지를 하나씩 고르고, 합계가 정해진 예산 조건(정확히 / 이하)에 맞으면 '확정'할 수 있다.
//   확정하면 서버가 조건을 다시 검증해 저장하고, 칸마다 다른 사람들의 선택 비율 + 가장 많이 고른 조합 TOP 3 를 돌려준다.
//   balance.js 가 세트를 불러온 뒤 kind === 'budget' 이면 init(game, questions) → (시작 버튼) begin() 을 부른다.
(function () {
    var $ = function (id) { return document.getElementById(id); };
    var game = null, rows = [], rules = null;
    var picks = {};            // 행 번호 → 고른 선택지 id
    var locked = false, busy = false;
    var shareState = { text: '' };

    function say(el, text) { if (el) el.textContent = text || ''; }
    function safeUrl(u) { return typeof u === 'string' && /^https:\/\//i.test(u) ? u : ''; }
    function fmt(n) { return Number(n).toLocaleString('ko-KR') + rules.unit; }
    // 받침이 있으면 '을', 없으면 '를'
    function eul(word) {
        var c = String(word).charCodeAt(String(word).length - 1);
        return c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 !== 0 ? '을' : '를';
    }

    function optionOf(ri, id) {
        var list = rows[ri].options;
        for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
        return null;
    }
    function used() {
        var sum = 0;
        Object.keys(picks).forEach(function (ri) { var o = optionOf(Number(ri), picks[ri]); if (o) sum += o.cost; });
        return sum;
    }
    function pickedCount() { return Object.keys(picks).length; }

    // 지금 상태: { ok: 확정 가능, tone: 'ok'|'warn'|'over'|'', text }
    function status() {
        var u = used(), left = rules.budget - u, n = rows.length - pickedCount();
        if (rules.mode === 'max') {
            if (u > rules.budget) return { ok: false, tone: 'over', text: fmt(u - rules.budget) + ' 초과했어요. 예산 안으로 줄여 주세요.' };
            if (n > 0) return { ok: false, tone: '', text: '남은 예산 ' + fmt(left) + ' · 아직 고르지 않은 칸이 ' + n + '개 있어요.' };
            return { ok: true, tone: 'ok', text: '예산 안에 들어요! ' + (left ? '(' + fmt(left) + ' 남음) ' : '') + '이 조합으로 확정할 수 있어요.' };
        }
        if (u > rules.budget) return { ok: false, tone: 'over', text: fmt(u - rules.budget) + ' 초과했어요. 더 싼 칸으로 바꿔 보세요.' };
        if (n > 0) return { ok: false, tone: '', text: '남은 예산 ' + fmt(left) + ' · 아직 고르지 않은 칸이 ' + n + '개 있어요.' };
        if (left > 0) return { ok: false, tone: 'warn', text: fmt(left) + ' 남았어요. 예산을 전부 써야 해요 — 더 비싼 칸으로 바꿔 보세요.' };
        return { ok: true, tone: 'ok', text: '딱 맞아요! 🎉 이 조합으로 확정할 수 있어요.' };
    }

    // 합이 정확히 100이 되도록 (가장 큰 나머지 순으로 1씩 더한다)
    function percents(row, tally) {
        var total = (tally && tally.total) || 0, out = {};
        row.options.forEach(function (o) { out[o.id] = 0; });
        if (!total) return out;
        var counts = tally.counts || {};
        var parts = row.options.map(function (o) {
            var exact = ((counts[o.id] || 0) / total) * 100;
            return { id: o.id, floor: Math.floor(exact), rem: exact - Math.floor(exact) };
        });
        var left = 100 - parts.reduce(function (s, p) { return s + p.floor; }, 0);
        parts.slice().sort(function (a, b) { return b.rem - a.rem; }).forEach(function (p, i) { if (i < left) p.floor += 1; });
        parts.forEach(function (p) { out[p.id] = p.floor; });
        return out;
    }

    // ── 화면 ─────────────────────────────
    function cell(ri, o) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'bud-cell';
        b.dataset.row = String(ri);
        b.dataset.id = o.id;
        b.setAttribute('aria-pressed', 'false');
        b.setAttribute('aria-label', rows[ri].prompt + ': ' + o.label + ' (' + fmt(o.cost) + ')');

        var img = document.createElement('div');
        img.className = 'bud-img';
        var src = safeUrl(o.image_url);
        function asText() {
            b.classList.add('text');
            img.innerHTML = '';
            var t = document.createElement('span');
            t.className = 't';
            t.textContent = o.label;
            img.appendChild(t);
        }
        if (src) {
            var im = document.createElement('img');
            im.alt = o.label;
            im.loading = 'lazy';
            im.decoding = 'async';
            im.referrerPolicy = 'no-referrer';
            im.onerror = asText;
            im.src = src;
            img.appendChild(im);
        } else {
            asText();
        }
        b.appendChild(img);

        var check = document.createElement('span');
        check.className = 'bud-check';
        check.textContent = '✓';
        b.appendChild(check);

        var badges = document.createElement('div');
        badges.className = 'bud-badges';
        b.appendChild(badges);

        var res = document.createElement('div');
        res.className = 'bud-result';
        res.innerHTML = '<div class="bud-pct"><span class="n">0</span><small>%</small></div><div class="bud-meter-mini"><i></i></div>';
        img.appendChild(res);

        var label = document.createElement('div');
        label.className = 'bud-label';
        label.textContent = o.label;
        b.appendChild(label);

        b.addEventListener('click', function () { toggle(ri, o.id); });
        return b;
    }

    function render() {
        say($('bud-rule'), rules.mode === 'max'
            ? '예산 ' + fmt(rules.budget) + ' 이하로, 칸마다 하나씩 골라 최대한 알차게 맞추세요'
            : '주어진 ' + fmt(rules.budget) + eul(fmt(rules.budget)) + ' 전부 소진할 것 — 칸마다 하나씩 고르세요');
        say($('bud-budget'), fmt(rules.budget));
        var grid = $('bud-grid');
        grid.innerHTML = '';
        grid.style.setProperty('--cols', String(rules.tiers.length));
        grid.appendChild(document.createElement('div')).className = 'bud-corner';
        rules.tiers.forEach(function (t) {
            var h = document.createElement('div');
            h.className = 'bud-head';
            h.textContent = fmt(t);
            grid.appendChild(h);
        });
        rows.forEach(function (row, ri) {
            var name = document.createElement('div');
            name.className = 'bud-rowname';
            name.textContent = row.prompt;
            grid.appendChild(name);
            row.options.forEach(function (o) { grid.appendChild(cell(ri, o)); });
        });
    }

    function update() {
        Array.prototype.forEach.call($('bud-grid').querySelectorAll('.bud-cell'), function (el) {
            var on = picks[Number(el.dataset.row)] === el.dataset.id;
            el.classList.toggle('selected', on);
            el.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        var st = status(), u = used();
        say($('bud-used'), fmt(u));
        var fill = $('bud-bar-fill');
        fill.style.width = Math.min(100, rules.budget ? (u / rules.budget) * 100 : 0) + '%';
        $('bud-meter').className = 'bud-meter ' + st.tone;
        say($('bud-msg'), st.text);
        $('bud-confirm').disabled = !st.ok || busy || locked;
    }

    function toggle(ri, id) {
        if (locked || busy) return;
        if (picks[ri] === id) delete picks[ri];
        else picks[ri] = id;
        say($('bud-note'), '');
        update();
    }

    function reset() {
        if (locked || busy) return;
        picks = {};
        say($('bud-note'), '');
        update();
    }

    // ── 제출 · 결과 ─────────────────────────
    function submit() {
        var st = status();
        if (!st.ok || busy || locked) return;
        busy = true;
        $('bud-confirm').disabled = true;
        say($('bud-note'), '집계 중...');
        var body = {};
        rows.forEach(function (row, ri) { body[row.id] = picks[ri]; });
        fetch(API_BASE_URL + '/api/balance-build', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ game: game.id, session: getPlaySession(), picks: body })
        }).then(function (r) {
            if (r.status === 400) { var e = new Error('rule'); e.rule = true; throw e; }
            if (!r.ok) throw new Error('build ' + r.status);
            return r.json();
        }).then(function (result) {
            busy = false;
            reveal(result);
        }).catch(function (e) {
            busy = false;
            say($('bud-note'), e && e.rule ? '예산 조건에 맞지 않는 조합이라고 서버가 판단했어요. 다시 골라 주세요.' : '집계를 불러오지 못했어요. 잠시 뒤 다시 눌러 주세요.');
            update();
        });
    }

    // "1:a,2:c" → { 행 번호(position): 선택지 id }
    function parseCombo(combo) {
        var out = {};
        String(combo || '').split(',').forEach(function (part) {
            var i = part.indexOf(':');
            if (i > 0) out[part.slice(0, i)] = part.slice(i + 1);
        });
        return out;
    }

    function animateNumber(el, to) {
        if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) { el.textContent = String(to); return; }
        var start = performance.now(), dur = 700;
        function tick(now) {
            var p = Math.max(0, Math.min(1, (now - start) / dur));
            el.textContent = String(Math.round(to * (1 - Math.pow(1 - p, 3))));
            if (p < 1) requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
    }

    function reveal(result) {
        locked = true;
        var submitted = JSON.stringify(picks);
        // 같은 세션이 이미 제출했다면 서버는 첫 제출을 돌려준다 → 화면도 그 조합으로 맞춘다
        var mineByPos = parseCombo(result.mine);
        if (Object.keys(mineByPos).length === rows.length) {
            var fromServer = {};
            rows.forEach(function (row, ri) { if (optionOf(ri, mineByPos[String(row.position)])) fromServer[ri] = mineByPos[String(row.position)]; });
            if (Object.keys(fromServer).length === rows.length) picks = fromServer;
        }
        var changed = JSON.stringify(picks) !== submitted;

        var byQ = {};
        (result.results || []).forEach(function (t) { if (t && t.question_id) byQ[t.question_id] = t; });
        var pct = rows.map(function (row) { return percents(row, byQ[row.id]); });
        var tops = rows.map(function (row) {
            var counts = (byQ[row.id] && byQ[row.id].counts) || {}, max = 0, ids = [];
            row.options.forEach(function (o) { var n = counts[o.id] || 0; if (n > max) { max = n; ids = [o.id]; } else if (n === max && n > 0) ids.push(o.id); });
            return max > 0 ? ids : [];
        });

        update();
        var grid = $('bud-grid');
        grid.classList.add('revealed');
        Array.prototype.forEach.call(grid.querySelectorAll('.bud-cell'), function (el) {
            var ri = Number(el.dataset.row), id = el.dataset.id;
            el.disabled = true;
            var badges = el.querySelector('.bud-badges');
            badges.innerHTML = '';
            if (picks[ri] === id) { var m = document.createElement('span'); m.className = 'bud-badge mine'; m.textContent = '내 선택'; badges.appendChild(m); }
            if (tops[ri].indexOf(id) >= 0) { var t = document.createElement('span'); t.className = 'bud-badge top'; t.textContent = '👑 1위'; badges.appendChild(t); }
            el.classList.toggle('is-top', tops[ri].indexOf(id) >= 0);
            animateNumber(el.querySelector('.bud-pct .n'), pct[ri][id] || 0);
            var fill = el.querySelector('.bud-meter-mini i');
            requestAnimationFrame(function () { requestAnimationFrame(function () { fill.style.width = Math.max(pct[ri][id] || 0, 2) + '%'; }); });
        });
        $('bud-confirm').hidden = true;
        $('bud-reset').hidden = true;
        say($('bud-note'), changed ? '이전에 제출한 조합이 집계에 반영되어 있어요.' : '');

        renderSummary(result);
    }

    function comboLabels(combo) {
        var byPos = parseCombo(combo), parts = [];
        rows.forEach(function (row) {
            var id = byPos[String(row.position)];
            var o = row.options.filter(function (x) { return x.id === id; })[0];
            if (o) parts.push({ row: row.prompt, label: o.label, cost: o.cost });
        });
        return parts;
    }

    function renderSummary(result) {
        var box = $('bud-mine');
        box.innerHTML = '';
        var total = 0;
        var mineParts = [];
        rows.forEach(function (row, ri) {
            var o = optionOf(ri, picks[ri]);
            if (!o) return;
            total += o.cost;
            mineParts.push(row.prompt + ' ' + o.label);
            var line = document.createElement('div');
            line.className = 'bud-mine-row';
            var a = document.createElement('span'); a.className = 'r'; a.textContent = row.prompt;
            var b = document.createElement('span'); b.className = 'v'; b.textContent = o.label;
            var c = document.createElement('span'); c.className = 'c'; c.textContent = fmt(o.cost);
            line.appendChild(a); line.appendChild(b); line.appendChild(c);
            box.appendChild(line);
        });
        var sum = document.createElement('div');
        sum.className = 'bud-mine-sum';
        sum.textContent = '합계 ' + fmt(total) + ' / 예산 ' + fmt(rules.budget);
        box.appendChild(sum);

        var builds = Number(result.builds) || 0, same = Number(result.same) || 0;
        say($('bud-same'), same <= 1
            ? '지금까지 나만 고른 조합이에요. (전체 ' + builds.toLocaleString() + '명 중)'
            : '전체 ' + builds.toLocaleString() + '명 중 ' + same.toLocaleString() + '명(' + Math.round((same / builds) * 100) + '%)이 나와 같은 조합을 골랐어요.');

        var list = $('bud-top');
        list.innerHTML = '';
        var top = Array.isArray(result.top) ? result.top : [];
        top.forEach(function (t, i) {
            var li = document.createElement('li');
            if (t.combo === result.mine) li.className = 'is-mine';
            var rank = document.createElement('span'); rank.className = 'rank'; rank.textContent = String(i + 1);
            var chips = document.createElement('span'); chips.className = 'chips';
            comboLabels(t.combo).forEach(function (p) {
                var chip = document.createElement('span');
                chip.className = 'chip';
                var em = document.createElement('em'); em.textContent = p.row;
                chip.appendChild(em);
                chip.appendChild(document.createTextNode(p.label));
                chips.appendChild(chip);
            });
            var n = document.createElement('span'); n.className = 'n';
            n.textContent = Number(t.n).toLocaleString() + '명' + (builds ? ' (' + Math.round((t.n / builds) * 100) + '%)' : '') + (t.combo === result.mine ? ' · 내 조합' : '');
            li.appendChild(rank); li.appendChild(chips); li.appendChild(n);
            list.appendChild(li);
        });
        $('bud-top-wrap').hidden = top.length === 0;

        shareState.text = '"' + game.title + '" — 내 조합: ' + mineParts.join(' · ') + ' (' + fmt(total) + '). 너는 어떻게 골랐어?';
        $('bud-result').hidden = false;
        $('bud-result').scrollIntoView({ block: 'start', behavior: 'smooth' });
    }

    // ── 공유 ─────────────────────────────
    function shareData() {
        var url = window.location.origin + '/balance-play?id=' + encodeURIComponent(game.slug || game.id);
        return { title: game.title, text: shareState.text || ('"' + game.title + '" 밸런스 게임, 너는 어떻게 고를래?'), url: url };
    }
    function feedback(msg) { say($('bud-share-feedback'), msg); }

    var wired = false;
    function wire() {
        if (wired) return;
        wired = true;
        $('bud-confirm').addEventListener('click', submit);
        $('bud-reset').addEventListener('click', reset);
        $('bud-share').addEventListener('click', function () { QRShare.nativeShare(shareData(), feedback); });
        $('bud-copy').addEventListener('click', function () { QRShare.copyLink(shareData(), feedback); });
        $('bud-tweet').addEventListener('click', function () { QRShare.twitter(shareData()); });
        $('bud-again').addEventListener('click', function () { window.location.reload(); });
    }

    window.BalanceBudget = {
        // 세트를 불러온 뒤 한 번: 규칙과 행을 저장한다(화면은 시작 버튼 후에 그린다)
        init: function (g, questions) {
            game = g;
            rules = g.rules || {};
            rows = (questions || []).map(function (q) {
                return { id: q.id, position: q.position, prompt: q.prompt, options: (q.options || []).slice().sort(function (a, b) { return a.cost - b.cost; }) };
            });
            rules.tiers = Array.isArray(rules.tiers) && rules.tiers.length ? rules.tiers : (rows[0] ? rows[0].options.map(function (o) { return o.cost; }) : []);
            wire();
        },
        summary: function () { return fmt(rules.budget) + (rules.mode === 'max' ? ' 이하' : ' 정확히') + ' · ' + rows.length + '칸'; },
        begin: function () {
            var intro = $('bal-intro');
            if (intro) intro.hidden = true;
            $('bud-stage').hidden = false;
            picks = {};
            locked = false;
            render();
            update();
            $('bud-stage').scrollIntoView({ block: 'start', behavior: 'smooth' });
        }
    };
})();
