import test from 'node:test';
import assert from 'node:assert';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';

const SRC = readFileSync(new URL('../js/utils/config.js', import.meta.url), 'utf8');

// Runs config.js in a sandbox. Each call = one "page load".
function load({ search = '', store = {}, sessionThrows = false } = {}) {
    const calls = [];
    const sessionStorage = sessionThrows
        ? { getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); } }
        : { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
    const localStorage = { getItem: () => 'sess-1234567890', setItem() {} };
    const window = { location: { hostname: 'quiz-rank.com', search } };
    const ctx = vm.createContext({
        window, location: window.location, sessionStorage, localStorage, URLSearchParams,
        fetch: (url, opts) => { calls.push({ url, body: JSON.parse(opts.body) }); return Promise.resolve(); },
        JSON, console
    });
    vm.runInContext(SRC, ctx);
    return { ctx, calls, store };
}

test('ref from url is kept for the session', () => {
    const { ctx, store } = load({ search: '?id=1&ref=yt_a' });
    assert.strictEqual(vm.runInContext('getPlayRef()', ctx), 'yt_a');
    assert.strictEqual(store.qr_ref, 'yt_a');
});

test('later url without ref keeps the first ref', () => {
    const store = {};
    load({ search: '?ref=yt_a', store }).ctx;
    const { ctx } = load({ search: '?id=2', store });
    assert.strictEqual(vm.runInContext('getPlayRef()', ctx), 'yt_a');
    const second = load({ search: '?ref=cm_kpop', store });
    assert.strictEqual(vm.runInContext('getPlayRef()', second.ctx), 'yt_a');
});

test('invalid ref is ignored', () => {
    for (const bad of ['?ref=YT_A', '?ref=a', '?ref=' + 'a'.repeat(21), '?ref=%3Cscript%3E', '?ref=a-b', '?ref=']) {
        const { ctx, store } = load({ search: bad });
        assert.strictEqual(vm.runInContext('getPlayRef()', ctx), null, bad);
        assert.strictEqual('qr_ref' in store, false, bad);
    }
});

test('registerPlay sends ref when present', () => {
    const { ctx, calls } = load({ search: '?ref=yt_b' });
    vm.runInContext("registerPlay('quiz', 'abc')", ctx);
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0].body.ref, 'yt_b');
    assert.strictEqual(calls[0].body.id, 'abc');
});

test('registerPlay omits ref when absent', () => {
    const { ctx, calls } = load({ search: '' });
    vm.runInContext("registerPlay('quiz', 'abc')", ctx);
    assert.strictEqual(calls.length, 1);
    assert.strictEqual('ref' in calls[0].body, false);
});

test('sessionStorage throwing does not break registerPlay', () => {
    const { ctx, calls } = load({ search: '?ref=yt_a', sessionThrows: true });
    assert.doesNotThrow(() => vm.runInContext("registerPlay('quiz', 'abc')", ctx));
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0].body.ref, 'yt_a'); // falls back to this page's own ref
});
