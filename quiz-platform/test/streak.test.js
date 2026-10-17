import test from 'node:test';
import assert from 'node:assert';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);

function freshStreak(nowMs, store = {}) {
    globalThis.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
    const realNow = Date.now;
    Date.now = () => nowMs;
    delete require.cache[require.resolve('../js/utils/streak.js')];
    const S = require('../js/utils/streak.js');
    return { S, store, restore: () => { Date.now = realNow; } };
}
// 2026-10-17 12:00 KST = 2026-10-17 03:00 UTC
const DAY = 86400000;
const T = Date.UTC(2026, 9, 17, 3, 0, 0);

test('streak: first completion starts at 1 and is counted once per day', () => {
    const { S, restore } = freshStreak(T);
    try {
        assert.deepStrictEqual([S.status().doneToday, S.status().streak], [false, 0]);
        assert.strictEqual(S.complete().streak, 1);
        assert.strictEqual(S.complete().streak, 1);          // 같은 날 다시 호출해도 그대로
        assert.strictEqual(S.status().doneToday, true);
    } finally { restore(); }
});

test('streak: consecutive days add up, a skipped day resets', () => {
    const store = {};
    let ctx = freshStreak(T, store); ctx.S.complete(); ctx.restore();
    ctx = freshStreak(T + DAY, store);
    try { assert.strictEqual(ctx.S.status().streak, 1); assert.strictEqual(ctx.S.status().doneToday, false); assert.strictEqual(ctx.S.complete().streak, 2); } finally { ctx.restore(); }
    ctx = freshStreak(T + 3 * DAY, store);                      // 하루 건너뜀
    try { assert.strictEqual(ctx.S.status().streak, 0); assert.strictEqual(ctx.S.complete().streak, 1); } finally { ctx.restore(); }
});

test('streak: KST midnight boundary and broken storage are handled', () => {
    const lateUtc = Date.UTC(2026, 9, 17, 14, 59, 0);         // 23:59 KST (17일)
    const nextUtc = Date.UTC(2026, 9, 17, 15, 1, 0);          // 00:01 KST (18일)
    let ctx = freshStreak(lateUtc); const d1 = ctx.S._kstDate(0); ctx.restore();
    ctx = freshStreak(nextUtc); const d2 = ctx.S._kstDate(0); ctx.restore();
    assert.deepStrictEqual([d1, d2], ['2026-10-17', '2026-10-18']);
    globalThis.localStorage = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('blocked'); } };
    delete require.cache[require.resolve('../js/utils/streak.js')];
    const S = require('../js/utils/streak.js');
    assert.strictEqual(S.status().streak, 0);
    assert.doesNotThrow(() => S.complete());
});
