import { test } from 'node:test';
import assert from 'node:assert/strict';
import { resolveCmd, assembleCmd, submitCmd, statusCmd, unpublishCmd } from '../scripts/gen_song_quiz.mjs';

const okInfo = (artist, title) => ({ ok: true, title: `${artist} - ${title} (Official MV)`, author: `${artist} Official` });
const mkDeps = (table, over = {}) => ({
    resolve: async (a, t) => table[`${a}|${t}`],
    oembed: async (id) => { const e = Object.values(table).find((x) => x && x.id === id); return e && e.info ? e.info : { ok: true, title: e.title, author: e.channel }; },
    watch: async () => ({ released: '2024-01-02' }),
    pause: async () => {},
    ...over,
});
const entry = (id, artist, title) => ({ id, title: `${artist} ${title} Official MV`, channel: `${artist} Official`, dur: 200, weak: false });

test('resolve drops weak matches', async () => {
    const table = { 'IU|Love poem': { ...entry('v1', 'IU', 'Love poem'), weak: true } };
    const [r] = await resolveCmd([{ artist: 'IU', title: 'Love poem' }], mkDeps(table));
    assert.equal(r.ok, false);
    assert.equal(r.video_id, 'v1');
});

test('resolve accepts a good match with release date', async () => {
    const table = { 'IU|Love poem': entry('v1', 'IU', 'Love poem') };
    const [r] = await resolveCmd([{ artist: 'IU', title: 'Love poem' }], mkDeps(table));
    assert.equal(r.ok, true);
    assert.equal(r.released, '2024-01-02');
    assert.equal(r.dur, 200);
});

test('resolve drops second song with the same video id', async () => {
    const table = { 'IU|Love poem': entry('v1', 'IU', 'Love poem'), 'IU|Palette': entry('v1', 'IU', 'Palette') };
    const rows = await resolveCmd([{ artist: 'IU', title: 'Love poem' }, { artist: 'IU', title: 'Palette' }], mkDeps(table));
    assert.deepEqual(rows.map((r) => r.ok), [true, false]);
});

test('resolve drops audit mismatch', async () => {
    const table = { 'IU|Love poem': { ...entry('v1', 'IU', 'Love poem'), info: { ok: true, title: 'Something Else Entirely', author: 'Random Channel' } } };
    const [r] = await resolveCmd([{ artist: 'IU', title: 'Love poem' }], mkDeps(table));
    assert.equal(r.ok, false);
});

test('resolve survives a search failure', async () => {
    const [r] = await resolveCmd([{ artist: 'A', title: 'B' }], mkDeps({}, { resolve: async () => { throw new Error('boom'); } }));
    assert.equal(r.ok, false);
});

const songs = (n) => Array.from({ length: n }, (_, i) => ({ answer: `가수${i} - 노래${i}`, id: `vid${i}`, dur: 200 }));

test('assemble reports invalid with fewer than 4 options and uses given description', () => {
    const r = assembleCmd({ title: '테스트 퀴즈', blurb: 'b', songs: songs(3) });
    assert.equal(r.valid, false);
    assert.ok(r.errors.length > 0);
    const d = assembleCmd({ title: '테스트 퀴즈', blurb: 'b', description: '내가 쓴 설명', songs: songs(3) });
    assert.equal(d.draft.description, '내가 쓴 설명');
});

const fakeFetch = (status, body) => async () => ({ status, json: async () => body });

test('submit maps 429 to queue_full', async () => {
    const r = await submitCmd({ draft: {}, publish: false }, { token: 't', fetchImpl: fakeFetch(429, { error: 'x' }), api: 'http://x' });
    assert.deepEqual(r, { status: 'queue_full', http: 429 });
});

test('submit maps duplicate_title to duplicate', async () => {
    const r = await submitCmd({ draft: {}, publish: false }, { token: 't', fetchImpl: fakeFetch(422, { errors: ['duplicate_title'] }), api: 'http://x' });
    assert.deepEqual(r, { status: 'duplicate', http: 422 });
});

test('submit publishes right after creation when asked', async () => {
    const calls = [];
    const fetchImpl = async (url) => { calls.push(url); return url.endsWith('/publish') ? { status: 200, json: async () => ({}) } : { status: 201, json: async () => ({ id: 'q1', kind: 'quiz' }) }; };
    const r = await submitCmd({ draft: {}, publish: true }, { token: 't', fetchImpl, api: 'http://x' });
    assert.equal(r.status, 'created');
    assert.equal(r.id, 'q1');
    assert.equal(r.published, true);
    assert.equal(calls[1], 'http://x/api/admin/drafts/quiz/q1/publish');
});

test('status maps 404 to found:false and unpublish maps 200 to ok', async () => {
    const f = async (url) => url.includes('missing') ? { status: 404, json: async () => ({}) } : { status: 200, json: async () => ({ status: 'published', hidden_reason: null, questions: [{ id: 1 }] }) };
    const out = await statusCmd(['a', 'missing'], { token: 't', fetchImpl: f, api: 'http://x' });
    assert.equal(out[0].found, true);
    assert.equal(out[0].questions.length, 1);
    assert.equal(out[1].found, false);
    assert.deepEqual(await unpublishCmd({ id: 'a', reason: 'r' }, { token: 't', fetchImpl: fakeFetch(200, {}), api: 'http://x' }), { ok: true, http: 200 });
});

test('secrets never appear in output json', async () => {
    const token = 'eyJsecret.token.value';
    const outs = [
        await submitCmd({ draft: {}, publish: true }, { token, fetchImpl: fakeFetch(201, { id: 'q1' }), api: 'http://x' }),
        await submitCmd({ draft: {}, publish: false }, { token, fetchImpl: fakeFetch(500, { error: 'boom' }), api: 'http://x' }),
        await statusCmd(['a'], { token, fetchImpl: fakeFetch(200, { status: 'published' }), api: 'http://x' }),
        await unpublishCmd({ id: 'a', reason: 'r' }, { token, fetchImpl: fakeFetch(200, {}), api: 'http://x' }),
    ];
    assert.ok(!JSON.stringify(outs).includes('secret'));
    assert.ok(!JSON.stringify(outs).toLowerCase().includes('bearer'));
});
