import test from 'node:test';
import assert from 'node:assert';
import { validateBalanceDraft } from '../src/quality/balance.js';
import { handleBalanceGames, handleBalancePlay, handleBalanceVote, handleBalanceSummary, handleBalanceAdmin } from '../src/routes/balance.js';
import { handlePlayStart } from '../src/routes/play.js';
import { handleThumbnail } from '../src/routes/thumb.js';
import { makeFake, req } from './helpers.js';

const ID = '11111111-1111-1111-1111-111111111111';
const QID = '22222222-2222-2222-2222-222222222222';
const U = (path) => new URL('https://api.test' + path);
const IMG = 'https://rdpdwtkhqizlcpeergrz.supabase.co/storage/v1/object/public/ugc-images/u/x.jpg';

const option = (id, label) => ({ id, label, image_url: IMG });
const question = (i, extra = {}) => ({ prompt: `질문 번호 ${i}: 둘 중 하나를 고르세요`, options: [option('a', `왼쪽${i}`), option('b', `오른쪽${i}`)], ...extra });
const goodDraft = () => ({
    title: '음식 밸런스 게임 — 평생 하나만 먹는다면?',
    description: '치킨과 피자, 짜장면과 짬뽕처럼 매번 갈리는 메뉴를 두 장의 사진으로 골라 보세요. 선택이 끝나면 다른 사람들은 무엇을 골랐는지 비율로 바로 확인할 수 있어요.',
    questions: Array.from({ length: 6 }, (_, i) => question(i + 1)),
    credits: [{ label: '치킨', creator: '홍길동', license: 'CC BY 2.0', page: 'https://commons.wikimedia.org/wiki/File:Chicken.jpg' }],
});
const errs = (d, c) => validateBalanceDraft(d, c).errors;

// ── 검증 ───────────────────────────────────────────────
test('good balance draft passes', () => assert.deepStrictEqual(errs(goodDraft()), []));

test('question count, option count and pickCount are bounded', () => {
    const few = goodDraft(); few.questions = few.questions.slice(0, 3);
    assert(errs(few).some((e) => e.startsWith('questions')));
    const one = goodDraft(); one.questions[0].options = [option('a', '혼자')];
    assert(errs(one).some((e) => e.includes('options')));
    const many = goodDraft(); many.questions[0].pickCount = 4;
    assert(errs(many).some((e) => e.includes('pickCount')));
    const same = goodDraft(); same.questions[0].pickCount = 2;
    assert(errs(same).some((e) => e.includes('선택지 수보다')));
});

test('multi-pick question with enough options passes', () => {
    const d = goodDraft();
    d.questions[0] = { prompt: '무인도에 가져갈 음식 세 가지는?', pickCount: 3, options: ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => option(id, `음식 ${id}`)) };
    assert.deepStrictEqual(errs(d), []);
});

test('duplicate option ids / labels and bad ids are rejected', () => {
    const d = goodDraft(); d.questions[0].options[1].id = 'a';
    assert(errs(d).some((e) => e.includes('id: 중복')));
    const e2 = goodDraft(); e2.questions[0].options[1].label = e2.questions[0].options[0].label;
    assert(errs(e2).some((e) => e.includes('label: 같은 질문')));
    const e3 = goodDraft(); e3.questions[0].options[0].id = 'A-1';
    assert(errs(e3).some((e) => e.includes('id: 영소문자')));
});

test('images must be https on an allowed host', () => {
    for (const bad of ['http://rdpdwtkhqizlcpeergrz.supabase.co/x.jpg', 'https://evil.example.com/x.jpg', 'javascript:alert(1)', '', null]) {
        const d = goodDraft(); d.questions[0].options[0].image_url = bad;
        assert(errs(d).some((e) => e.includes('image_url')), String(bad));
    }
});

test('credits are required and only free licenses are accepted', () => {
    const none = goodDraft(); none.credits = [];
    assert(errs(none).some((e) => e.startsWith('credits')));
    for (const lic of ['CC BY-NC 2.0', 'All rights reserved', 'CC BY-ND 4.0', '']) {
        const d = goodDraft(); d.credits[0].license = lic;
        assert(errs(d).some((e) => e.includes('license')), lic);
    }
    for (const lic of ['CC0', 'Public domain', 'CC BY 4.0', 'CC BY-SA 3.0']) {
        const d = goodDraft(); d.credits[0].license = lic;
        assert.deepStrictEqual(errs(d), [], lic);
    }
    const noPage = goodDraft(); noPage.credits[0].page = 'not a url';
    assert(errs(noPage).some((e) => e.includes('page')));
});

test('duplicate title and prompt are rejected', () => {
    assert(errs(goodDraft(), { existingTitles: ['음식 밸런스 게임 평생 하나만 먹는다면'] }).includes('duplicate_title'));
    const d = goodDraft(); d.questions[1].prompt = d.questions[0].prompt;
    assert(errs(d).some((e) => e.includes('중복')));
});

// ── 투표 ───────────────────────────────────────────────
const vote = (body) => handleBalanceVote(req('POST', body), makeFake().client);

test('vote passes exact rpc args and returns the tally uncached', async () => {
    let got;
    const tally = { question_id: QID, total: 3, counts: { a: 2, b: 1 }, mine: ['a'] };
    const f = makeFake({ rpc: { balance_cast_vote: (a) => { got = a; return tally; } } });
    const res = await handleBalanceVote(req('POST', { question: QID, session: 'abcdefgh12345678', choices: ['a'] }), f.client);
    assert.strictEqual(res.status, 200);
    assert.deepStrictEqual(await res.json(), tally);
    assert.deepStrictEqual(got, { p_question: QID, p_session: 'abcdefgh12345678', p_choices: ['a'] });
    assert.strictEqual(res.headers.get('Cache-Control'), 'no-store');
});

test('vote rejects bad input with 400 and never calls rpc', async () => {
    const ok = { question: QID, session: 'abcdefgh12345678', choices: ['a'] };
    const bad = [
        { ...ok, question: 'nope' }, { ...ok, session: 'short' }, { ...ok, session: 'x'.repeat(100) },
        { ...ok, choices: [] }, { ...ok, choices: ['a', 'b', 'c', 'd'] }, { ...ok, choices: 'a' },
        { ...ok, choices: ['A B'] }, { ...ok, choices: [1] }, {},
    ];
    for (const b of bad) {
        const f = makeFake();
        const res = await handleBalanceVote(req('POST', b), f.client);
        assert.strictEqual(res.status, 400, JSON.stringify(b));
        assert(!f.log.some((l) => l.startsWith('rpc:')));
    }
    assert.strictEqual((await handleBalanceVote(new Request('https://api.test/x', { method: 'POST', body: 'zzz' }), makeFake().client)).status, 400);
});

test('vote maps database errors to 404 / 400 without leaking details', async () => {
    const mk = (message) => ({ rpc: () => ({ then: (res) => Promise.resolve({ data: null, error: { message } }).then(res) }) });
    const call = async (message) => {
        const client = { rpc: mk(message).rpc };
        return handleBalanceVote(req('POST', { question: QID, session: 'abcdefgh12345678', choices: ['a'] }), client);
    };
    assert.strictEqual((await call('not_found')).status, 404);
    assert.strictEqual((await call('invalid_choices')).status, 400);
});

test('summary validates the game id and the session', async () => {
    assert.strictEqual((await handleBalanceSummary(U('/api/balance-summary?id=nope&session=abcdefgh12345678'), makeFake().client)).status, 400);
    assert.strictEqual((await handleBalanceSummary(U(`/api/balance-summary?id=${ID}&session=short`), makeFake().client)).status, 400);
    let got;
    const f = makeFake({ rpc: { balance_summary: (a) => { got = a; return [{ question_id: QID, total: 1, counts: { a: 1 }, mine: ['a'] }]; } } });
    const res = await handleBalanceSummary(U(`/api/balance-summary?id=${ID}&session=abcdefgh12345678`), f.client);
    assert.strictEqual(res.status, 200);
    assert.deepStrictEqual(got, { p_game: ID, p_session: 'abcdefgh12345678' });
    assert.strictEqual((await res.json()).results.length, 1);
});

// ── 목록 · 상세 ─────────────────────────────────────────
test('list returns only published games that have questions, with question_count and no internal fields', async () => {
    const f = makeFake({ rows: { balance_games: [
        { id: ID, status: 'published', title: '밸런스 하나', thumbnail_url: null, has_thumbnail_data: true, balance_questions: [{ count: 8 }] },
        { id: QID, status: 'published', title: '문항 없음', balance_questions: [{ count: 0 }] },
        { id: 'draft', status: 'draft', title: '초안', balance_questions: [{ count: 5 }] },
    ] } });
    const res = await handleBalanceGames(U('/api/balance-games'), f.client);
    const rows = await res.json();
    assert.strictEqual(rows.length, 1);
    assert.strictEqual(rows[0].question_count, 8);
    assert.strictEqual(rows[0].thumbnail_url, `https://api.test/api/thumb/balance/${ID}`);
    assert(!('has_thumbnail_data' in rows[0]) && !('balance_questions' in rows[0]));
});

test('play returns the game with ordered questions; hidden or missing games are 404', async () => {
    const f = makeFake({ rows: {
        balance_games: [{ id: ID, slug: 'food', status: 'published', title: '음식', description: 'd', credits: [], has_thumbnail_data: false }],
        balance_questions: [{ id: QID, game_id: ID, position: 1, prompt: '질문', pick_count: 1, options: [] }],
    } });
    const ok = await handleBalancePlay(U(`/api/balance-play?id=${ID}`), f.client);
    assert.strictEqual(ok.status, 200);
    const body = await ok.json();
    assert.strictEqual(body.game.title, '음식');
    assert(!('status' in body.game));
    assert.strictEqual(body.questions.length, 1);
    assert.strictEqual((await handleBalancePlay(U('/api/balance-play?id=ffffffff-ffff-ffff-ffff-ffffffffffff'), f.client)).status, 404);
    assert.strictEqual((await handleBalancePlay(U('/api/balance-play'), f.client)).status, 400);
});

// ── 집계 · 썸네일 연동 ───────────────────────────────────
test('play-start accepts type balance', async () => {
    let got;
    const f = makeFake({ rpc: { register_play: (a) => { got = a; return true; } } });
    const res = await handlePlayStart(req('POST', { type: 'balance', id: ID, session: 'abcdefgh12345678' }), f.client);
    assert.strictEqual(res.status, 200);
    assert.strictEqual(got.p_type, 'balance');
});

test('thumbnail endpoint serves balance_games thumbnails', async () => {
    const png = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
    const f = makeFake({ rows: { balance_games: [{ id: ID, thumbnail_url: null, thumbnail_data: 'data:image/png;base64,' + png.toString('base64') }] } });
    const res = await handleThumbnail(U(`/api/thumb/balance/${ID}`), f.client);
    assert.strictEqual(res.status, 200);
    assert.strictEqual(res.headers.get('Content-Type'), 'image/png');
});

// ── 관리자 ──────────────────────────────────────────────
const adminReq = (method, token = 'tok', body) => new Request('https://api.test/x', { method, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
const env = {};

test('admin balance endpoints require the admin', async () => {
    const none = await handleBalanceAdmin(new Request('https://api.test/x'), U('/api/admin/balance'), makeFake().client, env);
    assert.strictEqual(none.status, 401);
    const bad = await handleBalanceAdmin(adminReq('GET'), U('/api/admin/balance'), makeFake({ user: null }).client, env);
    assert.strictEqual(bad.status, 401);
    const other = await handleBalanceAdmin(adminReq('GET'), U('/api/admin/balance'), makeFake({ user: { id: 'u', email: 'someone@example.com' } }).client, env);
    assert.strictEqual(other.status, 403);
});

test('admin can list, publish a game with questions, and hide with a reason', async () => {
    const f = makeFake({ rows: {
        balance_games: [{ id: ID, title: '음식', status: 'draft', has_thumbnail_data: false, balance_questions: [{ position: 2, prompt: '둘째' }, { position: 1, prompt: '첫째' }] }],
        balance_questions: [{ id: QID, game_id: ID }],
    } });
    const deps = { makeClient: () => f.client };
    const list = await handleBalanceAdmin(adminReq('GET'), U('/api/admin/balance'), f.client, env, deps);
    const listed = (await list.json())[0];
    assert.strictEqual(listed.question_count, 2);
    assert.deepStrictEqual(listed.questions.map((q) => q.prompt), ['첫째', '둘째']);

    const pub = await handleBalanceAdmin(adminReq('POST'), U(`/api/admin/balance/${ID}/publish`), f.client, env, deps);
    assert.strictEqual(pub.status, 200);
    const upd = f.updates.find((u) => u.table === 'balance_games').payload;
    assert.strictEqual(upd.status, 'published');
    assert(upd.published_at);

    const hide = await handleBalanceAdmin(adminReq('POST', 'tok', { reason: '사진 교체' }), U(`/api/admin/balance/${ID}/hide`), f.client, env, deps);
    assert.strictEqual(hide.status, 200);
    assert.strictEqual(f.updates.filter((u) => u.table === 'balance_games')[1].payload.status, 'hidden');
});

test('publishing a game without questions is refused', async () => {
    const f = makeFake({ rows: { balance_games: [{ id: ID, status: 'draft' }], balance_questions: [] } });
    const res = await handleBalanceAdmin(adminReq('POST'), U(`/api/admin/balance/${ID}/publish`), f.client, env, { makeClient: () => f.client });
    assert.strictEqual(res.status, 409);
    assert(!f.updates.length);
});
