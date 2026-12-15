// alias_targets.mjs - 별칭 보강 대상 곡을 DB에서 읽어 docs/private/alias_targets.json 으로 내보낸다.
//   node scripts/alias_targets.mjs
// 공개 읽기(anon key, 로그인 없음)만 쓴다: 공개 퀴즈의 영상 문제만 보인다. 관리자 비밀번호는 쓰지 않는다.
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { groupSongs, knownTitles, videoRows } from './lib/alias_targets.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { SUPABASE_URL, SUPABASE_ANON_KEY } = process.env;
if (!SUPABASE_URL || !SUPABASE_ANON_KEY) { console.error('.dev.vars 에 SUPABASE_URL / SUPABASE_ANON_KEY 가 필요합니다.'); process.exit(1); }
const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });

const PAGE = 1000;
const rows = [];
for (let from = 0; ; from += PAGE) {
    const { data, error } = await sb.from('quiz_questions')
        .select('id,quiz_id,answer,video_id,options')
        .not('video_id', 'is', null)
        .neq('is_embeddable', false)
        .order('id', { ascending: true })
        .range(from, from + PAGE - 1);
    if (error) { console.error('조회 실패:', error.message); process.exit(1); }
    rows.push(...data);
    if (data.length < PAGE) break;
}

// 영상 점검용: 읽은 행의 quiz_id 로 퀴즈 제목을 읽는다.
const quizTitles = new Map();
const quizIds = [...new Set(rows.map((r) => r.quiz_id))];
for (let i = 0; i < quizIds.length; i += PAGE) {
    const { data, error } = await sb.from('quizzes').select('id,title').in('id', quizIds.slice(i, i + PAGE));
    if (error) { console.error('퀴즈 조회 실패:', error.message); process.exit(1); }
    for (const q of data) quizTitles.set(q.id, q.title);
}

const songs = groupSongs(rows);
const out = join(root, 'docs', 'private', 'alias_targets.json');
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, JSON.stringify({ generated_at: new Date().toISOString(), count: songs.length, songs, known_titles: knownTitles(rows), videos: videoRows(rows, quizTitles) }, null, 1));

const byPriority = { 0: 0, 1: 0, 2: 0 };
for (const s of songs) byPriority[s.priority]++;
console.log(`영상 문제 ${rows.length}행 → 대상 곡 ${songs.length}개 (priority 0: ${byPriority[0]}, 1: ${byPriority[1]}, 2: ${byPriority[2]})`);
console.log('저장:', out);
