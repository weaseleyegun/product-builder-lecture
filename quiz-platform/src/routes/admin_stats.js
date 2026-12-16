// admin_stats.js - GET /api/admin/stats/ref : 유입 출처(ref)별 최근 7일·28일 플레이 수와 고유 세션 수 (관리자 전용)
//
//   → 200 {generated_at, rows:[{ref, plays7, sessions7, plays28, sessions28}]}   (ref 가 비어 있으면 "(none)")
//
// play_events 는 RLS 정책이 관리자에게만 읽기를 허용하므로 drafts.js 처럼 관리자 JWT 를 실은 클라이언트로 읽는다.

import { createClient } from '@supabase/supabase-js';
import { jsonResponse, errorResponse } from '../helpers/cors.js';
import { authenticateAdmin } from './admin_auth.js';

const PAGE = 1000;       // PostgREST 기본 max_rows (페이징 순서는 기본키 전체로 고정한다)
const MAX_PAGES = 100;

// KST(Asia/Seoul) 기준 오늘 날짜 'YYYY-MM-DD'
export function kstToday(now = new Date()) {
    return new Date(now.getTime() + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

function shiftDay(day, delta) {
    const d = new Date(day + 'T00:00:00Z');
    d.setUTCDate(d.getUTCDate() + delta);
    return d.toISOString().slice(0, 10);
}

export async function handleAdminRefStats(request, supabase, env, deps = {}) {
    const auth = await authenticateAdmin(request, supabase, env);
    if (auth.err) return auth.err;

    const makeDb = deps.makeClient || ((token) => createClient(env.SUPABASE_URL, env.SUPABASE_ANON_KEY, {
        global: { headers: { Authorization: `Bearer ${token}` } },
        auth: { persistSession: false, autoRefreshToken: false },
    }));
    const db = makeDb(auth.token);
    const now = deps.now ? deps.now() : new Date();
    const today = kstToday(now);
    const from7 = shiftDay(today, -6);
    const from28 = shiftDay(today, -27);

    const groups = new Map();
    for (let page = 0; page < MAX_PAGES; page++) {
        const { data, error } = await db.from('play_events').select('ref, day, session_hash')
            .gte('day', from28).order('day').order('content_type').order('content_id').order('session_hash')
            .range(page * PAGE, page * PAGE + PAGE - 1);
        if (error) return errorResponse(error.message, 500);
        const rows = data || [];
        for (const r of rows) {
            if (!(r.day >= from28)) continue;
            const key = r.ref || '(none)';
            let g = groups.get(key);
            if (!g) { g = { plays7: 0, plays28: 0, s7: new Set(), s28: new Set() }; groups.set(key, g); }
            g.plays28++; g.s28.add(r.session_hash);
            if (r.day >= from7) { g.plays7++; g.s7.add(r.session_hash); }
        }
        if (rows.length < PAGE) break;
    }

    const out = [...groups.entries()]
        .map(([ref, g]) => ({ ref, plays7: g.plays7, sessions7: g.s7.size, plays28: g.plays28, sessions28: g.s28.size }))
        .sort((a, b) => b.plays28 - a.plays28 || a.ref.localeCompare(b.ref));
    return jsonResponse({ generated_at: now.toISOString(), rows: out });
}
