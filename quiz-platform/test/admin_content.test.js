import test from 'node:test';
import assert from 'node:assert';
import { handleAdminContent } from '../src/routes/admin_content.js';
import { makeFake } from './helpers.js';

const ENV = { SUPABASE_URL: 'https://x.supabase.co', SUPABASE_ANON_KEY: 'anon', ADMIN_EMAIL: 'agent@quizrank.com' };
const QID = '11111111-1111-1111-1111-111111111111';
const quizRow = (status = 'published') => ({ id: QID, title: '노래 퀴즈', status, hidden_reason: null });
const qRows = [
    { id: 'q1', quiz_id: QID, video_id: 'abc', start_time: 5, end_time: 20, answer: '곡1', options: [{ id: 'A', text: '곡1', isCorrect: true }] },
    { id: 'q2', quiz_id: QID, video_id: 'def', start_time: 7, end_time: 22, answer: '곡2', options: [] },
    { id: 'q3', quiz_id: 'other', video_id: 'x', start_time: 0, end_time: 1, answer: 'z', options: [] },
];

function run(method, path, body, { anon = {}, db = {}, token = 'tok' } = {}) {
    const a = makeFake(anon);
    const d = makeFake(db);
    const request = new Request('https://api.test' + path, {
        method,
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: body === undefined ? undefined : JSON.stringify(body),
    });
    return handleAdminContent(request, a.client, ENV, path, { makeClient: () => d.client }).then((res) => ({ res, db: d }));
}
const rows = (status) => ({ quizzes: [quizRow(status)], quiz_questions: qRows });

test('get returns status and questions for admin', async () => {
    const { res } = await run('GET', `/api/admin/content/quiz/${QID}`, undefined, { db: { rows: rows() } });
    assert.strictEqual(res.status, 200);
    const j = await res.json();
    assert.strictEqual(j.id, QID); assert.strictEqual(j.status, 'published'); assert.strictEqual(j.hidden_reason, null);
    assert.strictEqual(j.questions.length, 2);
    assert.deepStrictEqual(Object.keys(j.questions[0]).sort(), ['answer', 'end_time', 'id', 'options', 'start_time', 'video_id']);
});

test('get is 404 for unknown id', async () => {
    const { res } = await run('GET', `/api/admin/content/quiz/${QID}`, undefined, { db: { rows: { quizzes: [], quiz_questions: [] } } });
    assert.strictEqual(res.status, 404);
});

test('non-admin gets 403 on both routes, missing token gets 401', async () => {
    const anon = { user: { id: 'u', email: 'x@else.com' } };
    let r = await run('GET', `/api/admin/content/quiz/${QID}`, undefined, { anon, db: { rows: rows() } });
    assert.strictEqual(r.res.status, 403);
    r = await run('POST', `/api/admin/content/quiz/${QID}/unpublish`, { reason: 'r' }, { anon, db: { rows: rows() } });
    assert.strictEqual(r.res.status, 403);
    assert.strictEqual(r.db.updates.length, 0);
    r = await run('GET', `/api/admin/content/quiz/${QID}`, undefined, { token: null });
    assert.strictEqual(r.res.status, 401);
    r = await run('POST', `/api/admin/content/quiz/${QID}/unpublish`, { reason: 'r' }, { token: null });
    assert.strictEqual(r.res.status, 401);
});

test('unpublish sets hidden with reason', async () => {
    const { res, db } = await run('POST', `/api/admin/content/quiz/${QID}/unpublish`, { reason: 'bad video' }, { db: { rows: rows() } });
    assert.strictEqual(res.status, 200);
    assert.deepStrictEqual(await res.json(), { id: QID, status: 'hidden' });
    assert.deepStrictEqual(db.updates[0], { table: 'quizzes', payload: { status: 'hidden', hidden_reason: 'p5:bad video' } });
});

test('unpublish on a draft or hidden quiz is 409', async () => {
    for (const s of ['draft', 'hidden']) {
        const { res, db } = await run('POST', `/api/admin/content/quiz/${QID}/unpublish`, { reason: 'r' }, { db: { rows: rows(s) } });
        assert.strictEqual(res.status, 409);
        assert.strictEqual(db.updates.length, 0);
    }
});

test('unpublish validates reason and id', async () => {
    let r = await run('POST', `/api/admin/content/quiz/${QID}/unpublish`, {}, { db: { rows: rows() } });
    assert.strictEqual(r.res.status, 400);
    r = await run('GET', '/api/admin/content/quiz/not-a-uuid', undefined, { db: { rows: rows() } });
    assert.strictEqual(r.res.status, 400);
});

test('unpublish truncates a long reason to 200 chars and keeps the p5: prefix', async () => {
    const { res, db } = await run('POST', `/api/admin/content/quiz/${QID}/unpublish`, { reason: '가'.repeat(500) }, { db: { rows: rows() } });
    assert.strictEqual(res.status, 200);
    const hr = db.updates[0].payload.hidden_reason;
    assert.ok(hr.startsWith('p5:')); assert.ok(hr.length <= 200);
});

test('get orders questions by created_at then id', async () => {
    const { db } = await run('GET', `/api/admin/content/quiz/${QID}`, undefined, { db: { rows: rows() } });
    const ords = db.log.filter((l) => l.startsWith('quiz_questions.order:'));
    assert.deepStrictEqual(ords, ['quiz_questions.order:created_at', 'quiz_questions.order:id']);
});
