// mp_harness.js - 멀티플레이 테스트용 '가짜 브라우저 + 가짜 Supabase Realtime'.
//
// 실제 quiz-play.html 의 구조와 스크립트(js/multiplayer.js, js/quiz.js …)를 Node 의 vm 안에서 그대로 실행한다.
//   - FakeDom       : quiz-play.html 을 읽어 만든 최소 DOM(자리 표시 요소·인라인 onclick 실행·클래스/속성 선택자·이벤트 버블링)
//   - FakeRealtime  : Supabase Realtime 의 채널 / presence / broadcast(self 옵션) 를 흉내 내는 메모리 서버. 여러 '브라우저'가 같은 서버에 붙는다.
//   - 가짜 타이머   : setTimeout 을 직접 진행시킨다(page.timers.advance(ms)).
// 쓰는 법은 test/multiplayer.*.test.js 참고.
import vm from 'node:vm';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');

// 페이지 스크립트의 async 함수가 던진 처리되지 않은 예외(unhandled rejection)를 모아 둔다 — 테스트가 'throw 가 없었다'를 확인할 수 있게.
export const unhandled = [];
process.on('unhandledRejection', (e) => { unhandled.push(e); });
export function takeUnhandled() { return unhandled.splice(0, unhandled.length); }
const read = (f) => readFileSync(join(root, f), 'utf8');

// ── 최소 DOM ────────────────────────────────────────────────────────────────────────────────
const VOID = new Set(['meta', 'link', 'br', 'hr', 'img', 'input', 'source', 'area', 'base', 'col', 'embed', 'wbr']);

class ClassList {
    constructor() { this.set = new Set(); }
    add(...c) { c.forEach((x) => x && this.set.add(x)); }
    remove(...c) { c.forEach((x) => this.set.delete(x)); }
    contains(c) { return this.set.has(c); }
    toggle(c, force) { const on = force === undefined ? !this.set.has(c) : !!force; if (on) this.set.add(c); else this.set.delete(c); return on; }
}

function parseCompound(s) {
    const c = { tag: null, id: null, classes: [], attrs: [] };
    const re = /^([a-zA-Z][\w-]*)|#([\w-]+)|\.([\w-]+)|\[([\w-]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]*)))?\]/g;
    let m;
    while ((m = re.exec(s))) {
        if (m[1]) c.tag = m[1].toUpperCase();
        else if (m[2]) c.id = m[2];
        else if (m[3]) c.classes.push(m[3]);
        else if (m[4]) c.attrs.push([m[4], m[5] ?? m[6] ?? m[7] ?? null]);
    }
    return c;
}
function matchCompound(el, c) {
    if (c.tag && el.tagName !== c.tag) return false;
    if (c.id && el.id !== c.id) return false;
    if (!c.classes.every((k) => el.classList.contains(k))) return false;
    return c.attrs.every(([k, v]) => el.hasAttribute(k) && (v === null || el.getAttribute(k) === v));
}
function matchesSelector(el, selector) {
    return selector.split(',').some((part) => {
        const parts = part.trim().split(/\s+/).map(parseCompound);
        if (!matchCompound(el, parts[parts.length - 1])) return false;
        let node = el.parentNode, i = parts.length - 2;
        while (i >= 0 && node) { if (node.tagName && matchCompound(node, parts[i])) i--; node = node.parentNode; }
        return i < 0;
    });
}

class El {
    constructor(doc, tag) {
        this.ownerDocument = doc;
        this.tagName = String(tag).toUpperCase();
        this.children = [];
        this.parentNode = null;
        this.attrs = {};
        this.classList = new ClassList();
        this._style = {};
        this._text = '';
        this._html = '';
        this.listeners = {};
        this.onclick = null;
        this.disabled = false;
        this.value = '';
        this.hidden = false;
        this.title = '';
        this.offsetWidth = 0;
        this.dataset = {};
        this.nodeType = 1;
    }
    get id() { return this.attrs.id || ''; }
    set id(v) { this.attrs.id = String(v); }
    get className() { return [...this.classList.set].join(' '); }
    set className(v) { this.classList = new ClassList(); String(v).split(/\s+/).filter(Boolean).forEach((c) => this.classList.add(c)); }
    get style() { return this._style; }
    set style(v) { this._applyCss(v); }
    // 'display: none; background-color: red' → { display: 'none', backgroundColor: 'red', cssText }
    _applyCss(text) {
        this._style.cssText = String(text);
        for (const decl of String(text).split(';')) {
            const i = decl.indexOf(':');
            if (i < 0) continue;
            const key = decl.slice(0, i).trim().replace(/-([a-z])/g, (_m, c) => c.toUpperCase());
            if (key) this._style[key] = decl.slice(i + 1).trim();
        }
    }
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(''); }
    set textContent(v) { this.children.forEach((c) => { c.parentNode = null; }); this.children = []; this._text = String(v); }
    get innerText() { return this.textContent; }
    set innerText(v) { this.textContent = v; }
    get innerHTML() { return this._html; }
    set innerHTML(v) {
        this.children.forEach((c) => { c.parentNode = null; });
        this.children = []; this._text = ''; this._html = String(v);
        parseInto(this.ownerDocument, this, String(v));
    }
    get firstChild() { return this.children[0] || null; }
    get nextSibling() { if (!this.parentNode) return null; const s = this.parentNode.children; return s[s.indexOf(this) + 1] || null; }
    get offsetParent() { return this.parentNode; }
    setAttribute(k, v) { if (k === 'class') this.className = v; else if (k === 'style') this._applyCss(v); else this.attrs[k] = String(v); }
    getAttribute(k) { if (k === 'class') return this.className; return k in this.attrs ? this.attrs[k] : null; }
    hasAttribute(k) { return k === 'class' ? this.classList.set.size > 0 : k in this.attrs; }
    removeAttribute(k) { delete this.attrs[k]; }
    appendChild(n) { return this.insertBefore(n, null); }
    insertBefore(n, ref) {
        if (n.parentNode) n.parentNode.removeChild(n);
        const i = ref ? this.children.indexOf(ref) : -1;
        if (i < 0) this.children.push(n); else this.children.splice(i, 0, n);
        n.parentNode = this;
        return n;
    }
    removeChild(n) { const i = this.children.indexOf(n); if (i >= 0) { this.children.splice(i, 1); n.parentNode = null; } return n; }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    contains(n) { for (let x = n; x; x = x.parentNode) if (x === this) return true; return false; }
    matches(sel) { return matchesSelector(this, sel); }
    querySelectorAll(sel) { const out = []; (function walk(n) { for (const c of n.children) { if (matchesSelector(c, sel)) out.push(c); walk(c); } })(this); return out; }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
    removeEventListener(type, fn) { this.listeners[type] = (this.listeners[type] || []).filter((f) => f !== fn); }
    dispatchEvent(evt) {
        evt.target = evt.target || this;
        evt.preventDefault = evt.preventDefault || function () { this.defaultPrevented = true; };
        for (let n = this; n; n = n.parentNode || (n === this.ownerDocument.documentElement ? this.ownerDocument : null)) {
            if (n !== this && n.nodeType === 9) { /* document */ }
            const own = n['on' + evt.type];
            if (typeof own === 'function') own.call(n, evt);
            (n.listeners && n.listeners[evt.type] || []).slice().forEach((f) => f.call(n, evt));
            if (n.nodeType === 9) break;
        }
        return true;
    }
    click() {
        if (this.disabled) return;
        const evt = { type: 'click', target: this };
        const inline = this.attrs.onclick;
        if (inline && !this.onclick) this.ownerDocument._run(inline);
        this.dispatchEvent(evt);
    }
    // 사용자 입력(키): 글자 입력 → keydown
    pressKey(key, extra = {}) { const evt = { type: 'keydown', key, keyCode: key === 'Enter' ? 13 : 0, isComposing: false, ...extra }; this.dispatchEvent(evt); return evt; }
    focus() { this.ownerDocument.activeElement = this; }
    blur() {}
    select() {}
    scrollIntoView() {}
    getBoundingClientRect() { return { top: 0, left: 0, right: 0, bottom: 0, width: 0, height: 0 }; }
}

function parseInto(doc, parent, html) {
    const re = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-zA-Z][\w-]*)\s*>|<([a-zA-Z][\w-]*)((?:[^>"']|"[^"]*"|'[^']*')*?)(\/?)>|([^<]+)|</gi;
    const stack = [parent];
    let m;
    while ((m = re.exec(html))) {
        if (m[1]) {
            const tag = m[1].toUpperCase();
            for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag) { stack.length = i; break; }
        } else if (m[2]) {
            const tag = m[2].toLowerCase();
            const el = doc.createElement(tag);
            const attrRe = /([\w:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
            let a;
            while ((a = attrRe.exec(m[3]))) el.setAttribute(a[1], a[2] ?? a[3] ?? a[4] ?? '');
            const top = stack[stack.length - 1];
            el.parentNode = top; top.children.push(el);
            if (tag === 'script' || tag === 'style') {
                const end = html.toLowerCase().indexOf('</' + tag, re.lastIndex);
                el._rawText = end >= 0 ? html.slice(re.lastIndex, end) : '';
                re.lastIndex = end >= 0 ? html.indexOf('>', end) + 1 : html.length;
                continue;
            }
            if (!VOID.has(tag) && !m[4]) stack.push(el);
        } else if (m[5] && m[5].trim()) {
            stack[stack.length - 1]._text += m[5].replace(/\s+/g, ' ');
        }
    }
}

class FakeDocument {
    constructor(runInPage) {
        this.nodeType = 9;
        this._run = runInPage;
        this.listeners = {};
        this.activeElement = null;
        this.documentElement = new El(this, 'html');
        this.head = new El(this, 'head');
        this.body = new El(this, 'body');
        this.documentElement.appendChild(this.head);
        this.documentElement.appendChild(this.body);
        this.title = '';
        this.readyState = 'loading';
    }
    createElement(tag) { return new El(this, tag); }
    getElementById(id) {
        let found = null;
        (function walk(n) { for (const c of n.children) { if (!found && c.id === id) found = c; if (!found) walk(c); } })(this.documentElement);
        return found;
    }
    querySelectorAll(sel) { return this.documentElement.querySelectorAll(sel); }
    querySelector(sel) { return this.documentElement.querySelector(sel); }
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
    removeEventListener() {}
    fire(type, evt = {}) { (this.listeners[type] || []).slice().forEach((f) => f.call(this, { type, ...evt })); }
    execCommand() { return true; }
}

// ── 가짜 타이머 ─────────────────────────────────────────────────────────────────────────────
export class FakeTimers {
    constructor() { this.now = 0; this.seq = 0; this.q = new Map(); }
    setTimeout = (fn, ms = 0, ...args) => { const id = ++this.seq; this.q.set(id, { at: this.now + Math.max(0, +ms || 0), fn, args }); return id; };
    clearTimeout = (id) => { this.q.delete(id); };
    setInterval = (fn, ms = 0, ...args) => { const id = ++this.seq; const step = Math.max(1, +ms || 1); const tick = () => { fn(...args); if (this.q.has(id)) this.q.get(id).at = this.now + step; }; this.q.set(id, { at: this.now + step, fn: tick, args: [], repeat: true }); return id; };
    advance(ms) {
        const target = this.now + ms;
        for (;;) {
            let best = null;
            for (const [id, t] of this.q) if (t.at <= target && (!best || t.at < best[1].at)) best = [id, t];
            if (!best) break;
            const [id, t] = best;
            this.now = Math.max(this.now, t.at);
            if (!t.repeat) this.q.delete(id);
            t.fn(...t.args);
        }
        this.now = target;
    }
    get pending() { return this.q.size; }
}

// ── 가짜 Supabase Realtime ─────────────────────────────────────────────────────────────────
class FakeChannel {
    constructor(server, page, topic, config) {
        this.server = server; this.page = page; this.topic = topic; this.config = (config && config.config) || {};
        this.key = (this.config.presence && this.config.presence.key) || 'anon_' + Math.random().toString(36).slice(2, 8);
        this.handlers = []; this.joined = false; this.state = null;
    }
    on(type, filter, cb) { this.handlers.push({ type, event: filter && filter.event, cb }); return this; }
    subscribe(cb) {
        this.server._later(() => { this.server._join(this); if (cb) cb('SUBSCRIBED'); });
        return this;
    }
    track(state) {
        if (!this.joined) return Promise.resolve('error');
        this.state = JSON.parse(JSON.stringify(state));
        this.server._later(() => this.server._presence(this.topic));
        return Promise.resolve('ok');
    }
    untrack() { this.state = null; this.server._later(() => this.server._presence(this.topic)); return Promise.resolve('ok'); }
    presenceState() {
        const out = {};
        for (const ch of this.server._room(this.topic)) if (ch.state) out[ch.key] = [ch.state];
        return out;
    }
    send(msg) {
        if (!this.joined) return Promise.resolve('error');
        const wire = JSON.parse(JSON.stringify({ type: 'broadcast', event: msg.event, payload: msg.payload }));
        this.server.sent.push({ topic: this.topic, from: this.key, event: wire.event, payload: wire.payload, size: JSON.stringify(wire).length });
        if (this.server.dropEvents.has(wire.event)) return Promise.resolve('ok');
        for (const ch of [...this.server._room(this.topic)]) {
            if (ch === this && !this.config.broadcast?.self) continue;
            this.server._later(() => ch._deliver(JSON.parse(JSON.stringify(wire))));
        }
        return Promise.resolve('ok');
    }
    unsubscribe() { this.server._leave(this); return Promise.resolve('ok'); }
    _deliver(wire) {
        for (const h of this.handlers) {
            if (h.type !== 'broadcast' || h.event !== wire.event) continue;
            try { h.cb(wire); } catch (e) { this.server.errors.push({ topic: this.topic, event: wire.event, error: e }); }
        }
    }
}

export class FakeRealtime {
    constructor() { this.rooms = new Map(); this.pending = 0; this.sent = []; this.errors = []; this.dropEvents = new Set(); }
    _room(topic) { if (!this.rooms.has(topic)) this.rooms.set(topic, new Set()); return this.rooms.get(topic); }
    _later(fn) { this.pending++; setImmediate(() => { try { fn(); } catch (e) { this.errors.push({ error: e }); } finally { this.pending--; } }); }
    _join(ch) { this._room(ch.topic).add(ch); ch.joined = true; this._presence(ch.topic); }
    _leave(ch) { if (!ch.joined) return; this._room(ch.topic).delete(ch); ch.joined = false; ch.state = null; this._presence(ch.topic); }
    _presence(topic) {
        for (const ch of [...this._room(topic)]) {
            for (const h of ch.handlers) {
                if (h.type !== 'presence' || h.event !== 'sync') continue;
                this._later(() => { try { h.cb(); } catch (e) { this.errors.push({ topic, event: 'presence', error: e }); } });
            }
        }
    }
    clientFor(page) {
        const server = this;
        return {
            channel(topic, config) { const ch = new FakeChannel(server, page, topic, config); page.channels.push(ch); return ch; },
            removeChannel(ch) { server._leave(ch); },
        };
    }
    // 브라우저 탭이 닫힌 것처럼 그 페이지의 모든 채널에서 빠진다
    disconnect(page) { for (const ch of page.channels) this._leave(ch); }
    async idle() {
        for (let i = 0; i < 2000; i++) {
            await new Promise((r) => setImmediate(r));
            if (!this.pending) { await new Promise((r) => setImmediate(r)); if (!this.pending) return; }
        }
        throw new Error('realtime did not become idle');
    }
    broadcasts(event) { return this.sent.filter((m) => !event || m.event === event); }
}

// ── 가짜 YouTube 플레이어(영상 문제용) ──────────────────────────────────────────────────────
export function makeFakeYT(log) {
    class Player {
        constructor(id, opts) { this.id = id; this.opts = opts; log.push(['create', opts.videoId]); Player.last = this; }
        loadVideoById(o) { log.push(['load', o.videoId]); }
        stopVideo() { log.push(['stop']); }
        playVideo() { log.push(['play']); }
        pauseVideo() { log.push(['pause']); }
        seekTo() { log.push(['seek']); }
    }
    return { Player, PlayerState: { PLAYING: 1, PAUSED: 2, ENDED: 0 } };
}

// ── 테스트용 퀴즈 데이터(/api/quiz-play 응답 모양) ──────────────────────────────────────────
// kind: 'text' = 질문 문장 + 4지선다(미디어 없음), 'video' = YouTube 영상 문제
export function makeQuiz(n = 5, { kind = 'text', id = '11111111-1111-4111-8111-111111111111', title = '멀티플레이 테스트 퀴즈' } = {}) {
    const questions = [];
    for (let i = 0; i < n; i++) {
        const answer = kind === 'video' ? `가수${i} - 정답곡${i}` : `정답${i}`;
        const opts = [0, 1, 2, 3].map((k) => ({ id: 'ABCD'[k], text: k === i % 4 ? answer : (kind === 'video' ? `가수${i}${k} - 오답곡${i}${k}` : `오답${i}-${k}`), isCorrect: k === i % 4 }));
        questions.push({
            id: `q${i}`, video_id: kind === 'video' ? `vid${String(i).padStart(8, '0')}` : null, start_time: 10, end_time: 20,
            question_text: kind === 'video' ? null : `질문 ${i}번은 무엇일까요?`, answer, options: opts,
            explanation: `해설 ${i}`, reveal: null,
        });
    }
    return { quiz: { id, title, description: '테스트용', thumbnail_url: null, reveal_mode: null }, questions };
}

// ── 페이지 ─────────────────────────────────────────────────────────────────────────────────
const DEFAULT_SCRIPTS = ['js/utils/config.js', 'js/utils/seo.js', 'js/multiplayer.js', 'js/utils/reveal.js', 'js/utils/streak.js', 'js/utils/share.js', 'js/utils/answer-match.js', 'js/quiz.js'];

/**
 * 가짜 브라우저 한 개(= 플레이어 한 명)를 열어 quiz-play.html 과 스크립트를 실행한다.
 * 옵션: server(FakeRealtime), search('?id=…&room=…'), quiz(makeQuiz), nickname, scripts(js 파일 목록; 기본은 실제 페이지와 같은 순서),
 *       stubs(스크립트 실행 전에 심는 전역: 단위 테스트에서 quiz.js 대신 쓰는 가짜 함수), withYT(true면 가짜 YouTube), config(응답을 바꿈), fetchFail(true면 /api/config 실패)
 */
export async function openPage({ server, search = '?id=11111111-1111-4111-8111-111111111111', quiz = makeQuiz(5), nickname, scripts = DEFAULT_SCRIPTS, stubs = {}, withYT = false, config, fetchFail = false } = {}) {
    const page = { server, channels: [], alerts: [], logs: [], errors: [], fetchLog: [], clipboard: [], ytLog: [], loadErrors: [], timers: new FakeTimers() };
    const location = { search, pathname: '/quiz-play', hostname: 'quiz-rank.test', origin: 'https://quiz-rank.test', get href() { return this.origin + this.pathname + this.search; } };
    const history = { replaceState(_s, _t, url) { const q = String(url).split('?')[1]; location.search = q ? '?' + q : ''; } };
    let ctx;
    const runInPage = (code) => vm.runInContext(String(code), ctx);
    const document = new FakeDocument(runInPage);
    page.document = document;
    parseInto(document, document.body, read('quiz-play.html').replace(/^[\s\S]*?<body[^>]*>/i, '').replace(/<\/body>[\s\S]*$/i, ''));

    const cfg = config || { SUPABASE_URL: 'https://example.supabase.co', SUPABASE_ANON_KEY: 'anon-key-for-tests' };
    const fetchImpl = async (url) => {
        const u = String(url);
        page.fetchLog.push(u);
        const path = u.replace(/^https?:\/\/[^/]+/, '');
        const respond = (body, ok = true, status = 200) => ({ ok, status, json: async () => body, text: async () => JSON.stringify(body) });
        if (path.startsWith('/api/config')) { if (fetchFail) throw new Error('network down'); return respond(cfg); }
        if (path.startsWith('/api/quiz-play')) return respond(quiz);
        return respond({});
    };
    const sandbox = {
        console: { log() {}, info() {}, debug() {}, warn(...a) { page.logs.push(['warn', a.join(' ')]); }, error(...a) { page.errors.push(a.map(String).join(' ')); } },
        setTimeout: page.timers.setTimeout, clearTimeout: page.timers.clearTimeout, setInterval: page.timers.setInterval, clearInterval: page.timers.clearTimeout,
        requestAnimationFrame: (fn) => page.timers.setTimeout(fn, 16),
        URLSearchParams, URL, fetch: fetchImpl,
        alert: (m) => { page.alerts.push(String(m)); }, confirm: () => true, prompt: () => null,
        navigator: { userAgent: 'node-test', clipboard: { writeText: (t) => { page.clipboard.push(t); return Promise.resolve(); } } },
        localStorage: { _s: {}, getItem(k) { return k in this._s ? this._s[k] : null; }, setItem(k, v) { this._s[k] = String(v); } },
        document, location, history,
        matchMedia: () => ({ matches: false, addEventListener() {} }), getComputedStyle: () => ({}),
        addEventListener() {}, removeEventListener() {}, innerWidth: 1280, innerHeight: 800,
        supabase: { createClient: (url, key) => { page.supabaseArgs = [url, key]; return server.clientFor(page); } },
        Image: class {},
    };
    sandbox.window = sandbox; sandbox.self = sandbox;
    if (withYT) sandbox.YT = makeFakeYT(page.ytLog);
    Object.assign(sandbox, stubs);
    ctx = vm.createContext(sandbox);
    page.ctx = ctx;
    page.sandbox = sandbox;

    // 닉네임 입력칸에 미리 써 둔 값(사용자가 직접 입력한 경우)
    if (nickname !== undefined) document.getElementById('multi-nickname').value = nickname;

    for (const f of scripts) {
        try { vm.runInContext(read(f), ctx, { filename: f }); } catch (e) { page.loadErrors.push(`${f}: ${e && e.message}`); }
    }
    for (const el of document.querySelectorAll('script')) {
        if (el._rawText && !el.attrs.src) { try { vm.runInContext(el._rawText, ctx, { filename: 'quiz-play.html(inline)' }); } catch (e) { page.loadErrors.push('inline: ' + e.message); } }
    }
    document.readyState = 'interactive';
    document.fire('DOMContentLoaded');

    // 도우미
    page.$ = (id) => document.getElementById(id);
    page.get = (expr) => runInPage(expr);
    page.run = (code) => runInPage(code);
    page.click = (idOrEl) => { const el = typeof idOrEl === 'string' ? document.getElementById(idOrEl) : idOrEl; if (!el) throw new Error('요소 없음: ' + idOrEl); el.click(); };
    // 보이는가: 자기 자신과 조상 어느 것도 display:none 이 아니다
    page.visible = (idOrEl) => { let el = typeof idOrEl === 'string' ? document.getElementById(idOrEl) : idOrEl; if (!el) return false; for (; el && el.style; el = el.parentNode) if (el.style.display === 'none') return false; return true; };
    page.settle = async () => { await server.idle(); };
    page.options = () => document.querySelectorAll('.btn-option');
    page.correctOption = () => { const q = runInPage('activeQuizData[currentQuestionIndex]'); const i = q.options.findIndex((o) => o.isCorrect); return page.options()[i]; };
    page.wrongOption = () => { const q = runInPage('activeQuizData[currentQuestionIndex]'); const i = q.options.findIndex((o) => !o.isCorrect); return page.options()[i]; };
    page.close = () => server.disconnect(page);
    await server.idle();
    return page;
}
