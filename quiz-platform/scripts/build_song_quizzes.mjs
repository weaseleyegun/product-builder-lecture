// build_song_quizzes.mjs - content/song_quizzes.mjs 의 곡 목록에서 YouTube 영상을 찾아 검증하고, 노래 맞추기 퀴즈 "초안"을 만든다.
//
// 사용:
//   node scripts/build_song_quizzes.mjs resolve [--only=key]      곡마다 YouTube 검색 → 영상 ID 후보를 캐시(docs/private/yt-cache.json)에 저장
//   node scripts/build_song_quizzes.mjs report                    곡별 매칭 결과(채택/약한 매칭/실패) 출력
//   node scripts/build_song_quizzes.mjs build [--dry] [--only=key] [--allow-weak]   검증 후 초안 제출(--dry 는 검증만)
//
// - 영상은 공개 YouTube 검색 결과 페이지에서 ID만 읽는다(API 키 불필요). 임베드 가능 여부는 oEmbed로 확인한다.
// - 제목에 곡명이 들어 있고, 가수명도 제목/채널에 있는 영상만 "채택". 곡명만 맞으면 "약한 매칭"(기본 제외).
// - 라이브/커버/리액션/노래방/반주/슬로우드 등은 제외한다.

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { SONG_QUIZZES } from '../content/song_quizzes.mjs';
import { SONG_QUIZZES_B } from '../content/song_quizzes_b.mjs';
import { SONG_QUIZZES_C } from '../content/song_quizzes_c.mjs';
import { SONG_QUIZZES_D } from '../content/song_quizzes_d.mjs';
import { validateQuizDraft } from '../src/quality/validate.js';
import { normalizeText, isBlocked } from '../src/quality/constants.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const CACHE = join(root, 'docs', 'private', 'yt-cache.json');
const API = process.env.QUIZRANK_API || 'https://quiz-platform-worker.rlaehrjs03.workers.dev';
const args = process.argv.slice(2);
const cmd = args[0];
const onlyArg = (args.find((a) => a.startsWith('--only=')) || '').slice(7);
const dry = args.includes('--dry');
const allowWeak = args.includes('--allow-weak');
const quizzes = [...SONG_QUIZZES, ...SONG_QUIZZES_B, ...SONG_QUIZZES_C, ...SONG_QUIZZES_D].filter((q) => !onlyArg || q.key === onlyArg);

const cache = existsSync(CACHE) ? JSON.parse(readFileSync(CACHE, 'utf8')) : {};
const save = () => { mkdirSync(dirname(CACHE), { recursive: true }); writeFileSync(CACHE, JSON.stringify(cache, null, 1)); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const keyOf = (artist, title) => `${artist} | ${title}`;

// ── YouTube 검색 ───────────────────────────────────────────
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
function walk(node, out) {
    if (!node || typeof node !== 'object') return;
    if (node.videoRenderer && node.videoRenderer.videoId) out.push(node.videoRenderer);
    for (const k of Object.keys(node)) walk(node[k], out);
}
async function searchYouTube(query) {
    const res = await fetch('https://www.youtube.com/results?search_query=' + encodeURIComponent(query) + '&hl=ko&gl=KR', { headers: { 'user-agent': UA, 'accept-language': 'ko-KR,ko;q=0.9' } });
    if (!res.ok) throw new Error('search ' + res.status);
    const html = await res.text();
    const m = html.match(/var ytInitialData = (\{.*?\});<\/script>/s);
    if (!m) throw new Error('no ytInitialData');
    const vr = []; walk(JSON.parse(m[1]), vr);
    return vr.slice(0, 10).map((v) => {
        const len = (v.lengthText && v.lengthText.simpleText) || '';
        const parts = len.split(':').map(Number);
        const dur = parts.some(Number.isNaN) || !parts.length ? 0 : parts.reduce((a, b) => a * 60 + b, 0);
        return {
            id: v.videoId,
            title: (v.title && v.title.runs ? v.title.runs.map((r) => r.text).join('') : '') || '',
            channel: (v.ownerText && v.ownerText.runs && v.ownerText.runs[0].text) || '',
            dur,
        };
    });
}

// ── 후보 채점 ──────────────────────────────────────────────
const BAD = /\b(live|cover|reaction|karaoke|instrumental|8d|slowed|sped|speed up|remix|mashup|shorts|nightcore|tutorial|dance practice|fancam|1 hour|10 hours|reverb|piano|guitar|acoustic|ost compilation|playlist|medley|full album)\b|라이브|커버|리액션|노래방|반주|inst\.|슬로우|안무|직캠|연습|플레이리스트|메들리|모음|1시간|\bmr\b|앨범 전곡|무대|콘서트|fancam|stage|performance|직관|reaction/i;
function score(c, artist, title) {
    const t = normalizeText(c.title), ch = normalizeText(c.channel);
    const nt = normalizeText(title), na = normalizeText(artist);
    const titleOk = nt.length >= 2 && t.includes(nt);
    const artistOk = na.length < 2 ? true : (t.includes(na) || ch.includes(na));
    let s = 0;
    if (titleOk) s += 3;
    if (artistOk) s += 2;
    if (/official|m\/v|\bmv\b|뮤직비디오|audio|topic|vevo/i.test(c.title + ' ' + c.channel)) s += 1;
    if (BAD.test(c.title)) s -= 6;
    if (c.dur < 100 || c.dur > 420) s -= 6;
    return { s, titleOk, artistOk };
}
function pick(cands, artist, title) {
    let best = null;
    for (const c of cands) {
        const r = score(c, artist, title);
        if (!r.titleOk || r.s < 3) continue;
        if (!best || r.s > best.s) best = { ...c, ...r };
    }
    return best;
}

async function oembedOk(id) {
    try {
        const r = await fetch('https://www.youtube.com/oembed?format=json&url=' + encodeURIComponent('https://www.youtube.com/watch?v=' + id), { headers: { 'user-agent': UA } });
        return r.status === 200;
    } catch { return false; }
}

// ── resolve ────────────────────────────────────────────────
if (cmd === 'resolve') {
    const todo = [];
    for (const q of quizzes) for (const [a, t, sq] of q.songs) { const k = keyOf(a, t); if (!cache[k] && !todo.find((x) => x.k === k)) todo.push({ k, a: sq ? sq[0] : a, t: sq ? sq[1] : t }); }
    console.log(`검색할 곡 ${todo.length}개`);
    let n = 0;
    for (const { k, a, t } of todo) {
        let cands = [];
        try {
            cands = await searchYouTube(`${a} ${t} official MV`);
            let best = pick(cands, a, t);
            if (!best || !best.artistOk) {
                await sleep(250);
                const more = await searchYouTube(`${a} ${t}`);
                cands = cands.concat(more.filter((m) => !cands.find((c) => c.id === m.id)));
                best = pick(cands, a, t);
            }
            if (best && !(await oembedOk(best.id))) best = null;
            cache[k] = best ? { id: best.id, title: best.title, channel: best.channel, dur: best.dur, weak: !best.artistOk } : { id: null };
        } catch (e) {
            console.log('  ⚠️ ' + k + ' : ' + e.message);
            await sleep(3000);
            continue;
        }
        if (++n % 20 === 0) { save(); console.log(`  ${n}/${todo.length}`); }
        await sleep(350);
    }
    save();
    console.log('완료. report 로 결과를 확인하세요.');
    process.exit(0);
}

// ── report ─────────────────────────────────────────────────
if (cmd === 'report') {
    for (const q of quizzes) {
        let ok = 0, weak = [], miss = [];
        for (const [a, t] of q.songs) {
            const c = cache[keyOf(a, t)];
            if (!c) miss.push(`${a} - ${t} (미검색)`);
            else if (!c.id) miss.push(`${a} - ${t}`);
            else if (c.weak) weak.push(`${a} - ${t}  ⇒  [${c.channel}] ${c.title}`);
            else ok++;
        }
        console.log(`\n■ ${q.key}: 채택 ${ok} · 약한 매칭 ${weak.length} · 실패 ${miss.length}`);
        weak.forEach((w) => console.log('   ~ ' + w));
        miss.forEach((m) => console.log('   ✗ ' + m));
    }
    process.exit(0);
}

// ── build ──────────────────────────────────────────────────
if (cmd !== 'build') { console.error('사용: resolve | report | build [--dry] [--only=key] [--allow-weak]'); process.exit(1); }

function buildDraft(q) {
    const seenAns = new Set(), seenVid = new Set(), songs = [];
    for (const [a, t] of q.songs) {
        const c = cache[keyOf(a, t)];
        if (!c || !c.id || (c.weak && !allowWeak) || seenVid.has(c.id)) continue;
        const answer = `${a} - ${t}`;
        if (isBlocked(answer)) continue;   // 제외어가 곡명에 들어 있으면 빼 둔다(예: '구속')
        if (seenAns.has(normalizeText(answer))) continue;
        seenAns.add(normalizeText(answer)); seenVid.add(c.id);
        songs.push({ answer, id: c.id, dur: c.dur });
    }
    songs.length = Math.min(songs.length, 30);
    const questions = songs.map((s, i) => {
        // 오답 보기: 같은 퀴즈의 다른 곡 3개(서로 포함 관계가 없는 것으로)
        const cn = normalizeText(s.answer);
        const wrongs = [];
        for (let k = 1; k < songs.length && wrongs.length < 3; k++) {
            const w = songs[(i * 7 + k * 3 + k) % songs.length].answer;
            const wn = normalizeText(w);
            if (w === s.answer || cn.includes(wn) || wn.includes(cn)) continue;
            if (wrongs.some((x) => { const xn = normalizeText(x); return xn.includes(wn) || wn.includes(xn); })) continue;
            wrongs.push(w);
        }
        for (const o of songs) {   // 부족하면 순서대로 채운다
            if (wrongs.length >= 3) break;
            const on = normalizeText(o.answer);
            if (o.answer === s.answer || cn.includes(on) || on.includes(cn) || wrongs.includes(o.answer)) continue;
            if (wrongs.some((x) => { const xn = normalizeText(x); return xn.includes(on) || on.includes(xn); })) continue;
            wrongs.push(o.answer);
        }
        const opts = [s.answer, ...wrongs].sort((x, y) => normalizeText(x).localeCompare(normalizeText(y)) * (((i + x.length) % 2) ? 1 : -1));
        const start = Math.max(10, Math.min(Math.round(s.dur * 0.28), s.dur - 30));
        return {
            answer: s.answer,
            options: opts.map((text, n) => ({ id: 'ABCD'[n], text, isCorrect: text === s.answer })),
            videoId: s.id, startTime: start, endTime: start + 10,
        };
    });
    const artists = [...new Set(songs.map((s) => s.answer.split(' - ')[0]))].slice(0, 8).join(', ');
    const sample = songs.slice(0, 6).map((s) => s.answer.split(' - ').slice(1).join(' - ')).join(', ');
    const description = `${q.blurb} 이 퀴즈에는 ${songs.length}곡이 들어 있고 ${artists} 등의 곡이 나옵니다. 문제로 나오는 곡의 예로는 ${sample} 같은 곡이 있습니다. 문제마다 공식 영상의 약 10초 구간만 재생되며, 네 개의 보기 중 알맞은 곡을 고르면 됩니다. 라운드는 곡 수에 맞춰 골라서 도전할 수 있고, 틀린 문제는 결과 화면에서 정답을 확인할 수 있습니다. 노래는 YouTube 공식 플레이어로 재생되므로 영상 소유자의 설정에 따라 일부 곡은 재생되지 않을 수 있습니다. 친구와 같은 라운드를 풀고 점수를 비교해 보는 것도 좋습니다.`;
    return { title: q.title, description, questions };
}

const drafts = quizzes.map((q) => ({ key: q.key, draft: buildDraft(q) }));
let bad = false;
drafts.forEach((d, i) => {
    const others = drafts.filter((_, j) => j !== i).map((o) => o.draft);
    const r = validateQuizDraft(d.draft, { existingTitles: others.map((o) => o.title), existingDescriptions: others.map((o) => o.description) });
    const n = d.draft.questions.length;
    const tooFew = n < 12;
    console.log(`${r.ok && !tooFew ? '✅' : '❌'} ${d.key}  ${n}곡  설명 ${d.draft.description.length}자${tooFew ? '  (12곡 미만 — 제외)' : ''}`);
    if (!r.ok) { bad = true; r.errors.slice(0, 6).forEach((e) => console.log('     - ' + e)); }
    d.ok = r.ok && !tooFew;
});
if (dry) { console.log('\n--dry: 제출하지 않았습니다.'); process.exit(bad ? 1 : 0); }

dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
const { data, error } = await createClient(SUPABASE_URL, SUPABASE_ANON_KEY).auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
if (error) { console.error('관리자 로그인 실패'); process.exit(1); }
const headers = { Authorization: `Bearer ${data.session.access_token}`, 'Content-Type': 'application/json' };
let created = 0, dup = 0, failed = 0;
for (const d of drafts) {
    if (!d.ok) continue;
    const res = await fetch(`${API}/api/admin/drafts`, { method: 'POST', headers, body: JSON.stringify({ kind: 'quiz', draft: d.draft, source: 'curated' }) });
    const body = await res.json().catch(() => ({}));
    if (res.status === 201) { created++; console.log(`  ✅ 초안 등록: ${d.draft.title} (id ${body.id})`); }
    else if (res.status === 422 && (body.errors || []).includes('duplicate_title')) { dup++; console.log(`  ↩︎ 이미 있음: ${d.draft.title}`); }
    else { failed++; console.log(`  ❌ ${res.status}: ${d.draft.title} ${JSON.stringify(body.errors || body.error || body)}`); }
}
console.log(`\n등록 ${created} · 이미 있음 ${dup} · 실패 ${failed}`);
process.exit(failed ? 1 : 0);
