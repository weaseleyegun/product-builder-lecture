// build_balance.mjs - content/balance_sets.mjs 의 밸런스 게임을 만든다.
//
//   node scripts/build_balance.mjs preview [--only=slug]   사진을 내려받아 줄이고, 질문별 컨택트 시트(PNG)를 만든다 (DB·저장소는 건드리지 않음)
//   node scripts/build_balance.mjs submit  [--only=slug]   사진을 저장소(ugc-images)에 올리고, 초안(status=draft)으로 등록한다. 공개는 대시보드에서.
//
// 사진은 collected/<폴더>/candidates.json (collect_images.mjs search) 의 후보이고, 라이선스(CC0/PD/CC BY/CC BY-SA)와 출처가 그 파일에 있다.
// 관리자 계정(.dev.vars)으로 로그인한다. 필요: Chrome 또는 Edge, Python + Pillow.

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { SETS as DUEL_SETS } from '../content/balance_sets.mjs';
import { BOARD_SETS } from '../content/balance_boards.mjs';
import { BUDGET_SETS } from '../content/balance_budgets.mjs';
import { EXTREME_SETS } from '../content/balance_extreme.mjs';
const SETS = [...DUEL_SETS, ...BOARD_SETS, ...BUDGET_SETS, ...EXTREME_SETS];
import { validateBalanceDraft, budgetCombos } from '../src/quality/balance.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const mode = process.argv[2];
if (!['preview', 'submit'].includes(mode)) { console.error('사용: node scripts/build_balance.mjs preview|submit [--only=slug]'); process.exit(1); }
const onlyArg = process.argv.find((a) => a.startsWith('--only='));
const sets = SETS.filter((s) => !onlyArg || s.slug === onlyArg.slice(7));
if (!sets.length) { console.error('해당하는 세트가 없습니다.'); process.exit(1); }

const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(existsSync);
if (!CHROME) { console.error('Chrome/Edge를 찾을 수 없습니다.'); process.exit(1); }
const UA = { 'User-Agent': 'QuizRankImageCuration/1.0 (admin@quiz-rank.com)' };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const buildDir = join(root, 'collected', 'balance_build');
mkdirSync(join(buildDir, 'img'), { recursive: true });

// ── 후보 → 내려받은 파일(줄인 JPEG) ───────────────────────
const candCache = {};
const upCache = {};
const isUp = (src) => !Array.isArray(src) && src && src.up;
function uploaded([dir, name]) {
    upCache[dir] ??= JSON.parse(readFileSync(join(root, 'collected', dir, 'uploaded.json'), 'utf8'));
    const u = upCache[dir].find((x) => x.name === name);
    if (!u) throw new Error(`올려 둔 사진을 찾을 수 없음: ${dir}/${name}`);
    return u;
}
function candidate(src) {
    if (isUp(src)) { const u = uploaded(src.up); return { thumb: u.image_url, creator: u.credit.creator, license: u.credit.license, source: u.credit.source, page: u.credit.page }; }
    const [dir, label, index] = src;
    candCache[dir] ??= JSON.parse(readFileSync(join(root, 'collected', dir, 'candidates.json'), 'utf8'));
    const row = candCache[dir].find((r) => r.label === label);
    const c = row && row.candidates[index];
    if (!c) throw new Error(`후보를 찾을 수 없음: ${dir}/${label}#${index}`);
    return c;
}
const keyOf = (src) => (isUp(src) ? `up-${src.up[0]}-${src.up[1]}` : `${src[0]}-${src[1]}-${src[2]}`).replace(/[^\p{L}\p{N}-]/gu, '_');

async function fetchImage(c) {
    for (let attempt = 0; attempt < 5; attempt++) {
        const r = await fetch(c.thumb, { headers: UA });
        if (r.ok && /image/.test(r.headers.get('content-type') || '')) return Buffer.from(await r.arrayBuffer());
        await sleep(3000 * (attempt + 1));
    }
    throw new Error('내려받기 실패: ' + c.thumb);
}

async function localImage(src) {
    const key = keyOf(src);
    const out = join(buildDir, 'img', key + '.jpg');
    if (existsSync(out)) return out;
    const raw = join(buildDir, 'img', key + '.raw');
    writeFileSync(raw, await fetchImage(candidate(src)));
    const conv = spawnSync('python', ['-I', '-c', 'import sys;from PIL import Image,ImageOps;im=ImageOps.exif_transpose(Image.open(sys.argv[1])).convert("RGB");im.thumbnail((900,900));im.save(sys.argv[2],"JPEG",quality=82,optimize=True)', raw, out]);
    if (conv.status !== 0 || !existsSync(out)) throw new Error('JPEG 변환 실패: ' + key);
    await sleep(700);
    return out;
}

function screenshot(html, pngPath, w, h) {
    const htmlPath = pngPath.replace(/\.png$/, '.html');
    writeFileSync(htmlPath, html, 'utf8');
    const profile = mkdtempSync(join(tmpdir(), 'bal-profile-'));
    spawnSync(CHROME, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--user-data-dir=${profile}`, '--virtual-time-budget=8000', `--window-size=${w},${h}`, `--screenshot=${pngPath}`, pathToFileURL(htmlPath).href], { stdio: 'ignore', timeout: 90000 });
    return existsSync(pngPath);
}

// 질문 → 사진 확인용 시트
function sheetHtml(set, files) {
    return `<!doctype html><meta charset="utf-8"><style>
body{margin:0;background:#1c1c1c;color:#eee;font:14px 'Malgun Gothic',sans-serif;width:1500px}
.q{padding:8px 10px;border-bottom:3px solid #444}.q>b{font-size:17px;color:#9cf}.r{display:flex;gap:8px;margin-top:6px}
figure{margin:0;width:150px}.im{width:150px;height:150px;background:#000}.im img{width:150px;height:150px;object-fit:cover}figcaption{font-size:13px;font-weight:bold;margin-top:2px}
</style><h3 style="margin:8px 10px">${esc(set.title)}</h3>` +
        set.questions.map((q, i) => `<div class="q"><b>${set.kind === 'budget' ? '행' : 'Q'}${i + 1}. ${esc(q.prompt)}${q.pickCount > 1 ? ` (${q.pickCount}개 선택)` : ''}</b><div class="r">${q.options.map((op) => `<figure><div class="im">${op.src ? `<img src="${pathToFileURL(files.get(keyOf(op.src))).href}">` : `<span style="display:grid;place-items:center;height:150px;font-weight:900;font-size:18px;background:#2a1f55;text-align:center;padding:6px">${esc(op.label)}</span>`}</div><figcaption>${esc(op.label)}${op.cost != null ? ` · ${op.cost}${esc(set.rules.unit)}` : ''}</figcaption></figure>`).join('')}</div></div>`).join('');
}

// 목록 카드용 썸네일: 첫 질문의 두 사진을 나란히 + VS + 제목
function textThumbHtml(set) {
    const short = set.title.replace(/ — .*/, '');
    const cells = set.questions.map((q) => `<span>${esc(q.prompt.replace(/ \(.*\)$/, ''))}</span>`).join('');
    return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:600px;height:400px;overflow:hidden;background:linear-gradient(135deg,#2a1f55,#7c3aed 60%,#db2777);font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif;color:#fff}
.k{position:absolute;top:34px;left:0;right:0;text-align:center;font-size:22px;color:#fde68a;font-weight:800}
.t{position:absolute;top:84px;left:30px;right:30px;text-align:center;font-size:46px;font-weight:900;line-height:1.25;text-shadow:0 3px 12px rgba(0,0,0,.4)}
.c{position:absolute;bottom:46px;left:30px;right:30px;display:flex;justify-content:center;gap:10px;flex-wrap:wrap}
.c span{background:rgba(255,255,255,.18);border:2px solid rgba(255,255,255,.4);border-radius:999px;padding:6px 18px;font-size:24px;font-weight:800}
.n{position:absolute;bottom:14px;left:0;right:0;text-align:center;font-size:20px;font-weight:800;color:#fde68a}
</style></head><body><div class="k">⚖️ 밸런스 게임 · 예산 조합</div><div class="t">${esc(short)}</div><div class="c">${cells}</div><div class="n">${esc(String(set.rules.budget))}${esc(set.rules.unit)} ${set.rules.mode === 'max' ? '이하' : '전부 소진'}</div></body></html>`;
}

// 사진 없는 클래식(대결) 세트: 첫 질문의 두 선택지를 큰 글씨로 마주 보게 한다
function duelTextThumbHtml(set) {
    const [a, b] = set.questions[0].options;
    const short = set.title.replace(/ — .*/, '');
    const sub = set.title.includes(' — ') ? set.title.split(' — ')[1] : '';
    return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:600px;height:400px;overflow:hidden;background:#111;font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif;color:#fff}
.p{position:absolute;top:0;width:300px;height:400px;display:flex;align-items:flex-start;justify-content:center;text-align:center;padding:92px 22px 0;box-sizing:border-box;font-size:40px;font-weight:900;line-height:1.25;word-break:keep-all;text-shadow:0 3px 12px rgba(0,0,0,.4)}
.l{left:0;background:linear-gradient(135deg,#be185d,#7c3aed)}.r{left:300px;background:linear-gradient(135deg,#1d4ed8,#0891b2)}
.vs{position:absolute;left:300px;top:150px;transform:translate(-50%,-50%);width:92px;height:92px;border-radius:50%;background:#0f0f16;border:4px solid #fbbf24;color:#fff;font:900 italic 38px sans-serif;display:flex;align-items:center;justify-content:center;box-shadow:0 6px 24px rgba(0,0,0,.5)}
.bar{position:absolute;left:0;right:0;bottom:0;height:170px;background:linear-gradient(to top,rgba(8,8,14,.97),rgba(8,8,14,.8) 60%,transparent);display:flex;flex-direction:column;justify-content:flex-end;align-items:center;padding:0 24px 18px;text-align:center}
.k{font-size:22px;color:#fbbf24;font-weight:900;margin-bottom:4px}.t{font-size:38px;font-weight:900;line-height:1.2;text-shadow:0 3px 12px rgba(0,0,0,.5)}
</style></head><body>
<div class="p l">${esc(a.label)}</div><div class="p r">${esc(b.label)}</div><div class="vs">VS</div>
<div class="bar"><div class="k">🔥 ${esc(short)}</div><div class="t">${esc(sub || short)}</div></div>
</body></html>`;
}

function boardThumbHtml(set, files) {
    const opts = (set.kind === 'budget' ? set.questions.flatMap((q) => q.options) : set.questions[0].options).filter((o) => o.src).slice(0, 9);
    const short = set.title.replace(/ — .*/, '');
    return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:600px;height:400px;overflow:hidden;background:#111;font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif}
.g{position:absolute;left:0;top:0;width:600px;height:400px;display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:repeat(3,1fr);gap:3px;background:#111}
.g div{background-size:cover;background-position:center}
.bar{position:absolute;left:0;right:0;bottom:0;height:170px;background:linear-gradient(to top,rgba(8,8,14,.97),rgba(8,8,14,.8) 55%,transparent);display:flex;flex-direction:column;justify-content:flex-end;align-items:center;padding:0 20px 18px;color:#fff;text-align:center}
.k{font-size:20px;color:#fbbf24;font-weight:800;margin-bottom:4px}.t{font-size:40px;font-weight:800;line-height:1.2;text-shadow:0 3px 12px rgba(0,0,0,.5)}
</style></head><body>
<div class="g">${opts.map((o) => `<div style="background-image:url('${pathToFileURL(files.get(keyOf(o.src))).href}')"></div>`).join('')}</div>
<div class="bar"><div class="k">${set.kind === 'budget' ? '⚖️ 밸런스 게임 · 예산 조합' : '⚖️ 밸런스 게임 · 바둑판'}</div><div class="t">${esc(short)}</div></div>
</body></html>`;
}

function thumbHtml(set, files) {
    if (set.kind === 'budget') return set.questions.flatMap((q) => q.options).filter((o) => o.src).length >= 4 ? boardThumbHtml(set, files) : textThumbHtml(set);
    if (!set.questions.some((q) => q.options.some((op) => op.src))) return set.questions[0].options.length >= 4 ? textThumbHtml(set) : duelTextThumbHtml(set);
    if (set.questions[0].options.length >= 4) return boardThumbHtml(set, files);
    const [a, b] = set.questions[0].options;
    const short = set.title.replace(/ — .*/, '');
    return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:600px;height:400px;overflow:hidden;background:#111;font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif}
.p{position:absolute;top:0;width:300px;height:400px;background-size:cover;background-position:center}
.l{left:0}.r{left:300px}
.vs{position:absolute;left:300px;top:150px;transform:translate(-50%,-50%);width:92px;height:92px;border-radius:50%;background:#0f0f16;border:4px solid #a78bfa;color:#fff;font:900 italic 38px sans-serif;display:flex;align-items:center;justify-content:center;box-shadow:0 6px 24px rgba(0,0,0,.6)}
.bar{position:absolute;left:0;right:0;bottom:0;height:150px;background:linear-gradient(to top,rgba(8,8,14,.96),rgba(8,8,14,.75) 55%,transparent);display:flex;flex-direction:column;justify-content:flex-end;align-items:center;padding:0 24px 18px;text-align:center;color:#fff}
.k{font-size:20px;color:#f9a8d4;font-weight:800;margin-bottom:4px}.t{font-size:40px;font-weight:800;line-height:1.2;text-shadow:0 3px 12px rgba(0,0,0,.5)}
.n{position:absolute;bottom:128px;font-size:24px;font-weight:800;color:#fff;text-shadow:0 2px 8px #000}
</style></head><body>
<div class="p l" style="background-image:url('${pathToFileURL(files.get(keyOf(a.src))).href}')"></div>
<div class="p r" style="background-image:url('${pathToFileURL(files.get(keyOf(b.src))).href}')"></div>
<div class="n" style="left:20px">${esc(a.label)}</div><div class="n" style="right:20px">${esc(b.label)}</div>
<div class="vs">VS</div>
<div class="bar"><div class="k">⚖️ 밸런스 게임</div><div class="t">${esc(short)}</div></div>
</body></html>`;
}

// ── 세트별 처리 ────────────────────────────────────────
const allFiles = new Map();
for (const set of sets) {
    console.log(`\n■ ${set.title}`);
    const srcs = [...new Map(set.questions.flatMap((q) => q.options).filter((op) => op.src).map((op) => [keyOf(op.src), op.src])).values()];
    for (const src of srcs) allFiles.set(keyOf(src), await localImage(src));
    console.log(`  사진 ${srcs.length}장 준비`);

    // 검증 (이미지 주소는 아직 없으니 자리표시 주소)
    const host = new URL(process.env.SUPABASE_URL).origin;
    const credits = srcs.map((src) => {
        const c = candidate(src);
        const label = set.questions.flatMap((q) => q.options).find((op) => op.src && keyOf(op.src) === keyOf(src)).label;
        return { label, creator: (c.creator || '').replace(/\s+/g, ' ').trim().slice(0, 80) || '작성자 미상', license: c.license, source: c.source, page: c.page };
    });
    const draftFor = (urlOf) => ({
        ...(set.kind === 'budget' ? { kind: 'budget', rules: set.rules } : {}),
        title: set.title,
        description: set.description,
        questions: set.questions.map((q) => ({
            prompt: q.prompt,
            pickCount: q.pickCount || 1,
            options: q.options.map((op) => ({ id: op.id, label: op.label, ...(op.cost != null ? { cost: op.cost } : {}), ...(op.src ? { image_url: urlOf(op) } : {}) })),
        })),
        credits,
    });
    const check = validateBalanceDraft(draftFor((op) => (isUp(op.src) ? uploaded(op.src.up).image_url : `${host}/storage/v1/object/public/ugc-images/preview/${keyOf(op.src)}.jpg`)), { existingTitles: [], existingDescriptions: [] });
    if (set.kind === 'budget') console.log(`  예산 ${set.rules.budget}${set.rules.unit} (${set.rules.mode}) · 조건을 만족하는 조합 ${budgetCombos(set.questions.map((q) => q.options.map((o) => o.cost)), set.rules)}가지`);
    console.log(check.ok ? '  ✅ 검증 통과' : '  ❌ 검증 실패');
    check.errors.forEach((e) => console.log('     - ' + e));
    check.warnings.forEach((e) => console.log('     ! ' + e));
    if (!check.ok) process.exit(1);

    if (mode === 'preview') {
        const png = join(buildDir, `${set.slug}.png`);
        const ok = screenshot(sheetHtml(set, allFiles), png, 1500, 70 + set.questions.length * 215);
        const thumb = join(buildDir, `${set.slug}-thumb.png`);
        const ok2 = screenshot(thumbHtml(set, allFiles), thumb, 600, 400);
        console.log(ok ? `  시트: ${png}` : '  시트 생성 실패', ok2 ? `\n  썸네일: ${thumb}` : '\n  썸네일 생성 실패');
        continue;
    }

    // submit
    const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
    const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });
    const { data: auth, error: le } = await sb.auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
    if (le) { console.error('관리자 로그인 실패'); process.exit(1); }
    const token = auth.session.access_token, uid = auth.user.id;

    const { data: dup, error: de } = await sb.from('balance_games').select('id,status').eq('slug', set.slug);   // 제목에는 쉼표가 있어 필터에 쓸 수 없다 → 슬러그로만 확인
    if (de) { console.error('  ❌ 중복 확인 실패:', de.message); process.exit(1); }
    if (dup && dup.length) { console.log(`  이미 있음 (id ${dup[0].id}, ${dup[0].status}) — 건너뜀`); continue; }

    const urls = new Map();
    let n = 0;
    for (const src of srcs) {
        if (isUp(src)) { urls.set(keyOf(src), uploaded(src.up).image_url); continue; }   // 이미 저장소에 올라가 있는 사진은 그대로 쓴다
        const name = `${uid}/balance-${Date.now().toString(36)}-${n++}-${Math.random().toString(36).slice(2, 8)}.jpg`;
        const res = await fetch(`${SUPABASE_URL}/storage/v1/object/ugc-images/${name}`, {
            method: 'POST',
            headers: { apikey: SUPABASE_ANON_KEY, Authorization: `Bearer ${token}`, 'Content-Type': 'image/jpeg', 'x-upsert': 'false' },
            body: readFileSync(allFiles.get(keyOf(src))),
        });
        if (!res.ok) { console.error(`  업로드 실패 ${keyOf(src)}: ${res.status} ${(await res.text()).slice(0, 200)}`); process.exit(1); }
        urls.set(keyOf(src), `${SUPABASE_URL}/storage/v1/object/public/ugc-images/${name}`);
    }
    console.log(`  ⬆ 사진 ${urls.size}장 (새로 올린 것 ${n}장)`);

    const draft = draftFor((op) => urls.get(keyOf(op.src)));
    const final = validateBalanceDraft(draft, { existingTitles: [], existingDescriptions: [] });
    if (!final.ok) { console.error('  ❌ 최종 검증 실패', final.errors); process.exit(1); }

    const { data: game, error: ge } = await sb.from('balance_games').insert({ slug: set.slug, title: set.title, description: set.description, status: 'draft', source: 'curated', credits, kind: set.kind || 'classic', rules: set.kind === 'budget' ? set.rules : null }).select('id');
    if (ge) { console.error('  ❌ 세트 저장 실패:', ge.message); process.exit(1); }
    const gid = game[0].id;
    const rows = draft.questions.map((q, i) => ({ game_id: gid, position: i + 1, prompt: q.prompt, pick_count: q.pickCount, options: q.options }));
    const { error: qe } = await sb.from('balance_questions').insert(rows);
    if (qe) { console.error('  ❌ 문항 저장 실패:', qe.message, '(세트는 만들어졌으니 지우고 다시 시도)', gid); process.exit(1); }

    const png = join(buildDir, `${set.slug}-thumb.png`);
    const jpg = join(buildDir, `${set.slug}-thumb.jpg`);
    if (screenshot(thumbHtml(set, allFiles), png, 600, 400)
        && spawnSync('python', ['-I', '-c', 'import sys;from PIL import Image;Image.open(sys.argv[1]).convert("RGB").save(sys.argv[2],"JPEG",quality=82,optimize=True)', png, jpg]).status === 0) {
        const b64 = readFileSync(jpg).toString('base64');
        const { error: te } = await sb.from('balance_games').update({ thumbnail_data: `data:image/jpeg;base64,${b64}` }).eq('id', gid);
        console.log(te ? `  썸네일 저장 실패: ${te.message}` : `  썸네일 저장 (${Math.round(b64.length / 1024)}KB)`);
    }
    console.log(`  ✅ 초안 등록: ${set.title} (id ${gid}, 문항 ${rows.length}개) — 대시보드에서 검수 후 공개하세요.`);
}
