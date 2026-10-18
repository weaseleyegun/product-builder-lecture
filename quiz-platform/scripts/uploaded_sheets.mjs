// uploaded_sheets.mjs - upload_picks.mjs 가 만든 uploaded.json 의 사진을 '정답 이름'과 함께 한 장에 모아 PNG 로 만든다(올린 사진이 정답과 맞는지 눈으로 확인용).
//   node scripts/uploaded_sheets.mjs collected/img_animals/uploaded.json [--per=40] [--cols=8]   → 같은 폴더에 uploaded-1.png ...
import { writeFileSync, existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const file = process.argv.slice(2).find((a) => !a.startsWith('--'));
if (!file) { console.error('사용: node scripts/uploaded_sheets.mjs <uploaded.json> [--per=40] [--cols=8]'); process.exit(1); }
const arg = (k, d) => { const a = process.argv.find((x) => x.startsWith(`--${k}=`)); return a ? parseInt(a.split('=')[1], 10) : d; };
const PER = arg('per', 40), COLS = arg('cols', 8), W = 180;
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe', 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(existsSync);
if (!CHROME) { console.error('Chrome/Edge를 찾을 수 없습니다.'); process.exit(1); }
const items = JSON.parse(readFileSync(resolve(file), 'utf8'));
const dir = dirname(resolve(file));
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
let page = 0;
for (let i = 0; i < items.length; i += PER) {
    const chunk = items.slice(i, i + PER);
    const html = `<!doctype html><meta charset="utf-8"><style>
body{margin:0;background:#1c1c1c;color:#fff;font:14px 'Malgun Gothic',sans-serif;width:${COLS * (W + 8) + 8}px}
.g{display:flex;flex-wrap:wrap;gap:8px;padding:8px}figure{margin:0;width:${W}px}
.im{width:${W}px;height:${W}px;background:#000}.im img{width:${W}px;height:${W}px;object-fit:cover}
figcaption{font-weight:bold;font-size:16px;padding:2px 0;color:#9cf}</style><div class="g">` +
        chunk.map((u, k) => `<figure><div class="im"><img src="${esc(u.image_url)}"></div><figcaption>${i + k + 1}. ${esc(u.name)}</figcaption></figure>`).join('') + '</div>';
    const htmlPath = join(dir, `uploaded-${++page}.html`);
    const pngPath = join(dir, `uploaded-${page}.png`);
    writeFileSync(htmlPath, html, 'utf8');
    const profile = mkdtempSync(join(tmpdir(), 'us-profile-'));
    const rows = Math.ceil(chunk.length / COLS);
    spawnSync(CHROME, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--user-data-dir=${profile}`, '--virtual-time-budget=25000', `--window-size=${COLS * (W + 8) + 8},${rows * (W + 40) + 16}`, `--screenshot=${pngPath}`, pathToFileURL(htmlPath).href], { stdio: 'ignore', timeout: 120000 });
    console.log(existsSync(pngPath) ? `저장: ${pngPath}` : `실패: ${pngPath}`);
}
