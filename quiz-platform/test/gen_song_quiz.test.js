import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { resolveCmd, assembleCmd, submitCmd, statusCmd, unpublishCmd, uploadCmd, validateCmd } from '../scripts/gen_song_quiz.mjs';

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
    const f = async (url) => url.includes('missing') ? { status: 404, json: async () => ({ error: 'Quiz not found' }) } : { status: 200, json: async () => ({ status: 'published', hidden_reason: null, questions: [{ id: 1 }] }) };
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

test('status throws on a 404 that is not the admin route quiz-not-found body', async () => {
    // 배포 안 된 라우트(catch-all), 경로 오류, 본문 없는 404 는 퀴즈가 없다는 뜻이 아니다 → 실행이 실패해야 한다
    for (const body of [{ error: 'Not Found: /api/admin/content/quiz/a' }, { error: 'Not Found' }, {}, null]) {
        const f = async () => ({ status: 404, json: async () => { if (body === null) throw new Error('not json'); return body; } });
        await assert.rejects(statusCmd(['a'], { token: 't', fetchImpl: f, api: 'http://x' }), /HTTP 404/);
    }
});

// 계약: 실제 buildSongDraft + validateQuizDraft 로 30곡을 조립한다(설명을 받은 경우·안 받은 경우).
const REAL = [
    ['EXO', ['으르렁', 'Love Shot', 'Monster', 'Call Me Baby', 'Ko Ko Bop']],
    ['Red Velvet', ['빨간 맛', 'Psycho', 'Bad Boy', 'Feel My Rhythm', 'Russian Roulette']],
    ['aespa', ['Next Level', 'Savage', 'Spicy', 'Supernova', 'Black Mamba']],
    ['NCT 127', ['영웅', 'Sticker', '질주', 'Cherry Bomb', 'Kick It']],
    ['SHINee', ['누난 너무 예뻐', 'Ring Ding Dong', '셜록', 'View', 'Lucifer']],
    ['소녀시대', ['Gee', '소원을 말해봐', 'I Got a Boy', 'Lion Heart', '다시 만난 세계']],
].flatMap(([a, ts]) => ts.map((t) => `${a} - ${t}`)).map((answer, i) => ({ answer, id: `vid${String(i).padStart(8, '0')}`, dur: 215 }));

test('assemble of 30 real songs is valid with an LLM description and without one', () => {
    const llm = 'SM 소속 아티스트의 노래를 짧게 듣고 제목을 맞혀 보는 퀴즈예요. '.repeat(9).trim();
    for (const description of [llm, undefined]) {
        const input = { title: 'SM 아티스트 노래 맞히기', blurb: 'SM 소속 아티스트의 노래를 맞혀 보세요.', songs: REAL };
        if (description) input.description = description;
        const r = assembleCmd(input);
        assert.deepEqual(r.errors, []);
        assert.equal(r.valid, true);
        assert.equal(r.draft.questions.length, 30);
        if (description) assert.equal(r.draft.description, llm);
    }
});

// 연예인 사진 퀴즈: 이미지 올리기(build_image_quiz.mjs 와 같은 경로)와 검사만 하는 validate
test('upload posts each file to ugc-images under the admin folder and returns public urls', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'up-'));
    const a = join(dir, '01.jpg'), b = join(dir, '02.png');
    writeFileSync(a, Buffer.from([1, 2, 3])); writeFileSync(b, Buffer.from([4]));
    const calls = [];
    const fetchImpl = async (url, init) => { calls.push({ url, init }); return { ok: true, status: 200, text: async () => '' }; };
    const out = await uploadCmd({ files: [a, b] }, { token: 'eyJsecret.t.v', uid: 'u1', supabaseUrl: 'https://x.supabase.co', anonKey: 'anonsecret', fetchImpl });
    assert.equal(out.urls.length, 2);
    assert.match(out.urls[0], /^https:\/\/x\.supabase\.co\/storage\/v1\/object\/public\/ugc-images\/u1\/.+-0-.+\.jpg$/);
    assert.match(out.urls[1], /\.png$/);
    assert.equal(calls[0].init.headers['Content-Type'], 'image/jpeg');
    assert.equal(calls[1].init.headers['Content-Type'], 'image/png');
    assert.equal(calls[0].init.headers['x-upsert'], 'false');
    assert.ok(calls[0].url.startsWith('https://x.supabase.co/storage/v1/object/ugc-images/u1/'));
    assert.ok(!JSON.stringify(out).includes('secret'));
});

test('upload refuses files over 1MB or of other types and stops on a failed upload', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'up-'));
    const big = join(dir, 'big.jpg'), gif = join(dir, 'a.gif'), ok = join(dir, 'ok.jpg');
    writeFileSync(big, Buffer.alloc(1024 * 1024 + 1)); writeFileSync(gif, Buffer.from([1])); writeFileSync(ok, Buffer.from([1]));
    const ctx = { token: 't', uid: 'u', supabaseUrl: 'https://x.supabase.co', anonKey: 'k', fetchImpl: async () => ({ ok: true, status: 200, text: async () => '' }) };
    await assert.rejects(uploadCmd({ files: [big] }, ctx), /1MB/);
    await assert.rejects(uploadCmd({ files: [gif] }, ctx), /jpeg\/png/);
    await assert.rejects(uploadCmd({ files: [ok] }, { ...ctx, fetchImpl: async () => ({ ok: false, status: 403, text: async () => 'denied' }) }), /403/);
});

test('validate checks a draft with the worker validator without any network', () => {
    const q = (i) => ({ answer: `정답${i}`, videoId: `https://upload.wikimedia.org/x/${i}.jpg`, startTime: 0, endTime: 15,
        options: [0, 1, 2, 3].map((k) => ({ id: 'ABCD'[k], text: k === 0 ? `정답${i}` : `오답${i}-${k}`, isCorrect: k === 0 })) });
    const draft = { title: '남자 아이돌 얼굴 블러 퀴즈 2탄', description: '가'.repeat(300), revealMode: 'blur', questions: Array.from({ length: 10 }, (_, i) => q(i)) };
    assert.deepEqual(validateCmd({ draft }), { ok: true, errors: [] });
    const bad = validateCmd({ draft: { ...draft, description: 'short' } });
    assert.equal(bad.ok, false);
    const dup = validateCmd({ draft, existingDescriptions: [draft.description] });
    assert.equal(dup.ok, false);
});
