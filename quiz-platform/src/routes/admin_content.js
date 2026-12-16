// admin_content.js - 자동 생성 퀴즈 읽기·비공개 (관리자 전용, P5)
//
//   GET  /api/admin/content/quiz/:id             → {id,title,status,hidden_reason,questions:[...]} | 404
//   POST /api/admin/content/quiz/:id/unpublish   {reason} → {id,status:'hidden'} | 409(published 아님)
//
// 인증·DB 접근 방식은 drafts.js 와 같다(관리자 JWT 를 실은 클라이언트로 RLS 적용).

import { createClient } from '@supabase/supabase-js';
import { jsonResponse, errorResponse } from '../helpers/cors.js';
import { UUID_RE } from '../helpers/list.js';
import { authenticateAdmin } from './admin_auth.js';

export async function handleAdminContent(request, supabase, env, path, deps = {}) {
    const auth = await authenticateAdmin(request, supabase, env);
    if (auth.err) return auth.err;

    const parts = path.split('/').filter(Boolean);   // ['api','admin','content','quiz', id, action?]
    if (parts[3] !== 'quiz' || !(parts.length === 5 || parts.length === 6)) return errorResponse('Not Found', 404);
    const id = parts[4];
    if (!UUID_RE.test(id)) return errorResponse('id must be a uuid', 400);

    const makeDb = deps.makeClient || ((token) => createClient(env.SUPABASE_URL, env.SUPABASE_ANON_KEY, {
        global: { headers: { Authorization: `Bearer ${token}` } },
        auth: { persistSession: false, autoRefreshToken: false },
    }));
    const db = makeDb(auth.token);

    if (parts.length === 5 && request.method === 'GET') return getQuiz(db, id);
    if (parts.length === 6 && parts[5] === 'unpublish' && request.method === 'POST') return unpublish(request, db, id);
    return errorResponse('Not Found', 404);
}

async function getQuiz(db, id) {
    const q = await db.from('quizzes').select('id, title, status, hidden_reason').eq('id', id).maybeSingle();
    if (q.error) return errorResponse(q.error.message, 500);
    if (!q.data) return errorResponse('Quiz not found', 404);
    const kids = await db.from('quiz_questions').select('id, video_id, start_time, end_time, answer, options').eq('quiz_id', id)
        .order('created_at', { ascending: true }).order('id', { ascending: true });
    if (kids.error) return errorResponse(kids.error.message, 500);
    const { title, status, hidden_reason } = q.data;
    return jsonResponse({ id: q.data.id, title, status, hidden_reason: hidden_reason ?? null, questions: (kids.data || []).map((k) => ({ id: k.id, video_id: k.video_id, start_time: k.start_time, end_time: k.end_time, answer: k.answer, options: k.options })) });
}

async function unpublish(request, db, id) {
    let body = null;
    try { body = JSON.parse(await request.text()); } catch { /* reason 검사에서 걸러진다 */ }
    const reason = body && typeof body.reason === 'string' ? body.reason.trim() : '';
    if (!reason) return errorResponse('reason is required', 400);

    const cur = await db.from('quizzes').select('id, status').eq('id', id).maybeSingle();
    if (cur.error) return errorResponse(cur.error.message, 500);
    if (!cur.data) return errorResponse('Quiz not found', 404);
    if (cur.data.status !== 'published') return errorResponse(`Quiz is ${cur.data.status}, not published`, 409);

    // 조건부 업데이트: 그 사이 상태가 바뀌었으면 0행 → 409
    const { data, error } = await db.from('quizzes')
        .update({ status: 'hidden', hidden_reason: `p5:${reason}`.slice(0, 200) })
        .eq('id', id).eq('status', 'published').select('id');
    if (error) return errorResponse(error.message, 500);
    if (!data || data.length === 0) return errorResponse('Quiz is no longer published', 409);
    return jsonResponse({ id, status: 'hidden' });
}
