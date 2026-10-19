import test from 'node:test';
import assert from 'node:assert';
import { validateBalanceDraft, budgetCombos } from '../src/quality/balance.js';
import { handleBalanceGames, handleBalancePlay, handleBalanceVote, handleBalanceBuild, handleBalanceSummary, handleBalanceAdmin } from '../src/routes/balance.js';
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

// ── 예산 조합(budget) ────────────────────────────────────
const ROW_IDS = ['a', 'b', 'c'];
const bRow = (name, extra = {}) => ({ prompt: name, options: [50, 70, 90].map((cost, i) => ({ id: ROW_IDS[i], label: `${name} ${cost}`, cost })), ...extra });
const budgetDraft = () => ({
    kind: 'budget',
    title: '이상형 스펙 배분 — 총 210점으로 키·외모·재력',
    description: '키와 외모와 재력을 모두 최고로 만들 수는 없어요. 정해진 210점 안에서 칸마다 하나씩 골라 나만의 이상형을 완성해 보세요. 확정하면 다른 사람들은 어떻게 나눴는지 비율과 가장 많이 고른 조합이 바로 나옵니다.',
    rules: { budget: 210, mode: 'exact', unit: '점', tiers: [50, 70, 90] },
    questions: [bRow('키 (신장)'), bRow('외모'), bRow('재력')],
    credits: [],
});

test('good budget draft passes (text cards need no credits)', () => {
    const r = validateBalanceDraft(budgetDraft());
    assert.deepStrictEqual(r.errors, []);
});

test('budgetCombos counts exact and max combinations', () => {
    assert.strictEqual(budgetCombos([[50, 70, 90], [50, 70, 90], [50, 70, 90]], { budget: 210, mode: 'exact' }), 7);
    assert.strictEqual(budgetCombos([[10, 20, 30, 40], [10, 20, 30, 40], [10, 20, 30, 40], [10, 20, 30, 40]], { budget: 100, mode: 'exact' }), 44);
    assert.strictEqual(budgetCombos([[10, 20, 40], [10, 20, 40]], { budget: 20, mode: 'max' }), 1);   // (10,10)
    assert.strictEqual(budgetCombos([[10, 20, 40], [10, 20, 40]], { budget: 30, mode: 'max' }), 3);   // (10,10) (10,20) (20,10)
});

test('budget draft with an impossible budget is rejected (parity trap: 4 odd rows cannot make an odd total)', () => {
    const d = budgetDraft();
    d.questions.push(bRow('성격'));
    assert(errs(d).some((e) => e.includes('조합이 하나도 없음')));
    const ok = budgetDraft(); ok.rules.mode = 'max';
    assert.deepStrictEqual(errs(ok), []);
});

test('budget rules, tiers and cells are validated', () => {
    const noRules = budgetDraft(); delete noRules.rules;
    assert(errs(noRules).some((e) => e.startsWith('rules')));
    const badMode = budgetDraft(); badMode.rules.mode = 'whatever';
    assert(errs(badMode).some((e) => e.includes('rules.mode')));
    const unsorted = budgetDraft(); unsorted.rules.tiers = [70, 50, 90];
    assert(errs(unsorted).some((e) => e.includes('rules.tiers')));
    const wrongCost = budgetDraft(); wrongCost.questions[0].options[0].cost = 55;
    assert(errs(wrongCost).some((e) => e.includes('cost')));
    const dupTier = budgetDraft(); dupTier.questions[0].options[1].cost = 50;
    assert(errs(dupTier).some((e) => e.includes('같은 가격대')));
    const missing = budgetDraft(); missing.questions[1].options.pop();
    assert(errs(missing).some((e) => e.includes('가격대')));
    const pick2 = budgetDraft(); pick2.questions[0].pickCount = 2;
    assert(errs(pick2).some((e) => e.includes('pickCount')));
    const tooFew = budgetDraft(); tooFew.questions = tooFew.questions.slice(0, 1);
    assert(errs(tooFew).some((e) => e.startsWith('questions')));
});

test('budget images are optional but need credits and an allowed host when present', () => {
    const d = budgetDraft(); d.questions[0].options[0].image_url = IMG;
    assert(errs(d).some((e) => e.startsWith('credits')));
    d.credits = [{ label: '사진', creator: '홍길동', license: 'CC BY 2.0', page: 'https://commons.wikimedia.org/wiki/File:A.jpg' }];
    assert.deepStrictEqual(errs(d), []);
    d.questions[0].options[0].image_url = 'https://evil.example.com/x.jpg';
    assert(errs(d).some((e) => e.includes('image_url')));
});

test('unknown kind is rejected', () => {
    const d = goodDraft(); d.kind = 'weird';
    assert(errs(d).some((e) => e.startsWith('kind')));
    const c = goodDraft(); c.kind = 'classic';
    assert.deepStrictEqual(errs(c), []);
});

const picks = { [QID]: 'a', '33333333-3333-3333-3333-333333333333': 'b', '44444444-4444-4444-4444-444444444444': 'c' };
test('build passes exact rpc args and returns the result uncached', async () => {
    let got;
    const result = { results: [], builds: 5, same: 2, mine: '1:a,2:b,3:c', top: [] };
    const f = makeFake({ rpc: { balance_cast_build: (a) => { got = a; return result; } } });
    const res = await handleBalanceBuild(req('POST', { game: ID, session: 'abcdefgh12345678', picks }), f.client);
    assert.strictEqual(res.status, 200);
    assert.deepStrictEqual(await res.json(), result);
    assert.deepStrictEqual(got, { p_game: ID, p_session: 'abcdefgh12345678', p_picks: picks });
    assert.strictEqual(res.headers.get('Cache-Control'), 'no-store');
});

test('build rejects bad input with 400 and never calls rpc', async () => {
    const ok = { game: ID, session: 'abcdefgh12345678', picks };
    const bad = [
        { ...ok, game: 'nope' }, { ...ok, session: 'short' }, { ...ok, picks: {} }, { ...ok, picks: [] }, { ...ok, picks: 'a' },
        { ...ok, picks: { 'not-a-uuid': 'a' } }, { ...ok, picks: { [QID]: 'A B' } }, { ...ok, picks: { [QID]: 1 } }, {},
    ];
    for (const b of bad) {
        const f = makeFake();
        const res = await handleBalanceBuild(req('POST', b), f.client);
        assert.strictEqual(res.status, 400, JSON.stringify(b));
        assert(!f.log.some((l) => l.startsWith('rpc:')));
    }
});

test('build maps database errors (budget mismatch is 400 with a readable message)', async () => {
    const call = async (message) => handleBalanceBuild(req('POST', { game: ID, session: 'abcdefgh12345678', picks }), { rpc: () => Promise.resolve({ data: null, error: { message } }) });
    assert.strictEqual((await call('not_found')).status, 404);
    const budget = await call('invalid_budget');
    assert.strictEqual(budget.status, 400);
    assert.match((await budget.json()).error, /예산/);
    assert.strictEqual((await call('invalid_choices')).status, 400);
});

test('single votes on a budget game are refused with a clear 400', async () => {
    const res = await handleBalanceVote(req('POST', { question: QID, session: 'abcdefgh12345678', choices: ['a'] }), { rpc: () => Promise.resolve({ data: null, error: { message: 'invalid_use_build' } }) });
    assert.strictEqual(res.status, 400);
    assert.match((await res.json()).error, /조합/);
});

// ── 글자 카드(사진 없는 클래식 세트) ───────────────────────────────────────────────────
const textQuestion = (i) => ({ prompt: `끝장 질문 ${i}: 평생 하나만 포기해야 한다면?`, options: [{ id: 'a', label: `치킨 ${i}` }, { id: 'b', label: `라면 ${i}` }] });
const textDraft = () => ({
    title: '끝장 밸런스 — 평생 하나만 포기해야 한다면?',
    description: '평생 치킨을 끊을지 라면을 끊을지, 샤워를 포기할지 양치를 포기할지 같은 아주 곤란한 선택만 모았습니다. 고르고 나면 다른 사람들은 어느 쪽을 골랐는지 비율로 바로 확인할 수 있어요.',
    questions: Array.from({ length: 6 }, (_, i) => textQuestion(i + 1)),
    credits: [],
});

test('classic text-card set (no photos, no credits) passes with only a warning', () => {
    const r = validateBalanceDraft(textDraft(), {});
    assert.deepStrictEqual(r.errors, []);
    assert(r.warnings.some((w) => w.includes('글자 카드')));
});

test('a question may not mix photo cards and text cards', () => {
    const d = textDraft();
    d.questions[0].options[0].image_url = IMG;
    d.credits = [{ label: '치킨', creator: '홍길동', license: 'CC BY 2.0', page: 'https://commons.wikimedia.org/wiki/File:Chicken.jpg' }];
    assert(errs(d).some((e) => e.includes('모두 사진이 있거나 모두 없어야')));
    d.questions[0].options[1].image_url = IMG;
    assert.deepStrictEqual(errs(d), [], 'both photo → ok');
});

test('photos in a text-card set still need credits and an allowed host', () => {
    const d = textDraft();
    d.questions[0].options.forEach((o) => { o.image_url = IMG; });
    assert(errs(d).some((e) => e.startsWith('credits')));
    const bad = textDraft();
    bad.questions[0].options.forEach((o) => { o.image_url = 'https://evil.example.com/x.jpg'; });
    assert(errs(bad).some((e) => e.includes('image_url')));
});

test('text-card labels are still length-limited and checked for blocked words', () => {
    const long = textDraft(); long.questions[0].options[0].label = '가'.repeat(31);
    assert(errs(long).some((e) => e.includes('label')));
    const blocked = textDraft(); blocked.questions[0].options[0].label = '극단적 선택';
    assert(errs(blocked).some((e) => e.includes('blocked')));
    const blockedTitle = textDraft(); blockedTitle.title = '극단 밸런스 — 평생 하나만 포기해야 한다면?';
    assert(errs(blockedTitle).some((e) => e.includes('blocked')), '제목에 쓰면 안 되는 단어');
});
