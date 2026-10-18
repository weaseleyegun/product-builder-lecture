// peek_quiz.mjs - 제목 일부로 퀴즈를 찾아 앞쪽 문제 6개(정답·영상/사진·보기)를 보여 준다. 관리자 로그인 필요(.dev.vars).
//   node scripts/peek_quiz.mjs "애니 엔딩곡" "J-POP"
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
dotenv.config({ path: '.dev.vars', quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
for (const frag of process.argv.slice(2)) {
    const { data: qs } = await sb.from('quizzes').select('id,title,description,reveal_mode').eq('status', 'published').ilike('title', `%${frag}%`);
    for (const q of qs || []) {
        const { data: rows } = await sb.from('quiz_questions').select('answer,video_id,start_time,end_time,question_text,options').eq('quiz_id', q.id).limit(6);
        console.log('##', q.title, '| mode', q.reveal_mode);
        console.log('   desc:', (q.description || '').slice(0, 120));
        for (const r of rows || []) console.log('   -', r.answer, '|', r.video_id, r.start_time, r.end_time, '|', r.question_text, '|', (r.options || []).map((o) => o.text).join(' / '));
    }
}
