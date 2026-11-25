import test from 'node:test';
import assert from 'node:assert';
import { handleAliases } from '../src/routes/aliases.js';
import { makeFake } from './helpers.js';

const ENV = { SUPABASE_URL: 'https://x.supabase.co', SUPABASE_ANON_KEY: 'anon', ADMIN_EMAIL: 'agent@quizrank.com' };
const QUIZ = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
const Q1 = '11111111-1111-1111-1111-111111111111';
const Q2 = '22222222-2222-2222-2222-222222222222';
const MISSING = '99999999-9999-9999-9999-999999999999';
const BATCH = 'batch-20261125-01';
const A1 = '와다 코지 - Butter-Fly';
const A2 = '방탄소년단 - Dynamite';

const row = (id, answer, aliases) => ({
    id, quiz_id: QUIZ, answer, video_id: 'dQw4w9WgXcQ',
    options: [{ id: 'A', text: answer, isCorrect: true, ...(aliases ? { aliases } : {}) }, { id: 'B', text: 'x - y', isCorrect: false }, { id: 'C', text: 'x - z', isCorrect: false }, { id: 'D', text: 'x - w', isCorrect: false }],
});
const rows = (a1) => ({ quiz_questions: [row(Q1, A1, a1), row(Q2, A2)] });
const body = (items, extra = {}) => ({ batch_id: BATCH, model: 'qwen3:8b', items, ...extra });
const item = (question_id, aliases, extra = {}) => ({ question_id, kind: 'aliases', aliases, evidence_summary: 'ko_wikipedia+youtube x2', ...extra });

function run(payload, { db = {}, anon = {}, token = 'tok', method = 'POST', path = '/api/admin/aliases/apply', wrap, deps = {} } = {}) {
    const a = makeFake(anon);
    const d = makeFake(db);
    if (wrap) wrap(d);
    const request = new Request('https://api.test' + path, {
        method,
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: method === 'GET' ? undefined : (typeof payload === 'string' ? payload : JSON.stringify(payload)),
    });
    return handleAliases(request, new URL(request.url), a.client, ENV, { makeClient: () => d.client, ...deps }).then(async (res) => ({ res, db: d, json: await res.clone().json().catch(() => null) }));
}

// ── 인증·요청 형식 ───────────────────────────────────────
test('no token → 401, non-admin → 403, nothing touches the DB', async () => {
    let r = await run(body([item(Q1, ['안녕 디지몬'])]), { token: null });
    assert.strictEqual(r.res.status, 401);
    r = await run(body([item(Q1, ['안녕 디지몬'])]), { anon: { user: { id: 'u', email: 'someone@else.com' } }, db: { rows: rows() } });
    assert.strictEqual(r.res.status, 403);
    assert.strictEqual(r.db.inserts.length + r.db.updates.length + r.db.selects.length, 0);
});

test('unknown path → 404 and wrong method → 405', async () => {
    assert.strictEqual((await run(body([]), { path: '/api/admin/aliases/other' })).res.status, 404);
    assert.strictEqual((await run(undefined, { method: 'GET' })).res.status, 405);
});

test('400 for bad batch_id, empty items, >200 items, bad model, invalid JSON; 413 for an oversize body', async () => {
    const ok = [item(Q1, ['안녕 디지몬'])];
    assert.strictEqual((await run({ ...body(ok), batch_id: 'a:b' })).res.status, 400);
    assert.strictEqual((await run({ ...body(ok), batch_id: 'short' })).res.status, 400);
    assert.strictEqual((await run(body([]))).res.status, 400);
    assert.strictEqual((await run(body(Array.from({ length: 201 }, () => item(Q1, ['안녕 디지몬']))))).res.status, 400);
    assert.strictEqual((await run({ ...body(ok), model: 'x'.repeat(81) })).res.status, 400);
    assert.strictEqual((await run('{not json')).res.status, 400);
    assert.strictEqual((await run(body([item(Q1, ['가'.repeat(210 * 1024)])]))).res.status, 413);
});

// ── 적용 ────────────────────────────────────────────────
test('dry_run validates but writes nothing', async () => {
    const { res, json, db } = await run(body([item(Q1, ['안녕 디지몬'])], { dry_run: true }), { db: { rows: rows() } });
    assert.strictEqual(res.status, 200);
    assert.deepStrictEqual(json.results, [{ question_id: Q1, status: 'dry_run_ok', added: ['안녕 디지몬'] }]);
    assert.strictEqual(json.dry_run, true);
    assert.strictEqual(db.updates.length, 0);
    assert.strictEqual(db.inserts.length, 0);
});

test('apply logs the previous options BEFORE updating the question', async () => {
    const { json, db } = await run(body([item(Q1, ['안녕 디지몬', '디지몬 오프닝'])]), { db: { rows: rows() } });
    assert.deepStrictEqual(json.results, [{ question_id: Q1, status: 'applied', added: ['안녕 디지몬', '디지몬 오프닝'] }]);
    const log = db.inserts.find((i) => i.table === 'alias_changes').payload[0];
    assert.strictEqual(log.batch_id, BATCH);
    assert.strictEqual(log.model, 'qwen3:8b');
    assert.strictEqual(log.kind, 'aliases');
    assert.strictEqual(log.question_id, Q1);
    assert.strictEqual(log.prev_answer, A1);
    assert.deepStrictEqual(log.prev_options, row(Q1, A1).options);          // 이전 options 전체
    assert.deepStrictEqual(log.new_options[0].aliases, ['안녕 디지몬', '디지몬 오프닝']);
    assert.strictEqual(log.evidence_summary, 'ko_wikipedia+youtube x2');
    const upd = db.updates.find((u) => u.table === 'quiz_questions').payload;
    assert.deepStrictEqual(upd.options, log.new_options);
    assert.strictEqual(upd.answer, undefined, '별칭 적용은 answer 를 건드리지 않는다');
    assert.ok(db.log.indexOf('alias_changes.insert') < db.log.indexOf('quiz_questions.update'), 'log first, then update');
});

test('a conflicting alias is rejected without any write (Review Focus 1)', async () => {
    const { json, db } = await run(body([item(Q1, ['다이너마이트'])]), { db: { rows: rows() } });
    assert.strictEqual(json.results[0].status, 'rejected');
    assert.ok(json.results[0].errors.includes('conflict_with_other_answer'));
    assert.strictEqual(db.inserts.length + db.updates.length, 0);
});

test('partial apply: valid aliases are added, generic/conflicting ones are reported as skipped', async () => {
    const { json } = await run(body([item(Q1, ['안녕 디지몬', '축구', '다이너마이트'])]), { db: { rows: rows() } });
    const r = json.results[0];
    assert.strictEqual(r.status, 'applied');
    assert.deepStrictEqual(r.added, ['안녕 디지몬']);
    assert.deepStrictEqual(r.skipped.map((s) => s.reason).sort(), ['conflict_with_other_answer', 'generic_word']);
});

test('an alias the matcher already accepts is skipped as redundant and the item is unchanged', async () => {
    const { json, db } = await run(body([item(Q1, ['butter'])]), { db: { rows: rows() } });
    assert.strictEqual(json.results[0].status, 'unchanged');
    assert.deepStrictEqual(json.results[0].skipped, [{ alias: 'butter', reason: 'redundant' }]);
    assert.strictEqual(db.inserts.length + db.updates.length, 0);
});

test('re-applying the same batch is unchanged and logs nothing (Review Focus 2)', async () => {
    const { json, db } = await run(body([item(Q1, ['안녕 디지몬'])]), { db: { rows: rows(['안녕 디지몬']) } });
    assert.strictEqual(json.results[0].status, 'unchanged');
    assert.strictEqual(db.inserts.length, 0);
    assert.strictEqual(db.updates.length, 0);
});

test('aliases added earlier in the same batch count for the conflict check of later items', async () => {
    const { json } = await run(body([item(Q1, ['공통 별칭입니다']), item(Q2, ['공통 별칭입니다'])]), { db: { rows: rows() } });
    assert.deepStrictEqual(json.results.map((r) => r.status), ['applied', 'rejected']);
    assert.ok(json.results[1].errors.includes('conflict_with_other_answer'));
});

// ── 표시 이름 ───────────────────────────────────────────
test('display kind appends the suffix to answer and correct option and logs both', async () => {
    const { json, db } = await run(body([{ question_id: Q1, kind: 'display', suffix: '안녕 디지몬', evidence_summary: 'itunes' }]), { db: { rows: rows() } });
    assert.strictEqual(json.results[0].status, 'applied');
    const upd = db.updates.find((u) => u.table === 'quiz_questions').payload;
    assert.strictEqual(upd.answer, '와다 코지 - Butter-Fly (안녕 디지몬)');
    assert.strictEqual(upd.options[0].text, '와다 코지 - Butter-Fly (안녕 디지몬)');
    const log = db.inserts.find((i) => i.table === 'alias_changes').payload[0];
    assert.strictEqual(log.kind, 'display');
    assert.strictEqual(log.prev_answer, A1);
    assert.strictEqual(log.new_answer, '와다 코지 - Butter-Fly (안녕 디지몬)');
});

test('display kind refuses answers that already have parentheses, and conflicting suffixes', async () => {
    const withParen = { quiz_questions: [row(Q1, 'Haru Haru (하루하루)'), row(Q2, A2)] };
    const a = await run(body([{ question_id: Q1, kind: 'display', suffix: '다른 이름' }]), { db: { rows: withParen } });
    assert.deepStrictEqual(a.json.results[0].errors, ['has_parenthesis']);
    const b = await run(body([{ question_id: Q1, kind: 'display', suffix: '다이너마이트' }]), { db: { rows: rows() } });
    assert.ok(b.json.results[0].errors.includes('conflict_with_other_answer'));
    assert.strictEqual(b.db.updates.length, 0);
});

// ── 항목 단위 오류 ──────────────────────────────────────
test('mixed batch returns per-item statuses with HTTP 200', async () => {
    const { res, json } = await run(body([
        item(Q1, ['안녕 디지몬']),
        item(MISSING, ['안녕 디지몬']),
        { question_id: Q2, kind: 'nope', aliases: ['x'] },
        item('not-a-uuid', ['안녕 디지몬']),
        { question_id: Q2, kind: 'aliases', aliases: 'not-an-array' },
    ]), { db: { rows: rows() } });
    assert.strictEqual(res.status, 200);
    assert.deepStrictEqual(json.results.map((r) => r.status), ['applied', 'not_found', 'rejected', 'rejected', 'rejected']);
    assert.deepStrictEqual(json.results[2].errors, ['invalid_kind']);
    assert.deepStrictEqual(json.results[3].errors, ['invalid_question_id']);
    assert.deepStrictEqual(json.results[4].errors, ['invalid_aliases']);
});

test('a question without exactly one correct option is rejected, others continue', async () => {
    const broken = { ...row(Q2, A2), options: [{ id: 'A', text: A2, isCorrect: false }, { id: 'B', text: 'x - y', isCorrect: false }] };
    const { json } = await run(body([item(Q2, ['다이나마이트']), item(Q1, ['안녕 디지몬'])]), { db: { rows: { quiz_questions: [row(Q1, A1), broken] } } });
    assert.deepStrictEqual(json.results.map((r) => r.status), ['rejected', 'applied']);
    assert.deepStrictEqual(json.results[0].errors, ['no_correct_option']);
});

test('an update that changes zero rows (RLS) is reported as update_blocked', async () => {
    const wrap = (d) => {
        const from = d.client.from;
        d.client.from = (t) => {
            const b = from(t);
            if (t !== 'quiz_questions') return b;
            const update = b.update;
            b.update = (p) => { update(p); return { eq: () => ({ select: () => Promise.resolve({ data: [], error: null }) }) }; };
            return b;
        };
    };
    const { json } = await run(body([item(Q1, ['안녕 디지몬'])]), { db: { rows: rows() }, wrap });
    assert.strictEqual(json.results[0].status, 'rejected');
    assert.deepStrictEqual(json.results[0].errors, ['update_blocked']);
});

test('a failing change-log insert stops the update for that item', async () => {
    const { json, db } = await run(body([item(Q1, ['안녕 디지몬'])]), { db: { rows: rows(), insertErrors: { alias_changes: { message: 'boom' } } } });
    assert.strictEqual(json.results[0].status, 'rejected');
    assert.ok(json.results[0].errors[0].startsWith('log_failed'));
    assert.strictEqual(db.updates.length, 0);
});

// ── 리뷰 수정 패스 ───────────────────────────────────────
const F1 = '33333333-3333-3333-3333-333333333333';
const F2 = '44444444-4444-4444-4444-444444444444';
const F3 = '55555555-5555-5555-5555-555555555555';
const pagedRows = () => ({ quiz_questions: [row(Q1, A1), row(F1, '가수 - 곡1'), row(F2, '가수 - 곡2'), row(F3, '가수 - 곡3'), row(Q2, A2)] });

test('the same-quiz read is paged, so a conflict on a later page is still caught (C2)', async () => {
    // PostgREST max_rows 처럼 한 번에 2행만 오는 DB: 페이징 없이 읽으면 Q2(Dynamite)가 안 보여 충돌 별칭이 적용된다
    const { json, db } = await run(body([item(Q1, ['다이너마이트'])]), { db: { rows: pagedRows(), sliceRange: true, maxRows: 2 }, deps: { pageSize: 2 } });
    assert.strictEqual(json.results[0].status, 'rejected');
    assert.ok(json.results[0].errors.includes('conflict_with_other_answer'));
    assert.strictEqual(db.inserts.length + db.updates.length, 0);
});

test('a quiz that cannot be read completely fails closed instead of checking a partial set (C2)', async () => {
    const { res, json, db } = await run(body([item(Q1, ['안녕 디지몬']), item(Q2, ['다이나마이트'])]),
        { db: { rows: pagedRows(), sliceRange: true, maxRows: 2 }, deps: { pageSize: 2, maxPages: 1 } });
    assert.strictEqual(res.status, 200, 'must not be an unhandled 500 when the target row is missing from the read');
    assert.deepStrictEqual(json.results.map((r) => [r.status, r.errors]), [['rejected', ['incomplete_quiz']], ['rejected', ['incomplete_quiz']]]);
    assert.strictEqual(db.inserts.length + db.updates.length, 0);
});

test('dry-run predicts apply: a same-batch conflict shows up in dry-run too (I6)', async () => {
    const { json, db } = await run(body([item(Q1, ['공통 별칭입니다']), item(Q2, ['공통 별칭입니다'])], { dry_run: true }), { db: { rows: rows() } });
    assert.deepStrictEqual(json.results.map((r) => r.status), ['dry_run_ok', 'rejected']);
    assert.strictEqual(db.inserts.length + db.updates.length, 0);
});

test('the same song asked twice in one quiz gets the alias on both questions (I7)', async () => {
    const twin = { quiz_questions: [row(Q1, A1), row(Q2, A1)] };
    const { json } = await run(body([item(Q1, ['안녕 디지몬']), item(Q2, ['안녕 디지몬'])]), { db: { rows: twin } });
    assert.deepStrictEqual(json.results.map((r) => r.status), ['applied', 'applied']);
});
