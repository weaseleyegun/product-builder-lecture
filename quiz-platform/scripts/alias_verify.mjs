// alias_verify.mjs - 한 batch 로 반영된 별칭이 운영 DB·운영 채점기에서 의도대로 동작하는지 확인한다(읽기 전용).
//   node scripts/alias_verify.mjs <batch_id>
// stdout: JSON 한 줄 {"batch_id","checked","failed":[{"question_id","problems"}]}. 실패가 있으면 exit 1.
// alias_changes 는 관리자만 읽을 수 있어 .dev.vars 의 관리자 계정으로 로그인한다(비밀값은 출력하지 않는다).
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { fetchAllPages, verifyChange } from './lib/alias_verify.mjs';

const batchId = process.argv[2];
if (!batchId || !/^[A-Za-z0-9_-]{6,64}$/.test(batchId)) { console.error('사용: node scripts/alias_verify.mjs <batch_id>'); process.exit(2); }

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
if (!SUPABASE_URL || !SUPABASE_ANON_KEY || !ADMIN_EMAIL || !ADMIN_PASSWORD) { console.error('.dev.vars 에 SUPABASE_URL / SUPABASE_ANON_KEY / ADMIN_EMAIL / ADMIN_PASSWORD 가 필요합니다.'); process.exit(1); }
const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { data: auth, error: loginError } = await sb.auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
if (loginError || !auth || !auth.session) { console.error('관리자 로그인 실패'); process.exit(1); }

let logs;
try {
    // id 로 순서를 한 번 더 고정해야 페이지 사이에 행이 빠지거나 겹치지 않는다.
    logs = await fetchAllPages((from, to) => sb.from('alias_changes').select('question_id,prev_options,created_at')
        .eq('batch_id', batchId).order('created_at', { ascending: true }).order('id', { ascending: true }).range(from, to));
} catch (e) { console.error('alias_changes 조회 실패:', e.message); process.exit(1); }

// 문제마다 이 batch 의 첫 변경 전 상태와 비교한다(같은 batch 를 다시 반영해도 처음 상태 기준).
const firstPrev = new Map();
for (const l of logs) if (!firstPrev.has(l.question_id)) firstPrev.set(l.question_id, l.prev_options);

const quizCache = new Map();
const failed = [];
for (const [questionId, prevOptions] of firstPrev) {
    const { data: rows, error: e1 } = await sb.from('quiz_questions').select('id,quiz_id,options').eq('id', questionId);
    if (e1) { console.error('quiz_questions 조회 실패:', e1.message); process.exit(1); }
    if (!rows.length) { failed.push({ question_id: questionId, problems: ['question_missing'] }); continue; }
    const q = rows[0];
    if (!quizCache.has(q.quiz_id)) {
        const { data: qs, error: e2 } = await sb.from('quiz_questions').select('id,options').eq('quiz_id', q.quiz_id);
        if (e2) { console.error('quiz_questions 조회 실패:', e2.message); process.exit(1); }
        quizCache.set(q.quiz_id, qs);
    }
    const r = verifyChange({ questionId, prevOptions, liveOptions: q.options, quizRows: quizCache.get(q.quiz_id) });
    if (!r.ok) failed.push({ question_id: questionId, problems: r.problems });
}
console.log(JSON.stringify({ batch_id: batchId, checked: firstPrev.size, failed }));
process.exit(failed.length ? 1 : 0);
