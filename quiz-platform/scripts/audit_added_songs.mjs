// audit_added_songs.mjs - extend_content.mjs 로 덧붙인 노래 문제를 '엄격 검사'(video_quality.strictMatch)로 다시 점검한다.
//   node scripts/audit_added_songs.mjs [--sql]    실패한 행을 목록으로 보여 주고, --sql 이면 삭제 SQL(관리자 계정은 API 삭제 불가)을 출력한다.
// 정답 "가수 - 곡명" 과 캐시(docs/private/yt-cache.json)에 남은 영상 제목·채널을 비교한다.
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { strictMatch, videoQuality } from './lib/video_quality.mjs';
import { ALIAS } from '../content/song_extend/_alias.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });

const cache = JSON.parse(readFileSync(join(root, 'docs', 'private', 'yt-cache.json'), 'utf8'));
const byId = {};
for (const [k, v] of Object.entries(cache)) if (v && v.id) { const [a, ...t] = k.split(' | '); (byId[v.id] = byId[v.id] || []).push({ artist: a, title: t.join(' | '), v }); }
const log = JSON.parse(readFileSync(join(root, 'docs', 'private', 'extend-log.json'), 'utf8')).filter((e) => !e.rolledBack && /^(songs_|years_)/.test(e.set));
const DENY = /^(승리|김호중|유승준|MC몽|휘성|탑|정준영|최종훈|Chris Brown|R\. ?Kelly|Kanye West|Ye|XXXTENTACION|Tory Lanez|Diddy|Marilyn Manson)$/i;

const bad = [];
let total = 0, noCache = 0;
for (const e of log) {
    for (let i = 0; i < e.ids.length; i += 100) {
        const { data } = await sb.from('quiz_questions').select('id,answer,video_id,explanation').in('id', e.ids.slice(i, i + 100));
        for (const r of data || []) {
            total++;
            const cands = byId[r.video_id];
            // 발매 연도 퀴즈는 정답이 연도라서 해설("가수 - 곡명은(는) …")에서 가수·곡명을 가져온다
            let artist, song;
            if (/^\d{4}$/.test(r.answer)) { const m = String(r.explanation || '').match(/^(.+?) - (.+?)은\(는\) \d{4}년/); if (!m) continue; [artist, song] = [m[1], m[2]]; }
            else { const m = r.answer.match(/^(.+?) - (.+)$/); if (!m) continue; [artist, song] = [m[1], m[2]]; }
            const entry = cands && (cands.find((c) => c.artist === artist && c.title === song) || cands[0]);
            if (!entry) { noCache++; continue; }
            if (DENY.test(artist)) { bad.push({ id: r.id, quiz: e.title, answer: `${artist} - ${song}`, why: '제외 가수', vid: entry.v.title }); continue; }
            if (videoQuality(entry.v, artist, ALIAS[artist]) < 0) { bad.push({ id: r.id, quiz: e.title, answer: `${artist} - ${song}`, why: '팬/해설 영상', vid: entry.v.title }); continue; }
            const m = strictMatch(entry.v, artist, song, ALIAS[artist]);
            if (!m.ok) bad.push({ id: r.id, quiz: e.title, answer: `${artist} - ${song}`, why: m.why, vid: entry.v.title + ' | ' + entry.v.channel });
        }
    }
}
console.log(`점검 ${total}행 (캐시에 없는 행 ${noCache}) → 의심 ${bad.length}행`);
const byWhy = {};
for (const b of bad) { const k = b.why.split(':')[0]; byWhy[k] = (byWhy[k] || 0) + 1; }
console.log(byWhy);
for (const b of bad) console.log(`- [${b.quiz.slice(0, 14)}] ${b.answer}  ⇐ ${b.vid.slice(0, 90)}   (${b.why})`);
writeFileSync(join(root, 'docs', 'private', 'audit-bad.json'), JSON.stringify(bad, null, 1));
if (process.argv.includes('--sql')) console.log(`\ndelete from quiz_questions where id in (${bad.map((b) => `'${b.id}'`).join(',')});`);
