// candidate_sheets.mjs - collect_images.mjs search 결과(candidates.json)를 PNG 컨택트 시트로 만들어 눈으로 고르기 쉽게 한다.
//   node scripts/candidate_sheets.mjs collected/balance_food [--rows=3]   → collected/balance_food/cand-1.png ...
//  - 한 장에 --rows 개 라벨(기본 3), 후보마다 큰 번호(#index)와 라이선스를 표시한다. 헤드리스 Chrome/Edge 필요.
import { readFileSync, writeFileSync, existsSync, mkdtempSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const dir = process.argv[2] && resolve(process.argv[2]);
if (!dir) { console.error('사용: node scripts/candidate_sheets.mjs <폴더> [--rows=3]'); process.exit(1); }
const rowsArg = process.argv.find((a) => a.startsWith('--rows='));
const ROWS = rowsArg ? parseInt(rowsArg.slice(7), 10) : 3;
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(existsSync);
if (!CHROME) { console.error('Chrome/Edge를 찾을 수 없습니다.'); process.exit(1); }

const cands = JSON.parse(readFileSync(join(dir, 'candidates.json'), 'utf8'));
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
let page = 0;
for (let i = 0; i < cands.length; i += ROWS) {
    const chunk = cands.slice(i, i + ROWS);
    const html = `<!doctype html><meta charset="utf-8"><style>
body{margin:0;background:#1c1c1c;color:#eee;font:14px 'Malgun Gothic',sans-serif;width:1500px}
.row{padding:8px 10px;border-bottom:3px solid #444}.row>b{font-size:20px;color:#9cf}.c{display:flex;gap:8px;margin-top:6px}
figure{margin:0;width:140px}.im{position:relative;width:140px;height:140px;background:#000}.im img{width:140px;height:140px;object-fit:cover}
.n{position:absolute;left:0;top:0;background:#e11d48;color:#fff;font:bold 20px sans-serif;padding:0 8px}
figcaption{font-size:10px;color:#aaa;line-height:1.2;height:36px;overflow:hidden}</style>` +
        chunk.map((r) => `<div class="row"><b>${esc(r.label)}</b> <small>${esc(r.query)}</small><div class="c">${r.candidates.map((c, k) => `<figure><div class="im"><img src="${esc(c.thumb)}" referrerpolicy="no-referrer"><span class="n">${k}</span></div><figcaption>${esc(c.license)} · ${esc((c.title || '').slice(0, 34))}</figcaption></figure>`).join('')}</div></div>`).join('');
    const htmlPath = join(dir, `cand-${++page}.html`);
    const pngPath = join(dir, `cand-${page}.png`);
    writeFileSync(htmlPath, html, 'utf8');
    const profile = mkdtempSync(join(tmpdir(), 'cs-profile-'));
    const height = chunk.length * 230 + 20;
    spawnSync(CHROME, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--user-data-dir=${profile}`, '--virtual-time-budget=20000', `--window-size=1500,${height}`, `--screenshot=${pngPath}`, pathToFileURL(htmlPath).href], { stdio: 'ignore', timeout: 120000 });
    console.log(existsSync(pngPath) ? `저장: ${pngPath}` : `실패: ${pngPath}`);
}
