// admin_auth.js - 관리자 JWT 인증 공용 함수 (drafts.js, admin_content.js 가 함께 쓴다)
import { errorResponse } from '../helpers/cors.js';

export async function authenticateAdmin(request, supabase, env) {
    const header = request.headers.get('Authorization') || '';
    const token = header.startsWith('Bearer ') ? header.slice(7).trim() : null;
    if (!token) return { err: errorResponse('Authorization header missing', 401) };

    const { data, error } = await supabase.auth.getUser(token);
    if (error || !data || !data.user) return { err: errorResponse('Invalid or expired token', 401) };
    if (data.user.email !== (env.ADMIN_EMAIL || 'agent@quizrank.com')) return { err: errorResponse('Admin only', 403) };
    return { token, user: data.user };
}
