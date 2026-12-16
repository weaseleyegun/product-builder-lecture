import test from 'node:test';
import assert from 'node:assert';
import { handleAdminRefStats, kstToday } from '../src/routes/admin_stats.js';
import { makeFake } from './helpers.js';

const ENV = { SUPABASE_URL: 'https://x.supabase.co', SUPABASE_ANON_KEY: 'anon', ADMIN_EMAIL: 'agent@quizrank.com' };
const NOW = new Date('2026-12-17T03:00:00Z');   // KST 2026-12-17 12:00

function run({ rows = [], anon = {}, token = 'tok', sliceRange = false } = {}) {
    const a = makeFake(anon);
    const d = makeFake({ rows: { play_events: rows }, sliceRange });
    const request = new Request('https://api.test/api/admin/stats/ref', { headers: token ? { Authorization: `Bearer ${token}` } : {} });
    return handleAdminRefStats(request, a.client, ENV, { makeClient: () => d.client, now: () => NOW }).then((res) => ({ res, db: d }));
}

test('kstToday uses Asia/Seoul date', () => {
    assert.strictEqual(kstToday(new Date('2026-12-16T16:00:00Z')), '2026-12-17');
    assert.strictEqual(kstToday(new Date('2026-12-16T14:59:00Z')), '2026-12-16');
});

test('ref stats needs admin', async () => {
    let r = await run({ token: null });
    assert.strictEqual(r.res.status, 401);
    r = await run({ anon: { user: { id: 'u', email: 'x@y.com' } } });
    assert.strictEqual(r.res.status, 403);
    assert.strictEqual(r.db.log.length, 0);
});

test('ref stats groups 7 and 28 days', async () => {
    const rows = [
        { ref: 'yt_a', day: '2026-12-17', session_hash: 's1' },
        { ref: 'yt_a', day: '2026-12-17', session_hash: 's1' },   // 같은 세션, 다른 콘텐츠
        { ref: 'yt_a', day: '2026-12-11', session_hash: 's2' },   // today-6: 7일 안
        { ref: 'yt_a', day: '2026-12-10', session_hash: 's2' },   // today-7: 7일 밖, 28일 안
        { ref: 'yt_a', day: '2026-11-20', session_hash: 's3' },   // today-27: 28일 안
        { ref: 'yt_a', day: '2026-11-19', session_hash: 's4' },   // today-28: 밖
        { ref: 'yt_b', day: '2026-12-16', session_hash: 's9' },
    ];
    const { res } = await run({ rows });
    assert.strictEqual(res.status, 200);
    const body = await res.json();
    assert(typeof body.generated_at === 'string');
    const a = body.rows.find((r) => r.ref === 'yt_a');
    assert.deepStrictEqual(a, { ref: 'yt_a', plays7: 3, sessions7: 2, plays28: 5, sessions28: 3 });
    assert.deepStrictEqual(body.rows.find((r) => r.ref === 'yt_b'), { ref: 'yt_b', plays7: 1, sessions7: 1, plays28: 1, sessions28: 1 });
});

test('null ref is reported as (none)', async () => {
    const { res } = await run({ rows: [{ ref: null, day: '2026-12-17', session_hash: 's1' }, { ref: null, day: '2026-12-16', session_hash: 's2' }] });
    const body = await res.json();
    assert.deepStrictEqual(body.rows, [{ ref: '(none)', plays7: 2, sessions7: 2, plays28: 2, sessions28: 2 }]);
});

test('paging order is total over the primary key', async () => {
    const { db } = await run({ rows: [{ ref: 'yt_a', day: '2026-12-17', session_hash: 's1' }] });
    const orders = db.log.filter((l) => l.startsWith('play_events.order:')).map((l) => l.split(':')[1]);
    assert.deepStrictEqual(orders, ['day', 'content_type', 'content_id', 'session_hash']);
});

test('ref stats reads across more than one page', async () => {
    const rows = Array.from({ length: 2500 }, (_, i) => ({ ref: 'yt_a', day: '2026-12-17', session_hash: 's' + i }));
    const { res, db } = await run({ rows, sliceRange: true });
    const body = await res.json();
    assert.deepStrictEqual(body.rows, [{ ref: 'yt_a', plays7: 2500, sessions7: 2500, plays28: 2500, sessions28: 2500 }]);
    assert.strictEqual(db.log.filter((l) => l.startsWith('play_events.range:')).length, 3);
});
