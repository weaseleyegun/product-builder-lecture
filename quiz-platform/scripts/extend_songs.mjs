// extend_songs.mjs - 공개 중인 노래 맞추기 퀴즈에 곡을 덧붙이기 위한 준비 단계.
//
//   node scripts/extend_songs.mjs <set> [--resolve-only]
//   1) content/song_extend/<set>.mjs 의 EXT([{ title, songs:[[가수, 곡명], ...] }])에서 아직 검색하지 않은 곡을 YouTube 에서 찾아 검증(캐시: docs/private/yt-cache.json)
//   2) 기존 문제와 겹치지 않는 '채택'된 곡만 문제 행으로 만들어 content/extend/songs_<set>.json 에 저장한다 (보기는 같은 퀴즈의 다른 곡에서 고른다)
//   3) 적용: node scripts/extend_content.mjs songs_<set>   (content/extend/songs_<set>.mjs 가 이 JSON 을 읽는다)
//
// 약한 매칭(가수명 확인 실패)·실패한 곡은 쓰지 않는다. 영상은 oEmbed 로 재생 가능 여부를 확인했다.

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { cache, saveCache, resolveSong, sleep, keyOf, videoQuality } from './lib/yt_resolve.mjs';
import { strictMatch } from './lib/video_quality.mjs';
import { SKIP_PAIRS } from '../content/song_extend/_skip.mjs';
import { normalizeText, isBlocked } from '../src/quality/constants.js';
import { ALIAS } from '../content/song_extend/_alias.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const setName = process.argv.slice(2).find((a) => !a.startsWith('--'));
const resolveOnly = process.argv.includes('--resolve-only');
if (!setName) { console.error('사용: node scripts/extend_songs.mjs <set> [--resolve-only]'); process.exit(1); }
const { EXT } = await import(pathToFileURL(join(root, 'content', 'song_extend', `${setName}.mjs`)).href);

// 1) 검색
const todo = [];
for (const q of EXT) for (const [a, t, m] of q.songs) { const k = keyOf(a, t); if (!cache[k] && !todo.find((x) => x.k === k)) todo.push({ k, a, t, m }); }
// SHARD=i/n 이면 검색할 곡을 n등분해 i번째만 맡는다(여러 프로세스로 나눠 돌릴 때 --resolve-only 와 함께 쓴다).
const [shardIdx, shardCnt] = (process.env.SHARD || '0/1').split('/').map(Number);
const mine = todo.filter((_, i) => i % shardCnt === shardIdx);
console.log(`검색할 곡 ${mine.length}개 (전체 ${todo.length}개, shard ${shardIdx}/${shardCnt})`);
let n = 0;
for (const { a, t, m } of mine) {
    try { await resolveSong(a, t, ALIAS[a], m); }
    catch (e1) {
        await sleep(2500);
        try { await resolveSong(a, t, ALIAS[a], m); }
        catch (e) { console.log('  ⚠️', a, '-', t, ':', e.message); await sleep(2500); continue; }
    }
    if (++n % 25 === 0) { saveCache(); console.log(`  ${n}/${todo.length}`); }
    await sleep(350);
}
saveCache();
if (resolveOnly) { console.log('검색 완료'); process.exit(0); }

// 2) 문제 행 만들기
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { error: le } = await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
if (le) { console.error('관리자 로그인 실패'); process.exit(1); }

const hash = (str) => [...String(str)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
const rng = (seed) => { let s = seed >>> 0; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; }; };
const shuffle = (arr, r) => { const a = [...arr]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
function setOk(opts) {
    const m = opts.map(normalizeText);
    if (m.some((x) => !x) || new Set(m).size !== m.length) return false;
    for (let i = 0; i < m.length; i++) for (let j = i + 1; j < m.length; j++) if (m[i].includes(m[j]) || m[j].includes(m[i])) return false;
    return true;
}

// 범죄 사건·논란으로 가볍게 다루기 어려운 가수는 문제에 넣지 않는다(10~30대 대상 서비스, 광고 정책).
const DENY = /^(승리|김호중|유승준|MC몽|휘성|탑|정준영|최종훈|Chris Brown|R\. ?Kelly|Kanye West|Ye|XXXTENTACION|Tory Lanez|Diddy|Marilyn Manson)$/i;

const out = [];
for (const q of EXT) {
    const { data: found } = await sb.from('quizzes').select('id,title,status').eq('title', q.title);
    const row = (found || []).find((r) => r.status === 'published');
    if (!row) { console.log('❌ 공개된 퀴즈를 찾지 못함:', q.title); continue; }
    const { data: existing } = await sb.from('quiz_questions').select('answer,video_id').eq('quiz_id', row.id);
    const seenAns = new Set((existing || []).map((r) => normalizeText(r.answer)));
    const seenVid = new Set((existing || []).map((r) => r.video_id));
    const fresh = [];
    let weak = 0, miss = 0, fan = 0;
    for (const [a, t] of q.songs) {
        if (DENY.test(a)) continue;
        const c = cache[keyOf(a, t)];
        if (!c || !c.id) { miss++; continue; }
        if (c.weak) { weak++; continue; }
        if (SKIP_PAIRS.has(keyOf(a, t))) { fan++; continue; }
        const quality = videoQuality(c, a, ALIAS[a]);
        if (quality < 0 || !strictMatch(c, a, t, ALIAS[a]).ok) { fan++; continue; }
        const answer = `${a} - ${t}`;
        if (isBlocked(answer) || seenAns.has(normalizeText(answer)) || seenVid.has(c.id)) continue;
        seenAns.add(normalizeText(answer)); seenVid.add(c.id);
        fresh.push({ answer, id: c.id, dur: c.dur, quality });
    }
    // 공식 채널 영상을 먼저 쓰고(같은 등급 안에서는 원래 목록 순서), 모자라면 그 밖의 영상으로 채운다
    fresh.sort((x, y) => y.quality - x.quality);
    const target = Math.max(0, 105 - (existing || []).length);   // 100문제 버튼이 열리는 선까지만 채운다
    const take = fresh.slice(0, target);
    const pool = [...new Set([...(existing || []).map((r) => r.answer), ...take.map((s) => s.answer)])];
    const rows = [];
    for (const s of take) {
        const r = rng(hash('song' + s.answer));
        const artist = s.answer.split(' - ')[0];
        let wrongs = null;
        for (let tr = 0; tr < 60 && !wrongs; tr++) {
            const pick = shuffle(pool.filter((x) => x !== s.answer && x.split(' - ')[0] !== artist), r).slice(0, 3);
            if (pick.length === 3 && setOk([s.answer, ...pick])) wrongs = pick;
        }
        // 한 가수의 곡만 모은 퀴즈(아이유·BTS 등)는 다른 가수 곡이 보기에 없으므로 같은 가수의 다른 곡으로 보기를 만든다
        for (let tr = 0; tr < 60 && !wrongs; tr++) {
            const pick = shuffle(pool.filter((x) => x !== s.answer), r).slice(0, 3);
            if (pick.length === 3 && setOk([s.answer, ...pick])) wrongs = pick;
        }
        if (!wrongs) continue;
        const opts = shuffle([s.answer, ...wrongs], r);
        const start = Math.max(10, Math.min(Math.round(s.dur * 0.28), s.dur - 30));
        rows.push({ video_id: s.id, start_time: start, end_time: start + 10, answer: s.answer, options: opts.map((text, k) => ({ id: 'ABCD'[k], text, isCorrect: text === s.answer })) });
    }
    console.log(`${q.title.slice(0, 30)}  기존 ${(existing || []).length} + 새 곡 후보 ${fresh.length} → 추가 ${rows.length} (약한 매칭 ${weak}, 팬/해설 영상 ${fan}, 실패 ${miss})`);
    out.push({ title: q.title, rows });
}
writeFileSync(join(root, 'content', 'extend', `songs_${setName}.json`), JSON.stringify(out, null, 1));
console.log(`저장: content/extend/songs_${setName}.json`);
