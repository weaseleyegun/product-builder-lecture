// balance.js - 밸런스 게임 API
//
// 공개:
//   GET  /api/balance-games?limit=&offset=      공개된 세트 목록
//   GET  /api/balance-play?id=UUID_OR_SLUG      세트 + 문항(선택지)
//   POST /api/balance-vote                      {question, session, choices:[id,...]} → 집계 {total, counts, mine}   (classic 세트)
//   POST /api/balance-build                     {game, session, picks:{문항id: 선택지id}} → 결과 {results, builds, same, mine, top}   (budget 세트: 예산 조합)
//   GET  /api/balance-summary?id=UUID&session=  이 세션이 투표한 문항들의 집계(끝 화면용)
// 관리자(Authorization: Bearer <관리자 JWT>):
//   GET  /api/admin/balance                     모든 세트(초안 포함)
//   POST /api/admin/balance/:id/publish|hide    {reason?}

import { createClient } from '@supabase/supabase-js';
import { jsonResponse, errorResponse } from '../helpers/cors.js';
import { parsePaging, withThumbUrl, childCount, stripKey, UUID_RE } from '../helpers/list.js';

const LIST_SELECT = 'id, slug, title, description, kind, rules, thumbnail_url, has_thumbnail_data, play_count, created_at, published_at, balance_questions(count)';

export async function handleBalanceGames(url, supabase) {
    const { from, to } = parsePaging(url);
    const { data, error } = await supabase.from('balance_games').select(LIST_SELECT).eq('status', 'published')
        .order('published_at', { ascending: false, nullsFirst: false }).order('id', { ascending: true }).range(from, to);
    if (error) return errorResponse(error.message);
    const rows = (data || []).filter((r) => childCount(r, 'balance_questions') >= 1)
        .map((r) => ({ ...stripKey(r, 'balance_questions'), question_count: childCount(r, 'balance_questions') }));
    return jsonResponse(rows.map((r) => withThumbUrl(r, 'balance', url.origin)));
}

export async function handleBalancePlay(url, supabase) {
    const id = url.searchParams.get('id');
    if (!id) return errorResponse('id is required', 400);
    let q = supabase.from('balance_games')
        .select('id, slug, title, description, kind, rules, thumbnail_url, has_thumbnail_data, play_count, credits, created_at, status').eq('status', 'published');
    q = UUID_RE.test(id) ? q.eq('id', id) : q.eq('slug', id);
    const { data: game, error } = await q.maybeSingle();
    if (error) return errorResponse(error.message);
    if (!game) return errorResponse('Not found', 404);
    const { data: questions, error: qe } = await supabase.from('balance_questions')
        .select('id, position, prompt, pick_count, options').eq('game_id', game.id).order('position', { ascending: true });
    if (qe) return errorResponse(qe.message);
    const { status, ...rest } = game;
    return jsonResponse({ game: withThumbUrl(rest, 'balance', url.origin), questions: questions || [] });
}

export async function handleBalanceVote(request, supabase) {
    let body;
    try { body = await request.json(); } catch { return errorResponse('Invalid JSON', 400); }
    const { question, session, choices } = body || {};
    if (typeof question !== 'string' || !UUID_RE.test(question)) return errorResponse('question must be a uuid', 400);
    if (typeof session !== 'string' || session.length < 8 || session.length > 64) return errorResponse('invalid session', 400);
    if (!Array.isArray(choices) || choices.length < 1 || choices.length > 3 || !choices.every((c) => typeof c === 'string' && /^[a-z0-9]{1,8}$/.test(c))) {
        return errorResponse('invalid choices', 400);
    }
    const { data, error } = await supabase.rpc('balance_cast_vote', { p_question: question, p_session: session, p_choices: choices });
    if (error) {
        const m = String(error.message || '');
        if (/not_found/.test(m)) return errorResponse('Not found', 404);
        if (/invalid_use_build/.test(m)) return errorResponse('이 세트는 조합 전체를 한 번에 제출해야 합니다.', 400);
        if (/invalid_/.test(m)) return errorResponse('invalid vote', 400);
        return errorResponse(m, 500);
    }
    const res = jsonResponse(data);
    res.headers.set('Cache-Control', 'no-store');
    return res;
}

// 예산 조합 제출: 모든 행에서 하나씩 고르고 합계가 예산 조건에 맞아야 한다(검증은 DB 함수가 한다).
export async function handleBalanceBuild(request, supabase) {
    let body;
    try { body = await request.json(); } catch { return errorResponse('Invalid JSON', 400); }
    const { game, session, picks } = body || {};
    if (typeof game !== 'string' || !UUID_RE.test(game)) return errorResponse('game must be a uuid', 400);
    if (typeof session !== 'string' || session.length < 8 || session.length > 64) return errorResponse('invalid session', 400);
    const keys = picks && typeof picks === 'object' && !Array.isArray(picks) ? Object.keys(picks) : [];
    if (keys.length < 1 || keys.length > 12 || !keys.every((k) => UUID_RE.test(k) && typeof picks[k] === 'string' && /^[a-z0-9]{1,8}$/.test(picks[k]))) {
        return errorResponse('invalid picks', 400);
    }
    const { data, error } = await supabase.rpc('balance_cast_build', { p_game: game, p_session: session, p_picks: picks });
    if (error) {
        const m = String(error.message || '');
        if (/not_found/.test(m)) return errorResponse('Not found', 404);
        if (/invalid_budget/.test(m)) return errorResponse('예산 조건에 맞지 않는 조합입니다.', 400);
        if (/invalid_/.test(m)) return errorResponse('invalid picks', 400);
        return errorResponse(m, 500);
    }
    const res = jsonResponse(data);
    res.headers.set('Cache-Control', 'no-store');
    return res;
}

export async function handleBalanceSummary(url, supabase) {
    const id = url.searchParams.get('id');
    const session = url.searchParams.get('session') || '';
    if (!id || !UUID_RE.test(id)) return errorResponse('id must be a uuid', 400);
    if (session.length < 8 || session.length > 64) return errorResponse('invalid session', 400);
    const { data, error } = await supabase.rpc('balance_summary', { p_game: id, p_session: session });
    if (error) return errorResponse(error.message, 500);
    const res = jsonResponse({ results: data || [] });
    res.headers.set('Cache-Control', 'no-store');
    return res;
}

// ── 관리자 ──────────────────────────────────────────────
async function authenticateAdmin(request, supabase, env) {
    const header = request.headers.get('Authorization') || '';
    const token = header.startsWith('Bearer ') ? header.slice(7).trim() : null;
    if (!token) return { err: errorResponse('Authorization header missing', 401) };
    const { data, error } = await supabase.auth.getUser(token);
    if (error || !data || !data.user) return { err: errorResponse('Invalid or expired token', 401) };
    if (data.user.email !== (env.ADMIN_EMAIL || 'agent@quizrank.com')) return { err: errorResponse('Admin only', 403) };
    return { token, user: data.user };
}

export async function handleBalanceAdmin(request, url, supabase, env, deps = {}) {
    const auth = await authenticateAdmin(request, supabase, env);
    if (auth.err) return auth.err;
    const db = (deps.makeClient || ((t) => createClient(env.SUPABASE_URL, env.SUPABASE_ANON_KEY, {
        global: { headers: { Authorization: `Bearer ${t}` } }, auth: { persistSession: false, autoRefreshToken: false },
    })))(auth.token);

    const parts = url.pathname.split('/').filter(Boolean);   // ['api','admin','balance', id?, action?]
    if (parts.length === 3 && request.method === 'GET') {
        const { data, error } = await db.from('balance_games')
            .select('id, slug, title, description, kind, rules, status, source, play_count, thumbnail_url, has_thumbnail_data, created_at, published_at, hidden_reason, balance_questions(position, prompt, pick_count, options)')
            .order('created_at', { ascending: false }).limit(200);
        if (error) return errorResponse(error.message, 500);
        return jsonResponse((data || []).map((r) => {
            const questions = (Array.isArray(r.balance_questions) ? r.balance_questions : []).slice().sort((a, b) => a.position - b.position);
            return withThumbUrl({ ...stripKey(r, 'balance_questions'), question_count: questions.length, questions }, 'balance', url.origin);
        }));
    }
    if (parts.length === 5 && request.method === 'POST' && (parts[4] === 'publish' || parts[4] === 'hide') && UUID_RE.test(parts[3])) {
        let reason = null;
        if (parts[4] === 'hide') { try { reason = String((await request.json()).reason || '').slice(0, 200) || null; } catch { /* 사유 없음 */ } }
        if (parts[4] === 'publish') {
            const { data: kids, error: ce } = await db.from('balance_questions').select('id').eq('game_id', parts[3]).limit(1);
            if (ce) return errorResponse(ce.message, 500);
            if (!kids || kids.length === 0) return errorResponse('문항이 없는 세트는 공개할 수 없습니다.', 409);
        }
        const patch = parts[4] === 'publish'
            ? { status: 'published', published_at: new Date().toISOString(), hidden_reason: null }
            : { status: 'hidden', hidden_reason: reason ? `rejected: ${reason}` : 'hidden' };
        const { data, error } = await db.from('balance_games').update(patch).eq('id', parts[3]).select('id, status');
        if (error) return errorResponse(error.message, 500);
        if (!data || data.length === 0) return errorResponse('Not found', 404);
        return jsonResponse(data[0]);
    }
    return errorResponse('Not Found', 404);
}
