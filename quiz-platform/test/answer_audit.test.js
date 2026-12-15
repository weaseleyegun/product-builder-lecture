import test from 'node:test';
import assert from 'node:assert';
import { classify, isStale } from '../scripts/lib/answer_audit.mjs';

const ok = (title, author) => ({ ok: true, title, author, fetched_at: '2026-12-15T00:00:00Z' });
test('classify: matching video is ok', () => assert.strictEqual(classify('IU - Blueming', ok('IU(아이유) _ Blueming MV', '이지금 [IU Official]')).status, 'ok'));
test('classify: wrong artist is a mismatch', () => assert.deepStrictEqual(classify('단다단 OP - Bling-Bang-Bang-Born', ok('Creepy Nuts - Bling-Bang-Bang-Born', 'Creepy Nuts')), { status: 'mismatch', why: '가수 불일치' }));
test('classify: removed video is dead', () => assert.strictEqual(classify('IU - Blueming', { ok: false, status: 404 }).status, 'dead'));
test('classify: rate limit or network error is skipped, not dead', () => {
    for (const status of [0, 429, 500]) assert.strictEqual(classify('IU - Blueming', { ok: false, status }).status, 'skip');
});
test('classify: answer without " - " cannot be checked', () => assert.deepStrictEqual(classify('Blueming', ok('x', 'y')), { status: 'ok', why: 'unparsed' }));
test('classify: title containing " - " splits on the first one', () => assert.strictEqual(classify('A - B - C', ok('A - B - C (Official)', 'A')).status, 'ok'));
test('isStale: missing fetched_at or older than 30 days', () => {
    const now = new Date('2026-12-15T00:00:00Z');
    assert.strictEqual(isStale({ ok: true, title: 't' }, now), true);
    assert.strictEqual(isStale(ok('t', 'a'), now), false);
    assert.strictEqual(isStale({ ...ok('t', 'a'), fetched_at: '2026-11-10T00:00:00Z' }, now), true);
    assert.strictEqual(isStale(undefined, now), true);
});
