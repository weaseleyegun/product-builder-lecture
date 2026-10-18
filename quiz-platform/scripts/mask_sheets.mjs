// mask_sheets.mjs - 가림막(mask) 이미지 퀴즈용 좌표를 정하기 위한 격자 시트. 그림을 원래 비율 그대로 그리고 10% 격자(번호)를 겹친다.
//   node scripts/mask_sheets.mjs <picks.json> [--masks=masks.json] [--per=8] [--cols=4]
//   picks.json : [{ name, dir, label, index }]  (candidates.json 의 썸네일 주소를 쓴다 — upload_picks.mjs 와 같은 형식)
//   masks.json : { "이름": { x, y, w, h } }  (x,y = 상자 중심 %, w,h = 크기 %)  있으면 빨간 반투명 상자를 겹쳐 검증한다.
// 격자 숫자는 퍼센트다: 가로 숫자 = x, 세로 숫자 = y.
import { readFileSync, writeFileSync, existsSync, mkdtempSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join, resolve, dirname } from 'node:path';
import { pathToFileURL } from 'node:url';

const file = process.argv.slice(2).find((a) => !a.startsWith('--'));
if (!file) { console.error('사용: node scripts/mask_sheets.mjs <picks.json> [--masks=masks.json] [--per=8] [--cols=4]'); process.exit(1); }
const opt = (k, d) => { const a = process.argv.find((x) => x.startsWith(`--${k}=`)); return a ? a.split('=')[1] : d; };
const PER = parseInt(opt('per', '8'), 10), COLS = parseInt(opt('cols', '4'), 10);
const masks = opt('masks', null) ? JSON.parse(readFileSync(resolve(opt('masks')), 'utf8')) : {};
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(existsSync);
if (!CHROME) { console.error('Chrome/Edge를 찾을 수 없습니다.'); process.exit(1); }
const picks = JSON.parse(readFileSync(resolve(file), 'utf8'));
const outDir = dirname(resolve(file));
const root = join(dirname(new URL(import.meta.url).pathname.replace(/^\//, '')), '..');
const candCache = {};
const cand = (p) => {
    const f = join(root, 'collected', p.dir, 'candidates.json');
    candCache[f] = candCache[f] || JSON.parse(readFileSync(f, 'utf8'));
    return candCache[f].find((r) => r.label === p.label).candidates[p.index];
};
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const CELL = 372;
let page = 0;
for (let i = 0; i < picks.length; i += PER) {
    const chunk = picks.slice(i, i + PER);
    const cells = chunk.map((p) => {
        const c = cand(p);
        const m = masks[p.name];
        const box = m ? `<div class="mask" style="left:${m.x - m.w / 2}%;top:${m.y - m.h / 2}%;width:${m.w}%;height:${m.h}%"></div>` : '';
        const ticks = [...Array(9)].map((_, k) => `<i class="v" style="left:${(k + 1) * 10}%"><b>${(k + 1) * 10}</b></i><i class="h" style="top:${(k + 1) * 10}%"><b>${(k + 1) * 10}</b></i>`).join('');
        return `<figure><div class="t">${esc(p.name)}${m ? ` <small>x${m.x} y${m.y} w${m.w} h${m.h}</small>` : ''}</div><div class="im"><img src="${esc(c.thumb)}" referrerpolicy="no-referrer">${ticks}${box}</div></figure>`;
    }).join('');
    const html = `<!doctype html><meta charset="utf-8"><style>
body{margin:0;background:#1c1c1c;color:#fff;font:14px 'Malgun Gothic',sans-serif;width:${COLS * (CELL + 12) + 12}px}
.g{display:flex;flex-wrap:wrap;gap:12px;padding:12px}figure{margin:0;width:${CELL}px}
.t{font-weight:bold;font-size:16px;color:#9cf;height:22px;white-space:nowrap;overflow:hidden}.t small{color:#fc6;font-weight:normal}
.im{position:relative;display:inline-block;line-height:0;background:#000}.im img{max-width:${CELL}px;max-height:${CELL}px;display:block}
i{position:absolute;pointer-events:none}i.v{top:0;bottom:0;border-left:1px solid rgba(255,255,255,.35)}i.h{left:0;right:0;border-top:1px solid rgba(255,255,255,.35)}
i b{position:absolute;font:bold 10px sans-serif;color:#ff0;background:rgba(0,0,0,.55);line-height:1.1;padding:0 2px}i.v b{top:0;left:1px}i.h b{left:0;top:1px}
.mask{position:absolute;background:rgba(255,0,0,.55);outline:2px solid #f00}</style><div class="g">${cells}</div>`;
    const htmlPath = join(outDir, `mask-${++page}.html`);
    const pngPath = join(outDir, `mask-${page}.png`);
    writeFileSync(htmlPath, html, 'utf8');
    const profile = mkdtempSync(join(tmpdir(), 'ms-profile-'));
    const rows = Math.ceil(chunk.length / COLS);
    spawnSync(CHROME, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--user-data-dir=${profile}`, '--virtual-time-budget=25000', `--window-size=${COLS * (CELL + 12) + 12},${rows * (CELL + 52) + 24}`, `--screenshot=${pngPath}`, pathToFileURL(htmlPath).href], { stdio: 'ignore', timeout: 120000 });
    console.log(existsSync(pngPath) ? `저장: ${pngPath}` : `실패: ${pngPath}`);
}
