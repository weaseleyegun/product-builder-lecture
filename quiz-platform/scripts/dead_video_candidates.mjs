// dead_video_candidates.mjs - 재생 불가(oEmbed 실패) 영상이 걸린 문제마다 대체 영상 후보를 검색해 출력한다(읽기 전용).
//   node scripts/dead_video_candidates.mjs > candidates.txt
// 먼저 `node scripts/audit_content.mjs --yt` 로 docs/private/yt-audit.json 캐시를 채워 두어야 한다.
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const cache = JSON.parse(readFileSync(join(root, 'docs', 'private', 'yt-audit.json'), 'utf8'));
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
function walk(node, out) { if (!node || typeof node !== 'object') return; if (node.videoRenderer && node.videoRenderer.videoId) out.push(node.videoRenderer); for (const k of Object.keys(node)) walk(node[k], out); }
async function search(q) {
    const r = await fetch('https://www.youtube.com/results?search_query=' + encodeURIComponent(q) + '&hl=ko&gl=KR', { headers: { 'user-agent': UA, 'accept-language': 'ko-KR,ko;q=0.9' } });
    const m = (await r.text()).match(/var ytInitialData = (\{.*?\});<\/script>/s);
    const vr = []; walk(JSON.parse(m[1]), vr);
    return vr.slice(0, 6).map((v) => {
        const len = (v.lengthText && v.lengthText.simpleText) || '';
        const parts = len.split(':').map(Number);
        const dur = parts.some(Number.isNaN) || !parts.length ? 0 : parts.reduce((a, b) => a * 60 + b, 0);
        return { id: v.videoId, dur, title: (v.title.runs || []).map((x) => x.text).join(''), ch: (v.ownerText && v.ownerText.runs[0].text) || '' };
    });
}
const dead = new Set(Object.entries(cache).filter(([, v]) => !v.ok).map(([k]) => k));
const rows = [];
for (let from = 0; ; from += 1000) {
    const { data } = await sb.from('quiz_questions').select('id,quiz_id,answer,video_id,start_time,end_time').range(from, from + 999);
    rows.push(...data);
    if (data.length < 1000) break;
}
const { data: quizzes } = await sb.from('quizzes').select('id,title,status').in('status', ['published', 'draft']);
const qmap = new Map(quizzes.map((q) => [q.id, q]));
const targets = rows.filter((r) => dead.has(r.video_id) && qmap.has(r.quiz_id));
const seen = new Map();
for (const r of targets) {
    const qz = qmap.get(r.quiz_id);
    const key = r.answer;
    if (!seen.has(key)) {
        const query = r.answer.replace(/\(.*?\)/g, ' ').replace(/ - /g, ' ');
        let c = []; try { c = await search(query + ' official'); } catch (e) { c = []; }
        seen.set(key, c); await sleep(400);
    }
    console.log(`\n# ${r.id} | ${qz.title.slice(0, 20)} | ${r.answer} | dead=${r.video_id} t=${r.start_time}-${r.end_time}`);
    seen.get(key).forEach((v, i) => console.log(`   ${i + 1}) ${v.id} ${Math.floor(v.dur / 60)}:${String(v.dur % 60).padStart(2, '0')} [${v.ch}] ${v.title}`));
}
console.log(`\n총 ${targets.length}문제`);
