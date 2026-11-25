// aliases.js - 정답 별칭·표시 이름 적용 (관리자 전용). 설계: docs/superpowers/specs/2026-11-25-quizrank-local-llm-alias-pipeline-design.md
//
//   POST /api/admin/aliases/apply
//     { batch_id, model?, dry_run?, items:[{ question_id, kind:'aliases'|'display', aliases?:string[], suffix?:string, evidence_summary?:string }] }
//     → 200 { batch_id, dry_run, results:[{ question_id, status:'applied'|'dry_run_ok'|'unchanged'|'rejected'|'not_found', added?, skipped?, errors? }] }
//
// 항목 단위로 처리한다(일부가 거절돼도 200). 서버가 다시 검증한다: 문자·길이·일반어·차단어, 이미 인정되는 별칭(redundant), 같은 퀴즈 다른 정답과의 충돌,
// 문제당 상한. 반영 전에 이전 answer/options 를 alias_changes 에 남기므로(배치 단위 롤백) 로그가 실패하면 아무것도 바꾸지 않는다.
//
// Cloudflare 서브요청 한도(무료 플랜 요청당 50회)를 아끼려고 DB 호출을 묶는다: 읽기 1번(문제들) + 같은 퀴즈 문제 페이지 읽기(최대 10페이지) + 로그 일괄 insert 1번 + 바뀐 문제마다 update 1번.
// 같은 퀴즈 문제를 다 읽지 못하면(상한 초과·대상 행 누락) 충돌 검사를 믿을 수 없으므로 쓰지 않고 'incomplete_quiz' 로 거절한다.
// 모든 요청은 Authorization: Bearer <관리자 JWT> 가 필요하고, DB 작업은 같은 JWT 클라이언트로 하므로 RLS 가 그 관리자 권한으로 적용된다.

import { createClient } from '@supabase/supabase-js';
import { jsonResponse, errorResponse } from '../helpers/cors.js';
import { UUID_RE } from '../helpers/list.js';
import {
    ALIAS_LIMITS, answerTitle, poolTitles, cleanAlias, validateAliasText, aliasIsRedundant, aliasConflicts, mergeAliases, applyDisplaySuffix,
} from '../quality/alias.js';

const MAX_BODY_CHARS = 200 * 1024;
const BATCH_ID_RE = /^[A-Za-z0-9_-]{6,64}$/;
const KNOWN_ERRORS = new Set(['no_correct_option', 'too_many_aliases', 'invalid_suffix', 'answer_option_mismatch', 'has_parenthesis']);
const codeOf = (e) => (e && KNOWN_ERRORS.has(e.message) ? e.message : 'internal_error');

async function authenticateAdmin(request, supabase, env) {
    const header = request.headers.get('Authorization') || '';
    const token = header.startsWith('Bearer ') ? header.slice(7).trim() : null;
    if (!token) return { err: errorResponse('Authorization header missing', 401) };
    const { data, error } = await supabase.auth.getUser(token);
    if (error || !data || !data.user) return { err: errorResponse('Invalid or expired token', 401) };
    if (data.user.email !== (env.ADMIN_EMAIL || 'agent@quizrank.com')) return { err: errorResponse('Admin only', 403) };
    return { token, user: data.user };
}

async function readJson(request) {
    let text;
    try { text = await request.text(); } catch { return { status: 400, message: 'Invalid body' }; }
    if (text.length > MAX_BODY_CHARS) return { status: 413, message: 'Request body too large' };
    try { return { json: JSON.parse(text) }; } catch { return { status: 400, message: 'Invalid JSON' }; }
}

const uniq = (list) => [...new Set(list)];

// 한 항목을 메모리 상태(quizRows)에 대해 판정한다. 바뀌는 항목은 { result, change } 를 돌려주고, 같은 배치의 뒤 항목이 앞 항목의 결과를 볼 수 있게 상태를 바로 갱신한다.
function planItem(item, quizRows, dryRun) {
    const qid = item && typeof item.question_id === 'string' ? item.question_id : null;
    const base = { question_id: qid };
    const reject = (...errors) => ({ result: { ...base, status: 'rejected', errors } });
    if (!item || typeof item !== 'object' || !UUID_RE.test(qid || '')) return reject('invalid_question_id');
    if (item.kind !== 'aliases' && item.kind !== 'display') return reject('invalid_kind');
    if (item.kind === 'aliases' && (!Array.isArray(item.aliases) || item.aliases.length === 0 || item.aliases.length > ALIAS_LIMITS.perQuestion)) return reject('invalid_aliases');
    if (item.kind === 'display' && typeof item.suffix !== 'string') return reject('invalid_suffix');
    const evidence = typeof item.evidence_summary === 'string' ? item.evidence_summary.slice(0, 500) : null;

    const quiz = quizRows.byQuestion.get(qid);
    if (!quiz) return { result: { ...base, status: 'not_found' } };
    // 같은 퀴즈 문제를 다 읽지 못했거나 대상 행이 그 안에 없으면 충돌 검사를 믿을 수 없다 → 아무것도 쓰지 않고 거절한다(fail closed)
    const rows = quizRows.byQuiz.get(quiz.quiz_id);
    const cur = rows && rows.find((r) => r.id === qid);
    if (quizRows.truncated || !cur) return reject('incomplete_quiz');

    if (item.kind === 'aliases') {
        const pool = poolTitles(rows);
        const ownTitle = answerTitle(cur.answer);
        const skipped = [];
        const valid = [];
        for (const raw of item.aliases) {
            const alias = cleanAlias(raw);
            if (!alias) { skipped.push({ alias: String(raw), reason: 'invalid_alias' }); continue; }
            const text = validateAliasText(alias);
            if (!text.ok) { skipped.push({ alias, reason: text.error }); continue; }
            if (aliasIsRedundant(alias, ownTitle, pool)) { skipped.push({ alias, reason: 'redundant' }); continue; }
            if (aliasConflicts(alias, qid, rows).conflict) { skipped.push({ alias, reason: 'conflict_with_other_answer' }); continue; }
            valid.push(alias);
        }
        let merged;
        try { merged = mergeAliases(cur.options, valid); } catch (e) { return reject(codeOf(e)); }
        if (!merged.added.length) {
            const blocking = skipped.filter((s) => s.reason !== 'redundant');
            if (blocking.length) return { result: { ...base, status: 'rejected', errors: uniq(blocking.map((s) => s.reason)), skipped } };
            return { result: { ...base, status: 'unchanged', ...(skipped.length ? { skipped } : {}) } };
        }
        const extra = skipped.length ? { skipped } : {};
        const change = { row: cur, kind: 'aliases', prevAnswer: cur.answer, prevOptions: cur.options, newAnswer: cur.answer, newOptions: merged.options, evidence };
        // dry-run 에서도 메모리 상태를 갱신한다: 같은 배치의 뒤 항목이 앞 항목 결과를 보고 충돌을 검사해야 dry-run 이 apply 를 그대로 예고한다
        cur.options = merged.options;
        return { result: { ...base, status: dryRun ? 'dry_run_ok' : 'applied', added: merged.added, ...extra }, change };
    }

    // display: 괄호 안 이름도 채점기가 정답 표기로 인정하므로 suffix 도 별칭과 같은 충돌 검사를 받는다.
    const suffix = cleanAlias(item.suffix);
    if (!suffix || !validateAliasText(suffix).ok) return reject('invalid_suffix');
    if (aliasConflicts(suffix, qid, rows).conflict) return reject('conflict_with_other_answer');
    let r;
    try { r = applyDisplaySuffix(cur.answer, cur.options, suffix); } catch (e) { return reject(codeOf(e)); }
    if (!r.changed) return { result: { ...base, status: 'unchanged' } };
    const change = { row: cur, kind: 'display', prevAnswer: cur.answer, prevOptions: cur.options, newAnswer: r.answer, newOptions: r.options, evidence };
    cur.answer = r.answer;
    cur.options = r.options;
    return { result: { ...base, status: dryRun ? 'dry_run_ok' : 'applied', answer: r.answer }, change };
}

const DEFAULT_PAGE_SIZE = 1000;   // PostgREST max_rows 기본값과 같다
const DEFAULT_MAX_PAGES = 10;     // 한 요청이 읽는 페이지 수 상한(서브요청 한도를 지키기 위해)

// 같은 퀴즈의 모든 문제를 페이지로 읽는다. 한 번에 다 오지 않는데(max_rows) 페이징 없이 읽으면 일부만 보고 충돌 검사를 통과시킨다.
// 상한(maxPages)까지 읽고도 더 남았으면 truncated 로 표시하고, 그 요청의 모든 항목은 거절된다(fail closed).
async function loadRows(db, items, { pageSize, maxPages }) {
    const ids = uniq(items.filter((it) => it && typeof it.question_id === 'string' && UUID_RE.test(it.question_id)).map((it) => it.question_id));
    const byQuestion = new Map();
    const byQuiz = new Map();
    const out = { byQuestion, byQuiz, truncated: false };
    if (!ids.length) return out;
    const first = await db.from('quiz_questions').select('id, quiz_id, answer, options, video_id').in('id', ids);
    if (first.error) throw new Error(`db_error: ${first.error.message}`);
    const quizIds = uniq((first.data || []).map((r) => r.quiz_id));
    for (const r of first.data || []) byQuestion.set(r.id, { quiz_id: r.quiz_id });
    if (!quizIds.length) return out;
    for (let page = 0, from = 0; ; page++, from += pageSize) {
        const res = await db.from('quiz_questions').select('id, quiz_id, answer, options').in('quiz_id', quizIds)
            .order('quiz_id', { ascending: true }).order('id', { ascending: true }).range(from, from + pageSize - 1);
        if (res.error) throw new Error(`db_error: ${res.error.message}`);
        const data = res.data || [];
        for (const r of data) {
            if (!byQuiz.has(r.quiz_id)) byQuiz.set(r.quiz_id, []);
            byQuiz.get(r.quiz_id).push({ id: r.id, quiz_id: r.quiz_id, answer: r.answer, options: r.options });   // 작업용 복사본(메모리에서 갱신)
        }
        if (data.length < pageSize) break;                        // 마지막 페이지
        if (page + 1 >= maxPages) { out.truncated = true; break; }  // 더 남았는데 상한에 닿았다
    }
    return out;
}

export async function handleAliases(request, url, supabase, env, deps = {}) {
    const auth = await authenticateAdmin(request, supabase, env);
    if (auth.err) return auth.err;
    if (url.pathname !== '/api/admin/aliases/apply') return errorResponse('Not Found', 404);
    if (request.method !== 'POST') return errorResponse('Method not allowed', 405);

    const parsed = await readJson(request);
    if (parsed.status) return errorResponse(parsed.message, parsed.status);
    const body = parsed.json;
    if (!body || typeof body !== 'object' || Array.isArray(body)) return errorResponse('Invalid JSON', 400);
    if (typeof body.batch_id !== 'string' || !BATCH_ID_RE.test(body.batch_id)) return errorResponse('batch_id must match [A-Za-z0-9_-]{6,64}', 400);
    if (body.model !== undefined && (typeof body.model !== 'string' || body.model.length > 80)) return errorResponse('model must be a string of at most 80 chars', 400);
    if (!Array.isArray(body.items) || body.items.length < 1 || body.items.length > ALIAS_LIMITS.perBatch) return errorResponse(`items must have 1~${ALIAS_LIMITS.perBatch} entries`, 400);
    const dryRun = body.dry_run === true;
    const model = body.model || null;

    const makeDb = deps.makeClient || ((token) => createClient(env.SUPABASE_URL, env.SUPABASE_ANON_KEY, {
        global: { headers: { Authorization: `Bearer ${token}` } },
        auth: { persistSession: false, autoRefreshToken: false },
    }));
    const db = makeDb(auth.token);

    let quizRows;
    try {
        quizRows = await loadRows(db, body.items, { pageSize: deps.pageSize || DEFAULT_PAGE_SIZE, maxPages: deps.maxPages || DEFAULT_MAX_PAGES });
    } catch (e) { return errorResponse(String(e.message || 'DB read failed'), 500); }

    // 1) 판정(메모리) 2) 로그를 한 번에 insert(실패하면 아무것도 바꾸지 않음) 3) 바뀐 문제마다 update
    //    항목 하나의 예기치 못한 오류가 요청 전체를 500 으로 만들지 않게 그 항목만 거절한다.
    const planned = body.items.map((it) => {
        try { return planItem(it, quizRows, dryRun); } catch {
            return { result: { question_id: it && typeof it.question_id === 'string' ? it.question_id : null, status: 'rejected', errors: ['internal_error'] } };
        }
    });
    const results = planned.map((p) => p.result);
    const changes = dryRun ? [] : planned.map((p, i) => ({ ...p.change, index: i })).filter((c) => c.row);

    if (changes.length) {
        const log = await db.from('alias_changes').insert(changes.map((c) => ({
            batch_id: body.batch_id, question_id: c.row.id, kind: c.kind,
            prev_answer: c.prevAnswer, prev_options: c.prevOptions, new_answer: c.newAnswer, new_options: c.newOptions,
            model, evidence_summary: c.evidence,
        })));
        if (log.error) {
            for (const c of changes) results[c.index] = { question_id: c.row.id, status: 'rejected', errors: [`log_failed: ${log.error.message}`] };
        } else {
            for (const c of changes) {
                const patch = c.kind === 'display' ? { answer: c.newAnswer, options: c.newOptions } : { options: c.newOptions };
                const upd = await db.from('quiz_questions').update(patch).eq('id', c.row.id).select('id');
                if (upd.error) results[c.index] = { question_id: c.row.id, status: 'rejected', errors: [`update_failed: ${upd.error.message}`] };
                else if (!upd.data || upd.data.length === 0) results[c.index] = { question_id: c.row.id, status: 'rejected', errors: ['update_blocked'] };
            }
        }
    }
    return jsonResponse({ batch_id: body.batch_id, dry_run: dryRun, results });
}
