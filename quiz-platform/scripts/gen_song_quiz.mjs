// gen_song_quiz.mjs - 노래 맞추기 퀴즈 자동 생성의 Node 단계들. Python 생성기가 호출한다.
//   node scripts/gen_song_quiz.mjs <resolve|assemble|submit|status|unpublish> <in.json> <out.json>
//   resolve   [{artist,title,alias?,matchTitle?}] → [{artist,title,ok,why,video_id,dur,channel,video_title,released}]
//   assemble  {title,blurb,description?,songs:[{answer,id,dur}]} → {draft,valid,errors}
//   submit    {draft,publish} → {status:'created'|'duplicate'|'queue_full'|'error',id?,http}
//   status    [id] → [{id,found,status,hidden_reason,questions}]
//   unpublish {id,reason} → {ok,http}
//   upload    {files:[절대 경로]} → {urls}   연예인 사진 퀴즈 이미지를 build_image_quiz.mjs 와 같은 방식(ugc-images/<관리자 id>/)으로 올린다
//   validate  {draft,existingDescriptions?} → {ok,errors}   Worker 와 같은 검사만(네트워크 없음)
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync, writeFileSync, statSync } from 'node:fs';
import { dirname, join, extname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { buildSongDraft } from './lib/song_draft.mjs';
import { classify } from './lib/answer_audit.mjs';
import { resolveSong, saveCache, UA, sleep } from './lib/yt_resolve.mjs';
import { fetchWatchInfo } from './lib/watch_info.mjs';
import { validateQuizDraft } from '../src/quality/validate.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const API = () => process.env.QUIZRANK_API || 'https://quiz-platform-worker.rlaehrjs03.workers.dev';

// oEmbed → classify 입력({ok,title,author} | {ok:false,status})
export async function fetchOembedInfo(id) {
    try {
        const r = await fetch('https://www.youtube.com/oembed?format=json&url=' + encodeURIComponent('https://www.youtube.com/watch?v=' + id), { headers: { 'user-agent': UA }, signal: AbortSignal.timeout(15000) });
        if (r.status !== 200) return { ok: false, status: r.status };
        const j = await r.json();
        return { ok: true, title: j.title || '', author: j.author_name || '' };
    } catch { return { ok: false, status: 0 }; }
}

const emptyRow = (artist, title, why) => ({ artist, title, ok: false, why, video_id: null, dur: 0, channel: null, video_title: null, released: null });

export async function resolveCmd(items, deps = {}) {
    const { resolve = resolveSong, oembed = fetchOembedInfo, watch = fetchWatchInfo, pause = () => sleep(300) } = deps;
    const used = new Set(), out = [];
    for (const { artist, title, alias, matchTitle } of items) {
        let e;
        try { e = await resolve(artist, title, alias, matchTitle); } catch (err) { out.push(emptyRow(artist, title, '검색 실패: ' + err.message)); continue; }
        if (!e || !e.id) { out.push(emptyRow(artist, title, '영상 없음')); continue; }
        const row = { artist, title, ok: false, why: '', video_id: e.id, dur: e.dur || 0, channel: e.channel || null, video_title: e.title || null, released: null };
        if (e.weak) row.why = '약한 매칭';
        else if (used.has(e.id)) row.why = '같은 영상 중복';
        else {
            const info = await oembed(e.id);
            const c = classify(`${artist} - ${title}`, info);
            if (c.status !== 'ok') row.why = `검수: ${c.why || c.status}`;
            else {
                row.ok = true;
                try { row.released = (await watch(e.id)).released; } catch { /* 공개일은 없어도 된다 */ }
            }
        }
        if (row.ok) used.add(e.id);
        out.push(row);
        await pause();
    }
    return out;
}

export function assembleCmd(input) {
    const draft = buildSongDraft({ title: input.title, blurb: input.blurb, songs: input.songs });
    if (typeof input.description === 'string' && input.description) draft.description = input.description;
    const r = validateQuizDraft(draft, { existingTitles: [], existingDescriptions: [] });
    const errors = [...r.errors];
    draft.questions.forEach((q, i) => { if (q.options.length < 4) errors.push(`question ${i + 1}: 보기가 4개 미만(${q.options.length})`); });
    return { draft, valid: errors.length === 0, errors };
}

async function adminSession() {
    dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
    const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
    const { data, error } = await createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } }).auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
    if (error || !data || !data.session) throw new Error('관리자 로그인 실패');
    return { token: data.session.access_token, uid: data.user.id, supabaseUrl: SUPABASE_URL, anonKey: SUPABASE_ANON_KEY };
}

export async function adminLogin() {
    return (await adminSession()).token;
}

const MIME = { '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png' };

// 이미지 올리기: build_image_quiz.mjs 와 같은 저장소 경로·헤더. 하나라도 실패하면 멈춘다(제출하지 않게).
export async function uploadCmd({ files }, { token, uid, supabaseUrl, anonKey, fetchImpl = fetch }) {
    for (const p of files) {
        if (!MIME[extname(p).toLowerCase()]) throw new Error(`jpeg/png만 가능: ${p}`);
        if (statSync(p).size > 1024 * 1024) throw new Error(`1MB 초과: ${p}`);
    }
    const urls = [];
    for (const [i, p] of files.entries()) {
        const ext = extname(p).toLowerCase();
        const name = `${uid}/${Date.now().toString(36)}-${i}-${Math.random().toString(36).slice(2, 8)}${ext}`;
        const res = await fetchImpl(`${supabaseUrl}/storage/v1/object/ugc-images/${name}`, {
            method: 'POST',
            headers: { apikey: anonKey, Authorization: `Bearer ${token}`, 'Content-Type': MIME[ext], 'x-upsert': 'false' },
            body: readFileSync(p),
        });
        if (!res.ok) throw new Error(`업로드 실패 ${i + 1}: HTTP ${res.status}`);
        urls.push(`${supabaseUrl}/storage/v1/object/public/ugc-images/${name}`);
    }
    return { urls };
}

export function validateCmd({ draft, existingDescriptions = [] }) {
    const r = validateQuizDraft(draft, { existingTitles: [], existingDescriptions });
    return { ok: r.ok, errors: r.errors };
}

const authHeaders = (token) => ({ Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' });
const json = async (res) => res.json().catch(() => ({}));

export async function submitCmd({ draft, publish }, { token, fetchImpl = fetch, api = API() }) {
    const res = await fetchImpl(`${api}/api/admin/drafts`, { method: 'POST', headers: authHeaders(token), body: JSON.stringify({ kind: 'quiz', draft, source: 'daily' }) });
    const body = await json(res);
    if (res.status === 429) return { status: 'queue_full', http: 429 };
    if (res.status === 422 && (body.errors || []).includes('duplicate_title')) return { status: 'duplicate', http: 422 };
    if (res.status !== 201) return { status: 'error', http: res.status, errors: body.errors || body.error || null };
    const out = { status: 'created', id: body.id, http: 201 };
    if (publish) {
        const p = await fetchImpl(`${api}/api/admin/drafts/quiz/${encodeURIComponent(body.id)}/publish`, { method: 'POST', headers: authHeaders(token), body: '{}' });
        out.published = p.status === 200;
        out.publish_http = p.status;
    }
    return out;
}

// src/routes/admin_content.js getQuiz 가 퀴즈가 없을 때 내는 본문. 다른 404(배포 안 된 라우트의 catch-all 등)는 오류로 올린다.
const QUIZ_NOT_FOUND = 'Quiz not found';

export async function statusCmd(ids, { token, fetchImpl = fetch, api = API() }) {
    const out = [];
    for (const id of ids) {
        const res = await fetchImpl(`${api}/api/admin/content/quiz/${encodeURIComponent(id)}`, { headers: authHeaders(token) });
        const b = await json(res);
        if (res.status === 404 && b && b.error === QUIZ_NOT_FOUND) { out.push({ id, found: false, status: null, hidden_reason: null, questions: [] }); continue; }
        if (res.status !== 200) throw new Error(`status ${id}: HTTP ${res.status}`);
        out.push({ id, found: true, status: b.status, hidden_reason: b.hidden_reason ?? null, questions: b.questions || [] });
    }
    return out;
}

export async function unpublishCmd({ id, reason }, { token, fetchImpl = fetch, api = API() }) {
    const res = await fetchImpl(`${api}/api/admin/content/quiz/${encodeURIComponent(id)}/unpublish`, { method: 'POST', headers: authHeaders(token), body: JSON.stringify({ reason }) });
    return { ok: res.status === 200, http: res.status };
}

export async function main(argv) {
    const [cmd, inPath, outPath] = argv;
    if (!['resolve', 'assemble', 'submit', 'status', 'unpublish', 'upload', 'validate'].includes(cmd) || !inPath || !outPath) throw new Error('사용: gen_song_quiz.mjs <resolve|assemble|submit|status|unpublish|upload|validate> <in.json> <out.json>');
    const input = JSON.parse(readFileSync(inPath, 'utf8'));
    let out;
    if (cmd === 'resolve') { try { out = await resolveCmd(input); } finally { saveCache(); } }
    else if (cmd === 'assemble') out = assembleCmd(input);
    else if (cmd === 'validate') out = validateCmd(input);
    else if (cmd === 'upload') out = await uploadCmd(input, await adminSession());
    else {
        const ctx = { token: await adminLogin() };
        out = cmd === 'submit' ? await submitCmd(input, ctx) : cmd === 'status' ? await statusCmd(input, ctx) : await unpublishCmd(input, ctx);
    }
    writeFileSync(outPath, JSON.stringify(out, null, 1));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    main(process.argv.slice(2)).catch((e) => {
        let msg = String((e && e.message) || e);
        for (const s of [process.env.ADMIN_PASSWORD, process.env.SUPABASE_ANON_KEY, process.env.ADMIN_EMAIL]) if (s) msg = msg.split(s).join('***');
        msg = msg.replace(/Bearer\s+\S+/g, 'Bearer ***').replace(/eyJ[\w-]+\.[\w-]+\.[\w-]+/g, '***');
        console.error(msg.slice(0, 300));
        process.exit(1);
    });
}
