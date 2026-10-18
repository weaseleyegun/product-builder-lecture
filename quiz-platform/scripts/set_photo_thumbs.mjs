// set_photo_thumbs.mjs - 퀴즈·월드컵·밸런스 게임의 목록 카드 썸네일을 "사진 한 장"으로 바꾼다.
//
//   node scripts/set_photo_thumbs.mjs [content/thumb_picks.json] [--save] [--only=<id앞8자,...>]
//
//  - picks.json: [{ table, kind, id, title, url, credit: { creator, license, page, source, file } }, ...]
//      (콘텐츠에 이미 들어 있는 사진이거나, 위키미디어 커먼즈의 CC0/PD/CC BY/CC BY-SA 사진 — 눈으로 보고 골랐다)
//  - 기본은 미리보기만: 640×360(16:9) JPEG 를 collected/thumbs/out/ 에 만들고 contact.png 로 모아 보여 준다.
//    --save 를 주면 thumbnail_data 에 저장하고 thumbnail_url 은 비운다(thumbnail_url 이 있으면 그쪽이 우선하므로).
//    저장하면 content/thumb_credits.json 도 갱신한다 — 사진 출처(작성자·라이선스)는 copyright.html 의 '썸네일 사진 출처'가 된다(build_thumb_credits.mjs).
//  - 세로로 긴 사진은 위쪽(얼굴)을 남기도록 위에 가깝게 자른다. 필요: Python + Pillow, 헤드리스 Chrome/Edge(미리보기 시트).
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const picksFile = resolve(root, args.find((a) => !a.startsWith('--')) || 'content/thumb_picks.json');
const save = args.includes('--save');
const onlyArg = args.find((a) => a.startsWith('--only='));
const only = onlyArg ? onlyArg.slice(7).split(',') : null;
const picks = JSON.parse(readFileSync(picksFile, 'utf8')).filter((p) => !only || only.includes(p.id.slice(0, 8)));
const UA = { 'User-Agent': 'QuizRankImageCuration/1.0 (admin@quiz-rank.com)' };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const outDir = join(root, 'collected', 'thumbs', 'out');
mkdirSync(outDir, { recursive: true });
const tmp = mkdtempSync(join(tmpdir(), 'photo-thumbs-'));

const PY = [
    'import sys',
    'from PIL import Image',
    'im = Image.open(sys.argv[1]).convert("RGB")',
    'w, h = im.size',
    'tw, th = 16, 9',
    'if w * th >= h * tw:',
    '    cw, ch = int(round(h * tw / th)), h',
    '    left, top = (w - cw) // 2, 0',
    'else:',
    '    cw, ch = w, int(round(w * th / tw))',
    '    left, top = 0, int((h - ch) * 0.25)',
    'im = im.crop((left, top, left + cw, top + ch)).resize((640, 360), Image.LANCZOS)',
    'im.save(sys.argv[2], "JPEG", quality=80, optimize=True, progressive=True)',
].join('\n');

async function download(url) {
    for (let attempt = 0; attempt < 6; attempt++) {
        const r = await fetch(url, { headers: UA });
        if (r.ok && /image/.test(r.headers.get('content-type') || '')) return Buffer.from(await r.arrayBuffer());
        await sleep(2500 * (attempt + 1));
    }
    return null;
}

let sb = null;
if (save) {
    dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
    sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
    const { error } = await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
    if (error) { console.error('관리자 로그인 실패'); process.exit(1); }
}

const creditsFile = join(root, 'content', 'thumb_credits.json');
const credits = existsSync(creditsFile) ? JSON.parse(readFileSync(creditsFile, 'utf8')) : [];
const made = [];
for (const [i, p] of picks.entries()) {
    const id8 = p.id.slice(0, 8);
    const src = join(tmp, `${id8}.src`), dst = join(outDir, `${id8}.jpg`);
    const buf = await download(p.url);
    if (!buf) { console.log('내려받기 실패:', id8, p.title.slice(0, 24)); continue; }
    writeFileSync(src, buf);
    const run = spawnSync('python', ['-I', '-c', PY, src, dst], { encoding: 'utf8' });
    if (run.status !== 0 || !existsSync(dst)) { console.log('변환 실패:', id8, (run.stderr || '').split('\n').slice(-2).join(' ')); continue; }
    const jpg = readFileSync(dst);
    made.push({ id8, title: p.title, kb: Math.round(jpg.length / 1024) });
    if (save) {
        const table = p.table;
        const { error } = await sb.from(table).update({ thumbnail_data: `data:image/jpeg;base64,${jpg.toString('base64')}`, thumbnail_url: null }).eq('id', p.id);
        if (error) { console.log('저장 실패:', id8, error.message); continue; }
        const row = { id: p.id, kind: p.kind, title: p.title, ...p.credit };
        const at = credits.findIndex((c) => c.id === p.id);
        if (at >= 0) credits[at] = row; else credits.push(row);
    }
    console.log(`${save ? '저장' : '미리보기'} ${i + 1}/${picks.length} ${id8} ${Math.round(jpg.length / 1024)}KB ${p.title.slice(0, 30)}`);
    await sleep(save ? 150 : 700);
}
if (save) writeFileSync(creditsFile, JSON.stringify(credits, null, 1));

// 미리보기 시트
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(existsSync);
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const per = 24;
for (let s = 0; s * per < made.length && CHROME; s++) {
    const chunk = made.slice(s * per, (s + 1) * per);
    const html = `<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#111;color:#ddd;font:12px 'Malgun Gothic',sans-serif;width:1500px}.g{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;padding:8px}figure{margin:0}img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block}figcaption{padding:2px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}</style><div class="g">` +
        chunk.map((m) => `<figure><img src="${pathToFileURL(join(outDir, m.id8 + '.jpg')).href}"><figcaption>${m.id8} · ${m.kb}KB · ${esc(m.title.slice(0, 40))}</figcaption></figure>`).join('') + '</div>';
    const htmlPath = join(outDir, `contact-${s + 1}.html`), pngPath = join(outDir, `contact-${s + 1}.png`);
    writeFileSync(htmlPath, html, 'utf8');
    const profile = mkdtempSync(join(tmpdir(), 'pt-profile-'));
    const rows = Math.ceil(chunk.length / 4);
    spawnSync(CHROME, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--user-data-dir=${profile}`, '--virtual-time-budget=15000', `--window-size=1500,${rows * 400 + 20}`, `--screenshot=${pngPath}`, pathToFileURL(htmlPath).href], { stdio: 'ignore', timeout: 120000 });
    console.log(existsSync(pngPath) ? `시트: ${pngPath}` : `시트 실패: ${pngPath}`);
}
const total = made.reduce((a, m) => a + m.kb, 0);
console.log(`${made.length}개 ${save ? '저장' : '만듦(미리보기)'}, 평균 ${made.length ? Math.round(total / made.length) : 0}KB`);
