// extend_content.mjs - 이미 공개된 퀴즈/월드컵에 문제·후보를 "덧붙여" 100문제(또는 64/128강)까지 늘린다.
//
//   node scripts/extend_content.mjs <set> [--dry]        content/extend/<set>.mjs 의 EXTENSIONS 를 적용 (--dry: 검증만, DB 변경 없음)
//   node scripts/extend_content.mjs --rollback=<set>     그 묶음이 추가한 문제/후보를 로그(docs/private/extend-log.json)를 보고 되돌린다
//
// EXTENSIONS = [
//   { kind: 'quiz',     title: '기존 퀴즈 제목(정확히)', newTitle?, newDescription?,
//     add: [[질문, 정답, [오답3], 해설], ...]  }                   // 텍스트 문제
//   { kind: 'quiz',     title, add: [{ raw: <quiz_questions 행(quiz_id 제외)> }, ...] }   // 영상·이미지 문제 등 그대로 넣을 행
//   { kind: 'worldcup', title, newTitle?, newDescription?, add: ['이름', ...] | [{ name, image_url }] }
// ]
// - 공개 상태인 콘텐츠만 대상으로 한다. 같은 정답/질문/이름은 건너뛰므로 다시 실행해도 중복되지 않는다.
// - 문제 한 개마다 검증기(validateQuizDraft)의 문제 단위 검사를 통과해야 넣는다. 월드컵은 최종 후보 수가 8/16/32/64/128 이어야 한다.
// - 관리자 계정(.dev.vars)으로 로그인한다. 비밀번호는 출력하지 않는다.

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { validateQuizDraft } from '../src/quality/validate.js';
import { normalizeText, isBlocked, GENERIC_WORDS, ALLOWED_IMAGE_HOSTS, LIMITS } from '../src/quality/constants.js';
import { answerPositions } from '../content/text_quizzes.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const LOG = join(root, 'docs', 'private', 'extend-log.json');
const args = process.argv.slice(2);
const dry = args.includes('--dry');
const rbArg = args.find((a) => a.startsWith('--rollback='));
const rbSqlArg = args.find((a) => a.startsWith('--rollback-sql='));
const setName = args.find((a) => !a.startsWith('--'));
if (!rbArg && !rbSqlArg && !setName) { console.error('사용: node scripts/extend_content.mjs <set> [--dry]  |  --rollback=<set>  |  --rollback-sql=<set>'); process.exit(1); }

// --rollback-sql=<set>: 되돌리는 SQL 을 출력만 한다(DB 접속 없음). 관리자 계정에는 quiz_questions·worldcup_items 삭제 정책이 없어
// API 로는 지워지지 않으므로(0건 삭제), 실제 되돌림은 Supabase SQL 편집기(또는 MCP)에서 이 SQL 을 실행한다.
if (rbSqlArg) {
    const name = rbSqlArg.slice(15);
    const log = (existsSync(LOG) ? JSON.parse(readFileSync(LOG, 'utf8')) : []).filter((e) => e.set === name && !e.rolledBack);
    if (!log.length) { console.log('-- 되돌릴 기록이 없습니다.'); process.exit(0); }
    const q = (v) => `'${String(v ?? '').replace(/'/g, "''")}'`;
    for (const e of log) {
        const table = e.kind === 'quiz' ? 'quiz_questions' : 'worldcup_items';
        console.log(`-- ${e.title} (${e.ids.length}개)`);
        console.log(`delete from ${table} where id in (${e.ids.map(q).join(',')});`);
        if (e.prev) {
            const sets = [`title = ${q(e.prev.title)}`, `description = ${q(e.prev.description)}`];
            if (e.kind !== 'quiz' && e.prev.credits !== undefined) sets.push(`credits = ${e.prev.credits === null ? 'null' : q(JSON.stringify(e.prev.credits)) + '::jsonb'}`);
            console.log(`update ${e.kind === 'quiz' ? 'quizzes' : 'worldcups'} set ${sets.join(', ')} where id = ${q(e.id)};`);
        }
    }
    process.exit(0);
}

dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { error: le } = await sb.auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
if (le) { console.error('관리자 로그인 실패'); process.exit(1); }

const readLog = () => (existsSync(LOG) ? JSON.parse(readFileSync(LOG, 'utf8')) : []);
const writeLog = (log) => { mkdirSync(dirname(LOG), { recursive: true }); writeFileSync(LOG, JSON.stringify(log, null, 1)); };
const hash = (s) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

// ── 롤백 ─────────────────────────────────────────────
if (rbArg) {
    const name = rbArg.slice(11);
    const log = readLog();
    const mine = log.filter((e) => e.set === name && !e.rolledBack);
    if (!mine.length) { console.log('되돌릴 기록이 없습니다.'); process.exit(0); }
    for (const e of mine) {
        const table = e.kind === 'quiz' ? 'quiz_questions' : 'worldcup_items';
        for (let i = 0; i < e.ids.length; i += 100) {
            const part = e.ids.slice(i, i + 100);
            const { data: gone, error } = await sb.from(table).delete().in('id', part).select('id');
            if (error) { console.error('삭제 실패:', error.message); process.exit(1); }
            if ((gone || []).length !== part.length) {
                console.error(`삭제 실패: ${part.length}개 중 ${(gone || []).length}개만 지워졌습니다. 관리자 계정에는 삭제 정책이 없어 API 로는 지워지지 않습니다 → node scripts/extend_content.mjs --rollback-sql=${name} 로 SQL 을 만들어 Supabase 에서 실행하세요.`);
                process.exit(1);
            }
        }
        if (e.prev) {
            const { error: ue } = await sb.from(e.kind === 'quiz' ? 'quizzes' : 'worldcups').update(e.prev).eq('id', e.id);
            if (ue) { console.error('제목/설명 복원 실패:', ue.message); process.exit(1); }
        }
        e.rolledBack = true;
        console.log(`되돌림: ${e.title} (${e.ids.length}개)`);
    }
    writeLog(log);
    process.exit(0);
}

const { EXTENSIONS } = await import(pathToFileURL(join(root, 'content', 'extend', `${setName}.mjs`)).href);

// ── 퀴즈 확장 ───────────────────────────────────────────
function textRows(ext, existing) {
    // 같은 질문 문장을 쓰는 퀴즈(맞춤법 등)도 있으므로 '질문+정답'이 같을 때만 중복으로 본다
    const keyOf = (qt, ans) => normalizeText(qt || '') + '|' + normalizeText(ans || '');
    const seenQ = new Set(existing.map((r) => keyOf(r.question_text, r.answer)));
    const positions = answerPositions(hash(ext.title) % 1000, ext.add.length + existing.length).slice(existing.length);
    const rows = [], skipped = [];
    ext.add.forEach((item, i) => {
        if (!Array.isArray(item)) { rows.push({ ...item.raw }); return; }
        const [questionText, answer, wrongs, explanation] = item;
        const nq = keyOf(questionText, answer);
        if (seenQ.has(nq)) { skipped.push(questionText); return; }
        seenQ.add(nq);
        const pos = positions[i];
        const texts = [...wrongs]; texts.splice(pos, 0, answer);
        rows.push({ question_text: questionText, answer, explanation, video_id: null, start_time: 0, end_time: null, options: texts.map((text, k) => ({ id: 'ABCD'[k], text, isCorrect: k === pos })) });
    });
    return { rows, skipped };
}

// 새 문제만 검증기의 문제 단위 검사에 통과시킨다 (제목·설명은 검증용 자리표시)
function checkQuestions(rows) {
    const errors = [];
    const CH = 24;   // 검증기는 한 번에 6~150문제를 받는다
    for (let i = 0; i < rows.length; i += CH) {
        let chunk = rows.slice(i, i + CH);
        if (chunk.length < 6) chunk = rows.slice(Math.max(0, rows.length - 6));
        const draft = {
            title: '검증용 임시 제목입니다', description: '가'.repeat(310),
            questions: chunk.map((r) => ({
                answer: r.answer,
                ...(r.question_text ? { questionText: r.question_text } : {}),
                ...(r.explanation ? { explanation: r.explanation } : {}),
                options: r.options,
                ...(r.video_id ? { videoId: r.video_id, startTime: r.start_time ?? 0, endTime: r.end_time ?? 15 } : {}),
                ...(r.reveal ? { reveal: r.reveal } : {}),
            })),
        };
        const res = validateQuizDraft(draft, { existingTitles: [], existingDescriptions: [] });
        // 새 문제가 6개 미만인 보충(top-up)은 '문제 수 6~150' 규칙만 면제한다(이미 있는 퀴즈에 덧붙이는 것이므로). 문제 단위 검사는 그대로 적용된다.
        const errs = rows.length < 6 ? (res.errors || []).filter((e) => !/^questions: 6~150/.test(e)) : (res.errors || []);
        if (errs.length) errors.push(...errs.map((e) => { const m = e.match(/^Q(\d+)/); const r = m && chunk[Number(m[1]) - 1]; return `[${i + 1}~] ${e}${r ? '  ⇒ ' + String(r.answer).slice(0, 30) : ''}`; }));
    }
    return errors;
}

// ── 월드컵 확장 ──────────────────────────────────────────
function checkItems(items) {
    const errors = [];
    for (const it of items) {
        const nm = normalizeText(it.name);
        if (!nm || GENERIC_WORDS.has(nm)) errors.push(`generic: ${it.name}`);
        if (isBlocked(it.name)) errors.push(`blocked: ${it.name}`);
        if (it.name.length > LIMITS.textMax) errors.push(`길이: ${it.name}`);
        if (it.image_url) {
            try { const u = new URL(it.image_url); if (u.protocol !== 'https:' || !ALLOWED_IMAGE_HOSTS.includes(u.hostname)) errors.push(`이미지 호스트: ${it.name}`); } catch { errors.push(`이미지 주소: ${it.name}`); }
        }
    }
    return errors;
}

const log = readLog();
let failed = false;
for (const ext of EXTENSIONS) {
    const table = ext.kind === 'quiz' ? 'quizzes' : 'worldcups';
    const { data: found, error } = await sb.from(table).select(ext.kind === 'quiz' ? 'id,title,status,description' : 'id,title,status,description,credits').eq('title', ext.title);
    if (error) { console.error('조회 실패:', error.message); process.exit(1); }
    const row = (found || []).find((r) => r.status === 'published');
    if (!row) { console.log(`❌ 공개된 항목을 찾지 못함: ${ext.title}`); failed = true; continue; }

    if (ext.kind === 'quiz') {
        const { data: existing } = await sb.from('quiz_questions').select('id,answer,question_text,video_id').eq('quiz_id', row.id);
        const { rows, skipped } = textRows(ext, existing || []);
        // 영상·이미지 문제(raw)는 같은 정답이 이미 있으면 건너뛴다. 텍스트 문제는 질문 문장으로 이미 걸렀다.
        // dedupeBy: 'video' — 정답이 연도처럼 겹치는 퀴즈(발매 연도 맞추기)는 영상으로 중복을 본다
        const seenA = new Set((existing || []).map((r) => normalizeText(r.answer || '')));
        const seenV = new Set((existing || []).map((r) => r.video_id).filter(Boolean));
        const fresh = rows.filter((r) => {
            if (!r.video_id) return true;
            if (ext.dedupeBy === 'video') { if (seenV.has(r.video_id)) return false; seenV.add(r.video_id); return true; }
            return !seenA.has(normalizeText(r.answer));
        });
        const errs = checkQuestions(fresh);
        const total = (existing || []).length + fresh.length;
        console.log(`${errs.length ? '❌' : '✅'} ${ext.title.slice(0, 50)}  기존 ${(existing || []).length} + 추가 ${fresh.length} (중복 건너뜀 ${skipped.length}) = ${total}`);
        errs.slice(0, 60).forEach((e) => console.log('     - ' + e));
        if (errs.length) { failed = true; continue; }
        if (dry) continue;
        const payload = fresh.map((r) => ({ ...r, quiz_id: row.id, is_embeddable: true }));
        const ids = [];
        for (let i = 0; i < payload.length; i += 50) {
            const { data, error: ie } = await sb.from('quiz_questions').insert(payload.slice(i, i + 50)).select('id');
            if (ie) { console.error('  삽입 실패:', ie.message); failed = true; break; }
            ids.push(...data.map((d) => d.id));
        }
        const patch = {};
        if (ext.newTitle) patch.title = ext.newTitle;
        if (ext.newDescription) patch.description = ext.newDescription;
        else if (ext.descriptionFn) { const d2 = ext.descriptionFn(row.description, total); if (d2 && d2 !== row.description) patch.description = d2; }
        if (Object.keys(patch).length) {
            const { error: ue } = await sb.from('quizzes').update(patch).eq('id', row.id);
            if (ue) { console.error('  제목/설명 갱신 실패:', ue.message); failed = true; }
        }
        log.push({ set: setName, kind: 'quiz', title: ext.title, id: row.id, ids, at: new Date().toISOString(), prev: { title: row.title, description: row.description } });
        writeLog(log);
        console.log(`   → ${ids.length}문제 추가${Object.keys(patch).length ? ', 제목/설명 갱신' : ''}`);
    } else {
        const { data: existing } = await sb.from('worldcup_items').select('id,name,image_url').eq('worldcup_id', row.id);
        const have = new Set((existing || []).map((r) => normalizeText(r.name)));
        const adds = ext.add.map((a) => (typeof a === 'string' ? { name: a } : a)).filter((a) => { const k = normalizeText(a.name); if (have.has(k)) return false; have.add(k); return true; });
        const errs = checkItems(adds);
        const total = (existing || []).length + adds.length;
        if (!LIMITS.worldcupSizes.includes(total)) errs.push(`최종 후보 수 ${total} — ${LIMITS.worldcupSizes.join('/')} 중 하나여야 함`);
        console.log(`${errs.length ? '❌' : '✅'} ${ext.title.slice(0, 50)}  기존 ${(existing || []).length} + 추가 ${adds.length} = ${total}`);
        errs.slice(0, 60).forEach((e) => console.log('     - ' + e));
        if (errs.length) { failed = true; continue; }
        if (dry) continue;
        const payload = adds.map((a) => ({ worldcup_id: row.id, name: a.name, image_url: a.image_url || null }));
        const ids = [];
        for (let i = 0; i < payload.length; i += 50) {
            const { data, error: ie } = await sb.from('worldcup_items').insert(payload.slice(i, i + 50)).select('id');
            if (ie) { console.error('  삽입 실패:', ie.message); failed = true; break; }
            ids.push(...data.map((d) => d.id));
        }
        const patch = {};
        if (ext.newTitle) patch.title = ext.newTitle;
        if (ext.newDescription) patch.description = ext.newDescription;
        if (ext.credits && ext.credits.length) patch.credits = [...(row.credits || []), ...ext.credits.filter((c) => !(row.credits || []).some((x) => x.label === c.label))];
        if (Object.keys(patch).length) {
            const { error: ue } = await sb.from('worldcups').update(patch).eq('id', row.id);
            if (ue) { console.error('  제목/설명 갱신 실패:', ue.message); failed = true; }
        }
        log.push({ set: setName, kind: 'worldcup', title: ext.title, id: row.id, ids, at: new Date().toISOString(), prev: { title: row.title, description: row.description, credits: row.credits } });
        writeLog(log);
        console.log(`   → ${ids.length}개 추가${Object.keys(patch).length ? ', 제목/설명 갱신' : ''}`);
    }
}
console.log(dry ? '\n--dry: DB를 바꾸지 않았습니다.' : '\n완료');
process.exit(failed ? 1 : 0);
