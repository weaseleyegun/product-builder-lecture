import { test } from 'node:test';
import assert from 'node:assert/strict';
import { classifyQuestion, toPoolQ, readPool, refstatsCmd } from '../scripts/lib/promo_pool.mjs';

const quiz = { id: 'qz1', title: '퀴즈', slug: 'quiz-one', reveal_mode: null, play_count: 42 };

test('classify song: 11-char youtube id and " - " in answer', () => {
    assert.equal(classifyQuestion({ video_id: 'dQw4w9WgXcQ', answer: '브레이브걸스 - 롤린' }, quiz), 'song');
});
test('classify youtube question without " - " is other', () => {
    assert.equal(classifyQuestion({ video_id: 'dQw4w9WgXcQ', answer: '롤린' }, quiz), 'other');
});
test('classify year: 4 digits and explanation with 년에 발매', () => {
    assert.equal(classifyQuestion({ video_id: null, answer: '2009', explanation: '소녀시대 - Gee은(는) 2009년에 발매되었습니다.' }, quiz), 'year');
});
test('classify year without release wording is other', () => {
    assert.equal(classifyQuestion({ answer: '2009', explanation: '그냥 숫자' }, quiz), 'other');
});
test('classify photo: storage url and CC in explanation', () => {
    const q = { video_id: 'https://x.supabase.co/storage/v1/object/public/ugc-images/a.jpg', answer: '기린', explanation: '정답은 기린입니다. 이미지: Byrdyak, CC BY-SA 4.0, Wikimedia Commons' };
    assert.equal(classifyQuestion(q, quiz), 'photo');
});
test('classify photo without CC notice is other', () => {
    const q = { video_id: 'https://x.supabase.co/storage/v1/object/public/ugc-images/a.jpg', answer: '기린', explanation: '정답은 기린입니다.' };
    assert.equal(classifyQuestion(q, quiz), 'other');
});

test('toPoolQ keeps slug and play_count', () => {
    const p = toPoolQ({ id: 'q1', quiz_id: 'qz1', video_id: 'dQw4w9WgXcQ', answer: 'A - B', options: [{ id: 1, text: 'A - B', isCorrect: true }], question_text: null, explanation: null }, { ...quiz, reveal_mode: 'mosaic' });
    assert.equal(p.question_id, 'q1');
    assert.equal(p.quiz_slug, 'quiz-one');
    assert.equal(p.play_count, 42);
    assert.equal(p.reveal_mode, 'mosaic');
    assert.equal(p.kind, 'song');
    assert.deepEqual(p.options, [{ text: 'A - B', isCorrect: true }]);
});
test('toPoolQ carries correct_rate, null when missing', () => {
    const q = { id: 'q1', quiz_id: 'qz1', answer: 'x' };
    assert.equal(toPoolQ(q, { ...quiz, correct_rate: 12.5 }).correct_rate, 12.5);
    assert.equal(toPoolQ(q, quiz).correct_rate, null);
});
test('toPoolQ carries game_count (finished games), null when missing', () => {
    const q = { id: 'q1', quiz_id: 'qz1', answer: 'x' };
    assert.equal(toPoolQ(q, { ...quiz, game_count: 31 }).game_count, 31);
    assert.equal(toPoolQ(q, quiz).game_count, null);
});
test('toPoolQ nulls missing fields', () => {
    const p = toPoolQ({ id: 'q2', quiz_id: 'qz1', answer: 'x' }, { id: 'qz1', title: 't' });
    assert.equal(p.quiz_slug, null);
    assert.equal(p.options, null);
    assert.equal(p.video_id, null);
    assert.equal(p.play_count, 0);
    assert.equal(p.kind, 'other');
});

test('readPool pages by 1000 and joins quizzes', async () => {
    const calls = [];
    const qs = Array.from({ length: 1001 }, (_, i) => ({ id: 'q' + String(i).padStart(4, '0'), quiz_id: 'qz1', answer: 'x' }));
    const sb = { from(t) {
        const b = { _t: t, select() { return b; }, eq() { return b; }, in() { return b; }, order() { return b; },
            range(a, z) { calls.push([t, a, z]); const rows = t === 'quizzes' ? [quiz] : qs.slice(a, z + 1); return Promise.resolve({ data: rows, error: null }); } };
        return b; } };
    const pool = await readPool(sb);
    assert.equal(pool.length, 1001);
    assert.ok(calls.filter((c) => c[0] === 'quiz_questions').length === 2);
});
test('readPool skips questions of unpublished quizzes', async () => {
    const sb = { from(t) {
        const b = { select() { return b; }, eq() { return b; }, in() { return b; }, order() { return b; },
            range() { return Promise.resolve({ data: t === 'quizzes' ? [quiz] : [{ id: 'a', quiz_id: 'qz1', answer: 'x' }, { id: 'b', quiz_id: 'other', answer: 'y' }], error: null }); } };
        return b; } };
    const pool = await readPool(sb);
    assert.deepEqual(pool.map((p) => p.question_id), ['a']);
});

test('refstatsCmd calls admin endpoint with bearer token and returns body unchanged', async () => {
    const body = { generated_at: 't', rows: [{ ref: 'yt_a', plays7: 1, sessions7: 1, plays28: 2, sessions28: 2 }] };
    let seen;
    const out = await refstatsCmd({ token: 'tok', api: 'https://api.test', fetchImpl: async (url, opt) => { seen = [url, opt]; return { status: 200, json: async () => body }; } });
    assert.equal(seen[0], 'https://api.test/api/admin/stats/ref');
    assert.equal(seen[1].headers.Authorization, 'Bearer tok');
    assert.deepEqual(out, body);
});
test('refstatsCmd throws on non-200', async () => {
    await assert.rejects(refstatsCmd({ token: 't', api: 'https://a', fetchImpl: async () => ({ status: 404, json: async () => ({}) }) }), /HTTP 404/);
});
