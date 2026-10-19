// build_photo_worldcups.mjs - content/worldcup_photo_sets.mjs 의 32강 월드컵 초안을 만든다(사진·출처는 이미지 퀴즈에 올려 둔 CC 사진을 재사용).
//   node scripts/build_photo_worldcups.mjs [--dry] [--only=animals,world,worldfood,korea]
//  - 검증 통과 후 /api/admin/drafts 로 초안(draft) 등록 → 출처(credits)를 worldcups.credits 에 저장한다. 공개는 사용자가 대시보드에서 한다.
//  - 이미 같은 제목이 있으면 건너뛴다(다시 실행해도 중복 등록되지 않는다).
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { SETS } from '../content/worldcup_photo_sets.mjs';
import { validateWorldcupDraft } from '../src/quality/validate.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dry = process.argv.includes('--dry');
const onlyArg = process.argv.find((a) => a.startsWith('--only='));
const only = onlyArg ? onlyArg.slice(7).split(',') : null;

dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { data: auth, error: le } = await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
if (le) { console.error('관리자 로그인 실패'); process.exit(1); }
const API = process.env.QUIZRANK_API || 'https://quiz-platform-worker.rlaehrjs03.workers.dev';

// collected/**/uploaded.json (upload_picks 결과)에 사진 주소별 출처(작성자·라이선스·원본 페이지)가 남아 있다
const uploadedCredit = new Map();
(function walk(dir) {
    for (const f of readdirSync(dir, { withFileTypes: true })) {
        const p = join(dir, f.name);
        if (f.isDirectory()) { if (f.name !== 'images' && f.name !== 'node_modules') walk(p); continue; }
        if (f.name !== 'uploaded.json') continue;
        try { for (const u of JSON.parse(readFileSync(p, 'utf8'))) if (u && u.image_url && u.credit) uploadedCredit.set(u.image_url, u.credit); } catch { /* 깨진 파일은 건너뜀 */ }
    }
})(join(root, 'collected'));

// 해설 "정답은 X입니다. 이미지: 작성자, 라이선스, 출처 (파일명) 주소" → { creator, license, page }
function parseCredit(ex) {
    const m = String(ex || '').match(/이미지:\s*(.+?),\s*(CC0|CC BY(?:-SA)?(?: \d\.\d)?(?: [a-z]{2})?|Public domain|PD[^,]*)\s*,\s*([^(]*)\(([^)]*(?:\([^)]*\))?[^)]*)\)\s*(https?:\/\/\S+)?/i);
    if (!m) return null;
    const title = m[4].trim();
    const page = m[5] || (/^[^\s]+\.(jpe?g|png|webp)$/i.test(title) ? `https://commons.wikimedia.org/wiki/File:${encodeURIComponent(title.replace(/ /g, '_'))}` : null);
    return { creator: m[1].trim().slice(0, 80), license: m[2].trim(), page };
}

// 출처 페이지가 기록에 없는 사진은 해설의 파일 제목으로 커먼즈에서 찾아 작성자가 맞는 파일 페이지를 쓴다(못 찾으면 링크 없이 작성자·라이선스만)
const strip = (v) => String(v || '').replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
async function findCommonsPage(title, creator) {
    const key = String(creator).toLowerCase().split(/[\s,;(]+/).filter((w) => w.length >= 3)[0];
    for (let attempt = 0; attempt < 3; attempt++) {
        try {
            const p = new URLSearchParams({ action: 'query', format: 'json', origin: '*', generator: 'search', gsrnamespace: '6', gsrlimit: '8', gsrsearch: title, prop: 'imageinfo', iiprop: 'extmetadata|url' });
            const r = await fetch(`https://commons.wikimedia.org/w/api.php?${p}`, { headers: { 'User-Agent': 'QuizRankImageCuration/1.0 (admin@quiz-rank.com)' } });
            if (!r.ok) { await new Promise((res) => setTimeout(res, 2000 * (attempt + 1))); continue; }
            const j = await r.json();
            const pages = Object.values((j.query && j.query.pages) || {}).sort((a, b) => a.index - b.index);
            const hit = pages.find((pg) => { const m = ((pg.imageinfo || [])[0] || {}).extmetadata || {}; return key && strip(m.Artist && m.Artist.value).toLowerCase().includes(key); });
            return hit ? hit.imageinfo[0].descriptionurl : null;
        } catch { await new Promise((res) => setTimeout(res, 2000)); }
    }
    return null;
}
const titleOf = (ex) => { const m = String(ex || '').match(/\(([^)]*(?:\([^)]*\))?[^)]*)\)\s*(?:https?:\/\/\S+)?\s*$/); return m ? m[1].trim() : null; };

const { data: quizzes } = await sb.from('quizzes').select('id,title');
const { data: cups } = await sb.from('worldcups').select('id,title');
const existingTitles = (cups || []).map((c) => c.title);
let made = 0;
for (const set of SETS.filter((s) => !only || only.includes(s.key))) {
    const quiz = quizzes.find((q) => q.id.startsWith(set.quizId));
    const { data: rows } = await sb.from('quiz_questions').select('answer,video_id,explanation').eq('quiz_id', quiz.id).limit(400);
    const byName = new Map(rows.filter((r) => r.video_id && r.video_id.startsWith('http')).map((r) => [r.answer, r]));
    const items = [], credits = [], miss = [];
    for (const n of set.names) {
        const r = byName.get(n);
        if (!r) { miss.push(n); continue; }
        const up = uploadedCredit.get(r.video_id);
        const c = up ? { creator: String(up.creator || '작성자 미상').replace(/\s+/g, ' ').trim().slice(0, 80), license: up.license, page: up.page || null } : parseCredit(r.explanation);
        if (!c || !c.license) { miss.push(n + '(출처 없음)'); continue; }
        if (!c.page && /commons/i.test(r.explanation || '') && titleOf(r.explanation)) c.page = await findCommonsPage(titleOf(r.explanation), c.creator);
        items.push({ name: n, image_url: r.video_id });
        credits.push({ label: n, ...c });
    }
    if (miss.length) { console.error(`❌ ${set.key}: 없는 항목 ${miss.join(', ')}`); process.exit(1); }
    const draft = { title: set.title, description: set.description, items };
    const v = validateWorldcupDraft(draft, { existingTitles });
    console.log(v.ok ? `✅ ${set.key}: ${draft.title} (후보 ${items.length}, 설명 ${draft.description.length}자, 출처 페이지 없음 ${credits.filter((c) => !c.page).length})` : `❌ ${set.key}: ${v.errors.join(' / ')}`);
    if (!v.ok) process.exit(1);
    if (dry) continue;
    if (existingTitles.includes(set.title)) { console.log('   이미 있음 — 건너뜀'); continue; }
    const res = await fetch(`${API}/api/admin/drafts`, { method: 'POST', headers: { Authorization: `Bearer ${auth.session.access_token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ kind: 'worldcup', draft, source: 'curated' }) });
    const body = await res.json().catch(() => ({}));
    if (res.status !== 201) { console.error(`   ❌ ${res.status} ${JSON.stringify(body.errors || body.error || body)}`); process.exit(1); }
    const { error: ce } = await sb.from('worldcups').update({ credits }).eq('id', body.id);
    console.log(ce ? `   초안 ${body.id} 등록, 출처 저장 실패: ${ce.message}` : `   초안 ${body.id} 등록 + 출처 ${credits.length}개 저장`);
    made++;
}
console.log(dry ? '--dry: 변경 없음' : `완료: ${made}개 등록`);
