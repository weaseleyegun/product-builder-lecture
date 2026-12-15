import test from 'node:test';
import assert from 'node:assert';
import { buildItems, chunk, rollbackSql, parseArgs, tallyResults, pairResults, postWithRetry } from '../scripts/lib/alias_apply.mjs';

const song = (key, qids) => ({ key, artist: 'A', title: 'T', priority: 2, questions: qids.map((id) => ({ id, quiz_id: 'z1' })) });
const alias = (text, grade, sources = ['ko_wikipedia'], yt = 2) => ({ text, grade, sources, yt_hits: yt, warnings: [] });
const result = (key, qids, aliases, extra = {}) => ({ song: song(key, qids), model: 'qwen3:8b', aliases, dropped: [], display: null, error: null, ...extra });

test('buildItems takes HIGH only by default and one item per question', () => {
    const items = buildItems([result('a|b', ['q1', 'q2'], [alias('안녕 디지몬', 'HIGH'), alias('디지몬 오프닝', 'LOW')])]);
    assert.deepStrictEqual(items.map((i) => [i.question_id, i.kind, i.aliases]), [['q1', 'aliases', ['안녕 디지몬']], ['q2', 'aliases', ['안녕 디지몬']]]);
    assert.ok(items.every((i) => typeof i.evidence_summary === 'string' && i.evidence_summary.length <= 500));
});

test('buildItems includes approved LOW aliases only (approve:true, matched by song_key + normalized alias)', () => {
    const r = result('a|b', ['q1'], [alias('안녕 디지몬', 'HIGH'), alias('디지몬 오프닝', 'LOW'), alias('기타 별칭', 'LOW')]);
    const approvals = [
        { song_key: 'a|b', alias: '디지몬오프닝', approve: true },     // 정규화 후 같음 → 승인
        { song_key: 'a|b', alias: '기타 별칭', approve: false },        // 거절
        { song_key: 'other|key', alias: '기타 별칭', approve: true },   // 다른 곡 → 무시
    ];
    const items = buildItems([r], approvals);
    assert.deepStrictEqual(items[0].aliases, ['안녕 디지몬', '디지몬 오프닝']);
});

test('buildItems emits display items only when approved, after the alias items', () => {
    const r = result('a|b', ['q1'], [alias('안녕 디지몬', 'HIGH')], { display: { text: '안녕 디지몬', sources: ['itunes_kr'] } });
    assert.deepStrictEqual(buildItems([r]).map((i) => i.kind), ['aliases']);
    assert.deepStrictEqual(buildItems([r], [{ song_key: 'a|b', display: '안녕 디지몬', approve: false }]).map((i) => i.kind), ['aliases']);
    const items = buildItems([r], [{ song_key: 'a|b', display: '안녕디지몬', approve: true }]);
    assert.deepStrictEqual(items.map((i) => i.kind), ['aliases', 'display']);
    assert.strictEqual(items[1].suffix, '안녕 디지몬');
});

test('buildItems skips songs with errors or nothing to apply', () => {
    const items = buildItems([result('a|b', ['q1'], [alias('x별칭', 'HIGH')], { error: 'LLMFormatError: x' }), result('c|d', ['q2'], [alias('낮은 별칭', 'LOW')])]);
    assert.deepStrictEqual(items, []);
});

test('chunk splits into pieces of at most n (default 30 keeps a request under the free-plan subrequest limit)', () => {
    assert.deepStrictEqual(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]]);
    assert.strictEqual(chunk(Array.from({ length: 100 }, (_, i) => i)).length, 4);
    assert.deepStrictEqual(chunk([]), []);
});

test('rollbackSql is newest-first, guarded by the current options, and escapes quotes', () => {
    const rows = [
        { question_id: 'q1', kind: 'aliases', created_at: '2026-11-25T10:00:00Z', prev_answer: "Rock'n Roll", new_answer: "Rock'n Roll", prev_options: [{ id: 'A', text: "Rock'n Roll", isCorrect: true }], new_options: [{ id: 'A', text: "Rock'n Roll", isCorrect: true, aliases: ['록앤롤'] }] },
        { question_id: 'q1', kind: 'display', created_at: '2026-11-25T11:00:00Z', prev_answer: "Rock'n Roll", new_answer: "Rock'n Roll (록앤롤)", prev_options: [{ id: 'A', text: "Rock'n Roll", isCorrect: true, aliases: ['록앤롤'] }], new_options: [{ id: 'A', text: "Rock'n Roll (록앤롤)", isCorrect: true, aliases: ['록앤롤'] }] },
    ];
    const sql = rollbackSql(rows);
    const stmts = sql.split('\n').filter((l) => l.startsWith('update '));
    assert.strictEqual(stmts.length, 2);
    assert.ok(stmts[0].includes("answer = 'Rock''n Roll'"), 'newest (display) change first, restoring answer');
    assert.ok(stmts[0].includes("and options = '") && stmts[0].includes("::jsonb;"), 'guarded by the options the change produced');
    assert.ok(!stmts[1].includes('answer ='), 'aliases change restores options only');
    assert.ok(stmts[0].includes("Rock''n Roll (록앤롤)") && stmts[0].includes("where id = 'q1'"));
});

test('rollbackSql with no rows explains there is nothing to undo', () => {
    assert.match(rollbackSql([]), /되돌릴 기록이 없습니다/);
});

test('parseArgs: dry-run is the default; --apply writes; --live targets production; --chunk overrides', () => {
    assert.deepStrictEqual(parseArgs(['runs/20261125-143012-qwen3-8b']), {
        mode: 'apply', runDir: 'runs/20261125-143012-qwen3-8b', approve: null, api: 'http://127.0.0.1:8787', apply: false, chunkSize: 30,
    });
    const a = parseArgs(['runs/x', '--apply', '--live', '--approve', 'a.json', '--chunk', '10']);
    assert.deepStrictEqual([a.apply, a.api, a.approve, a.chunkSize], [true, 'https://quiz-platform-worker.rlaehrjs03.workers.dev', 'a.json', 10]);
    assert.strictEqual(parseArgs(['runs/x', '--api', 'http://localhost:9999']).api, 'http://localhost:9999');
});

test('parseArgs: rollback mode and invalid usage', () => {
    assert.deepStrictEqual(parseArgs(['--rollback-sql', 'batch-20261125-01']), { mode: 'rollback', batchId: 'batch-20261125-01' });
    assert.throws(() => parseArgs([]), /run_dir/);
    assert.throws(() => parseArgs(['runs/x', '--chunk', '0']), /chunk/);
    assert.throws(() => parseArgs(['runs/x', '--bogus']), /--bogus/);
    assert.throws(() => parseArgs(['--rollback-sql', 'a:b']), /batch_id/);
});

test('tallyResults counts statuses and skip/error reasons across chunks without exposing alias text', () => {
    const t = tallyResults([
        [{ status: 'applied' }, { status: 'unchanged', skipped: [{ alias: '비밀 별칭', reason: 'redundant' }] }],
        [{ status: 'rejected', errors: ['conflict_with_other_answer'] }, { status: 'applied', skipped: [{ alias: 'x', reason: 'generic_word' }] }],
    ]);
    assert.deepStrictEqual(t.statuses, { applied: 2, unchanged: 1, rejected: 1 });
    assert.deepStrictEqual(t.reasons, { redundant: 1, conflict_with_other_answer: 1, generic_word: 1 });
});

test('rollbackSql orders rows with the same created_at by seq, newest first (I1)', () => {
    const t = '2026-11-25T10:00:00Z';
    const p0 = [{ id: 'A', text: 'A - B', isCorrect: true }];
    const p1 = [{ id: 'A', text: 'A - B', isCorrect: true, aliases: ['x별칭'] }];
    const p2 = [{ id: 'A', text: 'A - B (x별칭)', isCorrect: true, aliases: ['x별칭'] }];
    const aliasChange = { seq: 1, created_at: t, kind: 'aliases', question_id: 'q1', prev_answer: 'A - B', new_answer: 'A - B', prev_options: p0, new_options: p1 };
    const displayChange = { seq: 2, created_at: t, kind: 'display', question_id: 'q1', prev_answer: 'A - B', new_answer: 'A - B (x별칭)', prev_options: p1, new_options: p2 };
    const stmts = rollbackSql([displayChange, aliasChange]).split('\n').filter((l) => l.startsWith('update '));   // 배열 순서가 seq 와 반대
    assert.ok(stmts[0].includes('A - B (x별칭)') && stmts[0].includes('answer ='), 'display change (seq 2) must be undone first');
    assert.ok(!stmts[1].includes('answer =') && stmts[1].includes('"aliases":["x별칭"]'), 'then the alias change');
});

test('pairResults pairs every request item with the server result in order (I9)', () => {
    const items = [[{ question_id: 'q1', kind: 'aliases', aliases: ['a별칭'] }, { question_id: 'q2', kind: 'display', suffix: 's이름' }], [{ question_id: 'q3', kind: 'aliases', aliases: ['c별칭'] }]];
    const responses = [[{ question_id: 'q1', status: 'applied', added: ['a별칭'] }, { question_id: 'q2', status: 'rejected', errors: ['has_parenthesis'] }], [{ question_id: 'q3', status: 'not_found' }]];
    assert.deepStrictEqual(pairResults(items, responses), [
        { question_id: 'q1', kind: 'aliases', status: 'applied', added: ['a별칭'] },
        { question_id: 'q2', kind: 'display', status: 'rejected', errors: ['has_parenthesis'] },
        { question_id: 'q3', kind: 'aliases', status: 'not_found' },
    ]);
    assert.deepStrictEqual(pairResults([[{ question_id: 'q9', kind: 'aliases' }]], [[]]), [{ question_id: 'q9', kind: 'aliases', status: 'no_response' }]);
});

test('postWithRetry retries 503 and connection errors, then returns the success', async () => {
    const seq = [new Error('ECONNRESET'), { status: 503 }, { status: 200 }];
    const calls = [];
    const waits = [];
    const fakeFetch = async (url, init) => { calls.push(url); const s = seq.shift(); if (s instanceof Error) throw s; return { ok: s.status < 400, status: s.status }; };
    const res = await postWithRetry('http://x/api', { method: 'POST' }, { fetchFn: fakeFetch, sleep: async (ms) => waits.push(ms), retries: 3, baseDelayMs: 100 });
    assert.strictEqual(res.status, 200);
    assert.strictEqual(calls.length, 3);
    assert.deepStrictEqual(waits, [100, 200]);
});

test('postWithRetry does not retry 4xx (auth or validation errors are final)', async () => {
    let n = 0;
    const res = await postWithRetry('http://x', {}, { fetchFn: async () => { n++; return { ok: false, status: 401 }; }, sleep: async () => {}, retries: 3 });
    assert.strictEqual(res.status, 401);
    assert.strictEqual(n, 1);
});

test('postWithRetry gives up after the retry budget and returns the last 5xx', async () => {
    let n = 0;
    const res = await postWithRetry('http://x', {}, { fetchFn: async () => { n++; return { ok: false, status: 503 }; }, sleep: async () => {}, retries: 2 });
    assert.strictEqual(res.status, 503);
    assert.strictEqual(n, 3);
});

test('postWithRetry rethrows the connection error when every attempt fails to connect', async () => {
    await assert.rejects(postWithRetry('http://x', {}, { fetchFn: async () => { throw new Error('ENOTFOUND'); }, sleep: async () => {}, retries: 1 }), /ENOTFOUND/);
});
