// index.js - Main Cloudflare Worker entry point (Router)

import { createClient } from '@supabase/supabase-js';
import { handleOptions, jsonResponse, errorResponse, corsHeaders } from './helpers/cors.js';
import { handleDailyQuiz, handleQuizPlay, handleQuizResult } from './routes/quiz.js';
import { handleWorldcups, handleWorldcupPlay } from './routes/worldcup.js';
import { handleUserCreatedQuiz, handleUserCreatedContent } from './routes/ugc.js';
import { handleUpdateQuiz, handleUpdateWorldcup, handleDeleteQuiz, handleDeleteWorldcup } from './routes/admin.js';
import { handleSitemap } from './helpers/sitemap.js';
import { handlePlayStart } from './routes/play.js';
import { handleThumbnail } from './routes/thumb.js';
import { handleDrafts } from './routes/drafts.js';
import { handleAdminRefStats } from './routes/admin_stats.js';
import { handleAdminContent } from './routes/admin_content.js';
import { handleAliases } from './routes/aliases.js';
import { handleDailyPick } from './routes/daily.js';
import { handleBalanceGames, handleBalancePlay, handleBalanceVote, handleBalanceBuild, handleBalanceSummary, handleBalanceAdmin } from './routes/balance.js';

export default {
    async fetch(request, env, ctx) {
        const url = new URL(request.url);

        // Handle CORS preflight
        if (request.method === "OPTIONS") {
            return handleOptions();
        }

        // Validate environment variables
        if (!env.SUPABASE_URL || !env.SUPABASE_ANON_KEY) {
            return errorResponse("Supabase credentials are not configured.");
        }

        // Initialize Supabase client
        const supabase = createClient(env.SUPABASE_URL, env.SUPABASE_ANON_KEY);

        // Route matching
        const path = url.pathname;
        const method = request.method;

        if (path === '/api/sitemap' && method === 'GET') {
            return handleSitemap(supabase);
        }
        if (path === '/api/config' && method === 'GET') {
            return jsonResponse({
                SUPABASE_URL: env.SUPABASE_URL,
                SUPABASE_ANON_KEY: env.SUPABASE_ANON_KEY
            });
        }
        if (path.startsWith('/api/thumb/') && method === 'GET') {
            return handleThumbnail(url, supabase);
        }
        if (path === '/api/play-start' && method === 'POST') {
            return handlePlayStart(request, supabase);
        }
        if (path === '/api/daily-pick' && method === 'GET') {
            return handleDailyPick(supabase);
        }
        if (path === '/api/daily-quiz' && method === 'GET') {
            return handleDailyQuiz(url, supabase);
        }
        if (path === '/api/quiz-play' && method === 'GET') {
            return handleQuizPlay(url, supabase);
        }
        if (path === '/api/worldcups' && method === 'GET') {
            return handleWorldcups(url, supabase);
        }
        if (path === '/api/worldcup-play' && method === 'GET') {
            return handleWorldcupPlay(url, supabase);
        }
        if (path === '/api/balance-games' && method === 'GET') {
            return handleBalanceGames(url, supabase);
        }
        if (path === '/api/balance-play' && method === 'GET') {
            return handleBalancePlay(url, supabase);
        }
        if (path === '/api/balance-vote' && method === 'POST') {
            return handleBalanceVote(request, supabase);
        }
        if (path === '/api/balance-build' && method === 'POST') {
            return handleBalanceBuild(request, supabase);
        }
        if (path === '/api/balance-summary' && method === 'GET') {
            return handleBalanceSummary(url, supabase);
        }
        if (path === '/api/admin/balance' || path.startsWith('/api/admin/balance/')) {
            return handleBalanceAdmin(request, url, supabase, env);
        }
        if (path === '/api/user-created-content' && method === 'POST') {
            return handleUserCreatedContent(request, supabase, env);
        }
        if (path === '/api/user-created-quiz' && method === 'POST') {
            return handleUserCreatedQuiz(request, supabase, env);
        }
        if (path === '/api/quiz-result' && method === 'POST') {
            // 정답률 통계 함수는 서버 전용 키로만 부른다(공개 키로는 실행 권한 없음). 키는 Worker 비밀값이며 응답에 절대 넣지 않는다.
            const statsClient = env.SUPABASE_SERVICE_ROLE_KEY
                ? createClient(env.SUPABASE_URL, env.SUPABASE_SERVICE_ROLE_KEY, { auth: { persistSession: false, autoRefreshToken: false } })
                : null;
            return handleQuizResult(request, supabase, statsClient);
        }
        if (path === '/api/admin/drafts' || path.startsWith('/api/admin/drafts/')) {
            return handleDrafts(request, url, supabase, env);
        }
        if (path === '/api/admin/stats/ref' && method === 'GET') {
            return handleAdminRefStats(request, supabase, env);
        }
        if (path.startsWith('/api/admin/content/')) {
            return handleAdminContent(request, supabase, env, path);
        }
        if (path === '/api/admin/aliases/apply') {
            return handleAliases(request, url, supabase, env);
        }
        if (path.startsWith('/api/admin/quiz/')) {
            if (method === 'PUT') return handleUpdateQuiz(request, url, supabase, env);
            if (method === 'DELETE') return handleDeleteQuiz(request, url, supabase, env);
        }
        if (path.startsWith('/api/admin/worldcup/')) {
            if (method === 'PUT') return handleUpdateWorldcup(request, url, supabase, env);
            if (method === 'DELETE') return handleDeleteWorldcup(request, url, supabase, env);
        }

        // Root health check
        if (path === '/') {
            return new Response("Quiz Platform API is running! Access /api/daily-quiz for data.", {
                status: 200,
                headers: corsHeaders
            });
        }

        // 404 for unmatched routes
        return errorResponse("Not Found: " + path, 404);
    }
};
