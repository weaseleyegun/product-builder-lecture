// audit_content.mjs - 공개/초안 콘텐츠 전수 점검(읽기 전용).
//   node scripts/audit_content.mjs [--yt]   --yt: 모든 YouTube 영상을 oEmbed로 확인(느림, 캐시 docs/private/yt-audit.json)
// 점검: 제목·설명 길이, 썸네일, 보기 4개/정답 일치, 이미지 URL 응답, YouTube 영상 제목 ↔ 정답 대조(의심 항목만 출력).

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { normalizeText } from '../src/quality/constants.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { error: le } = await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
if (le) { console.error('login failed'); process.exit(1); }
const doYt = process.argv.includes('--yt');
const CACHE = join(root, 'docs', 'private', 'yt-audit.json');
const ytCache = existsSync(CACHE) ? JSON.parse(readFileSync(CACHE, 'utf8')) : {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const quizzes = [];
for (let from = 0; ; from += 500) {
    const { data, error } = await sb.from('quizzes').select('id,title,description,status,source,reveal_mode,thumbnail_url').in('status', ['published', 'draft']).order('created_at').range(from, from + 499);
    if (error) throw error;
    quizzes.push(...data);
    if (data.length < 500) break;
}
const qs = [];
for (let from = 0; ; from += 1000) {
    const { data, error } = await sb.from('quiz_questions').select('id,quiz_id,answer,options,video_id,start_time,end_time,question_text,explanation').range(from, from + 999);
    if (error) throw error;
    qs.push(...data);
    if (data.length < 1000) break;
}
const byQuiz = new Map();
for (const q of qs) { if (!byQuiz.has(q.quiz_id)) byQuiz.set(q.quiz_id, []); byQuiz.get(q.quiz_id).push(q); }

const issues = [];
const add = (q, msg) => issues.push(`[${q.status}] ${q.title.slice(0, 30)} :: ${msg}`);

// 이미지 URL 응답 확인 (중복 제거, 동시 6개)
const imageUrls = new Set();
for (const qz of quizzes) for (const q of byQuiz.get(qz.id) || []) if (q.video_id && q.video_id.startsWith('http')) imageUrls.add(q.video_id);
const imgStatus = new Map();
{
    const list = [...imageUrls]; let i = 0;
    await Promise.all(Array.from({ length: 6 }, async () => {
        while (i < list.length) {
            const u = list[i++];
            try { const r = await fetch(u, { method: 'GET', headers: { range: 'bytes=0-64' } }); imgStatus.set(u, { s: r.status, t: r.headers.get('content-type') || '' }); } catch (e) { imgStatus.set(u, { s: 0, t: String(e.message) }); }
        }
    }));
}

// YouTube oEmbed
const ytIds = new Set();
for (const qz of quizzes) for (const q of byQuiz.get(qz.id) || []) if (q.video_id && !q.video_id.startsWith('http')) ytIds.add(q.video_id);
if (doYt) {
    const todo = [...ytIds].filter((id) => !ytCache[id]);
    console.log(`YouTube 확인 ${todo.length}/${ytIds.size}`);
    let n = 0;
    await Promise.all(Array.from({ length: 4 }, async (_, w) => {
        for (let k = w; k < todo.length; k += 4) {
            const id = todo[k];
            try {
                const r = await fetch('https://www.youtube.com/oembed?format=json&url=' + encodeURIComponent('https://www.youtube.com/watch?v=' + id));
                ytCache[id] = r.status === 200 ? { ok: true, ...(await r.json().then((j) => ({ title: j.title, author: j.author_name }))) } : { ok: false, status: r.status };
            } catch (e) { ytCache[id] = { ok: false, status: 0 }; }
            if (++n % 50 === 0) writeFileSync(CACHE, JSON.stringify(ytCache));
            await sleep(120);
        }
    }));
    writeFileSync(CACHE, JSON.stringify(ytCache));
}

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
function walk(node, out) { if (!node || typeof node !== 'object') return; if (node.videoRenderer && node.videoRenderer.videoId) out.push(node.videoRenderer.videoId); for (const k of Object.keys(node)) walk(node[k], out); }
async function topIds(query) {
    const r = await fetch('https://www.youtube.com/results?search_query=' + encodeURIComponent(query) + '&hl=ko&gl=KR', { headers: { 'user-agent': UA, 'accept-language': 'ko-KR,ko;q=0.9' }, signal: AbortSignal.timeout(15000) });
    const m = (await r.text()).match(/var ytInitialData = (\{.*?\});<\/script>/s);
    if (!m) throw new Error('no data');
    const ids = []; walk(JSON.parse(m[1]), ids); return ids.slice(0, 12);
}
const doSearch = process.argv.includes('--search');
const flagged = [];
const tokens = (s) => normalizeText(s);
for (const qz of quizzes) {
    const kids = byQuiz.get(qz.id) || [];
    if (qz.title.length < 8 || qz.title.length > 60) add(qz, `제목 길이 ${qz.title.length}`);
    if (!qz.description || qz.description.length < 250) add(qz, `설명 짧음 ${qz.description ? qz.description.length : 0}`);
    if (qz.status === 'published' && !qz.thumbnail_url) { /* thumbnail_data 가능 */ }
    if (kids.length < 6) add(qz, `문제 ${kids.length}개`);
    const seenAns = new Set();
    for (const q of kids) {
        const tag = `Q(${(q.answer || '').slice(0, 24)})`;
        const opts = Array.isArray(q.options) ? q.options : [];
        if (!q.answer || !q.answer.trim()) add(qz, `${tag} 빈 정답`);
        if (opts.length !== 4) add(qz, `${tag} 보기 ${opts.length}개`);
        else {
            const texts = opts.map((o) => tokens(o.text));
            if (new Set(texts).size !== 4) add(qz, `${tag} 보기 중복`);
            const cor = opts.filter((o) => o.isCorrect === true);
            if (cor.length !== 1) add(qz, `${tag} 정답 보기 ${cor.length}개`);
            else if (tokens(cor[0].text) !== tokens(q.answer)) add(qz, `${tag} 정답≠정답보기(${cor[0].text})`);
        }
        if (/^[A-D]( \d+)?$/.test(q.answer || '')) add(qz, `${tag} 글자 정답`);
        if (seenAns.has(tokens(q.answer))) add(qz, `${tag} 정답 중복`); seenAns.add(tokens(q.answer));
        if (/[A-Za-z]{3,}/.test(q.answer || '') && qz.reveal_mode) add(qz, `${tag} 영문 정답(이미지 퀴즈)`);
        if (q.video_id && q.video_id.startsWith('http')) {
            const st = imgStatus.get(q.video_id);
            if (!st || st.s >= 400 || st.s === 0 || !/image|octet/.test(st.t)) add(qz, `${tag} 이미지 오류 ${st ? st.s + ' ' + st.t : '?'}`);
        } else if (q.video_id) {
            const y = ytCache[q.video_id];
            if (doYt) {
                if (!y || !y.ok) add(qz, `${tag} YouTube 재생 불가(${y ? y.status : '?'}) ${q.video_id}`);
                else {
                    const title = tokens((y.title || '') + ' ' + (y.author || ''));
                    const parts = (q.answer || '').split(' - ');
                    const song = tokens(parts.length > 1 ? parts.slice(1).join(' - ').replace(/\(.*?\)/g, '') : q.answer.replace(/\(.*?\)/g, ''));
                    const artist = tokens(parts[0]);
                    if (song.length >= 2 && !title.includes(song) && !(artist.length >= 2 && title.includes(artist))) {
                        if (doSearch) flagged.push({ qz, q, tag, y }); else add(qz, `${tag} 영상 불일치? [${y.author}] ${y.title}`);
                    }
                }
            }
            if (q.end_time - q.start_time < 3) add(qz, `${tag} 클립 길이 ${q.end_time - q.start_time}초`);
        } else if (!q.question_text) add(qz, `${tag} 미디어·질문 없음`);
    }
}
if (doSearch) {
    console.log(`검색 대조 ${flagged.length}건`);
    let fi = 0;
    for (const f of flagged) {
        if (++fi % 25 === 0) console.error(`  검색 ${fi}/${flagged.length}`);
        const query = (f.q.answer || '').replace(/\(.*?\)/g, ' ').replace(/ - /g, ' ');
        try {
            const ids = await topIds(query);
            if (!ids.includes(f.q.video_id)) add(f.qz, `${f.tag} 영상 불일치(검색 상위에 없음) [${f.y.author}] ${f.y.title}  id=${f.q.id}`);
        } catch (e) { add(f.qz, `${f.tag} 검색 실패 ${e.message}`); }
        await sleep(350);
    }
}
console.log(`퀴즈 ${quizzes.length}개 / 문제 ${qs.length}개 / 이미지 ${imageUrls.size}장 / 영상 ${ytIds.size}개`);
console.log(issues.length ? issues.join('\n') : '문제 없음');
console.log(`\n이슈 ${issues.length}건`);
