// extend_years.mjs - '이 노래는 몇 년도 곡?' 퀴즈(발매 연도 맞추기)에 곡을 덧붙이기 위한 준비 단계.
//
//   node scripts/extend_years.mjs <set> [--resolve-only]      (SHARD=i/n 로 검색을 나눠 돌릴 수 있다)
//   입력: content/song_extend/years_<set>.mjs 의 YEARS = [[가수, 곡명, 발매 연도], ...]
//   1) 아직 검색하지 않은 곡을 YouTube 에서 찾아 검증(extend_songs.mjs 와 같은 캐시·같은 규칙: 가수명 확인 실패는 쓰지 않음)
//   2) 이미 퀴즈에 있는 영상은 건너뛰고(같은 연도가 많으므로 정답이 아니라 영상으로 중복 확인), 문제 행을 만들어 content/extend/years_<set>.json 에 저장
//   3) 적용: node scripts/extend_content.mjs years_<set>   (content/extend/years_<set>.mjs 가 이 JSON 을 읽는다)
//
// 문제 형식은 기존과 같다: 5초 클립, 보기는 연도 4개(오름차순), 해설 "가수 - 곡명은(는) N년에 발매되었습니다."
// 보기는 정답 연도 주변(±1~2년 하나, ±3~9년 둘)에서 고른다.

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { cache, saveCache, resolveSong, sleep, keyOf, videoQuality } from './lib/yt_resolve.mjs';
import { strictMatch } from './lib/video_quality.mjs';
import { SKIP_PAIRS } from '../content/song_extend/_skip.mjs';
import { ALIAS } from '../content/song_extend/_alias.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const setName = process.argv.slice(2).find((a) => !a.startsWith('--'));
const resolveOnly = process.argv.includes('--resolve-only');
if (!setName) { console.error('사용: node scripts/extend_years.mjs <set> [--resolve-only]'); process.exit(1); }
const { YEARS, QUIZ_TITLE } = await import(pathToFileURL(join(root, 'content', 'song_extend', `years_${setName}.mjs`)).href);
const TITLE = QUIZ_TITLE || (setName === 'kpop' ? 'K-POP 발매 연도 맞추기 — 그 노래, 몇 년도 곡?' : '팝송 발매 연도 맞추기 — 이 노래는 몇 년도 곡?');

// 1) 검색
const seenKey = new Set();
const todo = [];
for (const [a, t] of YEARS) { const k = keyOf(a, t); if (!cache[k] && !seenKey.has(k)) { seenKey.add(k); todo.push({ a, t }); } }
const [shardIdx, shardCnt] = (process.env.SHARD || '0/1').split('/').map(Number);
const mine = todo.filter((_, i) => i % shardCnt === shardIdx);
console.log(`검색할 곡 ${mine.length}개 (전체 ${todo.length}개, shard ${shardIdx}/${shardCnt})`);
let n = 0;
for (const { a, t } of mine) {
    try { await resolveSong(a, t, ALIAS[a]); }
    catch (e1) {
        await sleep(2500);
        try { await resolveSong(a, t, ALIAS[a]); }
        catch (e) { console.log('  ⚠️', a, '-', t, ':', e.message); await sleep(2500); continue; }
    }
    if (++n % 25 === 0) { saveCache(); console.log(`  ${n}/${mine.length}`); }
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
const NOW = 2026;
function yearOptions(year, r) {
    const near = [-2, -1, 1, 2].map((d) => year + d).filter((v) => v >= 1950 && v <= NOW);
    const far = [-9, -8, -7, -6, -5, -4, -3, 3, 4, 5, 6, 7, 8, 9].map((d) => year + d).filter((v) => v >= 1950 && v <= NOW);
    const pick = (arr, k, avoid) => { const a = arr.filter((v) => !avoid.has(v)); const out = []; while (out.length < k && a.length) out.push(a.splice(Math.floor(r() * a.length), 1)[0]); return out; };
    const used = new Set([year]);
    const o1 = pick(near, 1, used); o1.forEach((v) => used.add(v));
    const o2 = pick(far, 2, used); o2.forEach((v) => used.add(v));
    const rest = pick([...near, ...far], 3 - o1.length - o2.length, used);
    return [year, ...o1, ...o2, ...rest].sort((x, y) => x - y);
}

const { data: found } = await sb.from('quizzes').select('id,title,status').eq('title', TITLE);
const row = (found || []).find((r) => r.status === 'published');
if (!row) { console.error('❌ 공개된 퀴즈를 찾지 못함:', TITLE); process.exit(1); }
const { data: existing } = await sb.from('quiz_questions').select('answer,video_id').eq('quiz_id', row.id);
const seenVid = new Set((existing || []).map((r) => r.video_id));
const rows = [];
let weak = 0, miss = 0, dup = 0, fan = 0;
for (const [a, t, year] of YEARS) {
    const c = cache[keyOf(a, t)];
    if (!c || !c.id) { miss++; continue; }
    if (c.weak) { weak++; continue; }
    if (SKIP_PAIRS.has(keyOf(a, t))) { fan++; continue; }
    const quality = videoQuality(c, a, ALIAS[a]);
    if (quality < 0 || !strictMatch(c, a, t, ALIAS[a]).ok) { fan++; continue; }
    if (seenVid.has(c.id)) { dup++; continue; }
    seenVid.add(c.id);
    const r = rng(hash('year' + a + t + year));
    const start = Math.max(20, Math.min(Math.round(c.dur * 0.3), c.dur - 20));
    const opts = yearOptions(year, r);
    if (opts.length !== 4) continue;
    rows.push({
        video_id: c.id, start_time: start, end_time: start + 5, answer: String(year),
        question_text: '이 곡이 발매된 해는 언제일까요?',
        explanation: `${a} - ${t}은(는) ${year}년에 발매되었습니다.`,
        options: opts.map((v, k) => ({ id: 'ABCD'[k], text: String(v), isCorrect: v === year })),
        _q: quality,
    });
}
// 퀴즈 한도는 150문제 — 140문제까지만 채운다. 곡이 더 많으면 연도가 한쪽으로 쏠리지 않게 정해진 순서로 섞어 고른다.
const MAX_TOTAL = 140;
const room = Math.max(0, MAX_TOTAL - (existing || []).length);
let picked = rows;
if (rows.length > room) {
    const rr = rng(hash('cap' + setName));
    // 공식 채널 영상을 먼저, 같은 등급 안에서는 무작위(고정 시드)
    picked = [...rows].map((v) => [rr(), v]).sort((a, b) => (b[1]._q - a[1]._q) || (a[0] - b[0])).slice(0, room).map((x) => x[1]);
}
picked = picked.map(({ _q, ...rest }) => rest);
console.log(`${TITLE.slice(0, 30)}  기존 ${(existing || []).length} + 새 곡 ${picked.length}/${rows.length} (이미 있는 영상 ${dup}, 약한 매칭 ${weak}, 팬/해설 영상 ${fan}, 실패 ${miss})`);
writeFileSync(join(root, 'content', 'extend', `years_${setName}.json`), JSON.stringify([{ title: TITLE, rows: picked }], null, 1));
console.log(`저장: content/extend/years_${setName}.json`);
