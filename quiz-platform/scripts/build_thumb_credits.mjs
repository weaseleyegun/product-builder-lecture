// build_thumb_credits.mjs - content/thumb_credits.json(사진 출처)을 copyright.html 의 '썸네일 사진 출처' 목록으로 넣는다.
//
//   node scripts/build_thumb_credits.mjs [--dry]
//
//  - 공개(published) 상태인 퀴즈·월드컵·밸런스 게임의 썸네일만 적는다(초안 제목이 미리 드러나지 않게). 새로 공개한 항목이 생기면 다시 실행한다.
//  - copyright.html 안의 <!-- THUMB-CREDITS:START --> ~ <!-- THUMB-CREDITS:END --> 사이를 통째로 바꾼다.
//  - 관리자 계정(.dev.vars)으로 상태를 읽는다.
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dry = process.argv.includes('--dry');
const credits = JSON.parse(readFileSync(join(root, 'content', 'thumb_credits.json'), 'utf8'));
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { error: le } = await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
if (le) { console.error('관리자 로그인 실패'); process.exit(1); }

const published = new Set();
for (const t of ['quizzes', 'worldcups', 'balance_games']) {
    const { data, error } = await sb.from(t).select('id').eq('status', 'published');
    if (error) { console.error(error.message); process.exit(1); }
    data.forEach((r) => published.add(r.id));
}

const esc = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const short = (t) => t.replace(/ — .*/, '').replace(/^[^\p{L}\p{N}]+/u, '').trim();
function licenseLink(l) {
    const s = String(l || '').trim();
    let m = s.match(/^CC BY(-SA)? (\d\.\d)(?: ([a-z]{2}))?$/i);   // 'CC BY-SA 3.0 de' 처럼 나라 판이 붙은 것도 있다
    if (m) return `https://creativecommons.org/licenses/by${m[1] ? '-sa' : ''}/${m[2]}/${m[3] ? m[3].toLowerCase() + '/' : ''}`;
    if (/^CC0/i.test(s)) return 'https://creativecommons.org/publicdomain/zero/1.0/';
    return null;
}
// 커먼즈 작성자란에 붙어 오는 군더더기를 정리한다
function cleanCreator(c) {
    let s = String(c || '').trim();
    const flickr = s.match(/^https?:\/\/www\.flickr\.com\/photos\/([^/]+)\/?$/);
    if (flickr) return `${flickr[1]} (Flickr)`;
    s = s.replace(/^User:/, '').replace(/^Dieses Foto ist von (.+?) Achtung.*$/, '$1');
    return s;
}
const KIND = { quiz: '퀴즈', worldcup: '월드컵', balance: '밸런스 게임' };
const rows = credits.filter((c) => published.has(c.id));
const li = (c) => {
    const lic = licenseLink(c.license);
    const licHtml = lic ? `<a href="${esc(lic)}" rel="noopener nofollow" target="_blank">${esc(c.license)}</a>` : esc(c.license || '');
    const page = c.page && /^https:\/\/commons\.wikimedia\.org\//.test(c.page) ? ` · <a href="${esc(c.page)}" rel="noopener nofollow" target="_blank">원본 파일</a>` : '';
    return `<li><strong>${esc(short(c.title))}</strong> (${KIND[c.kind] || ''}) — ${esc(cleanCreator(c.creator || '작자 미상').slice(0, 80))}, ${licHtml}${page}</li>`;
};
const html = [
    '<!-- THUMB-CREDITS:START -->',
    '            <h2>5. 썸네일 사진 출처</h2>',
    '            <p>목록 카드의 대표 사진은 위키미디어 커먼즈에 CC0·퍼블릭 도메인·CC BY·CC BY-SA 로 공개된 사진이거나, 퀴즈·월드컵 정답 해설에 출처를 적어 둔 사진입니다. 사진은 카드 비율에 맞게 잘라 사용했습니다. 출처가 잘못되었거나 빠졌다면 위 이메일로 알려 주세요.</p>',
    '            <ul>',
    ...rows.map((c) => '                ' + li(c)),
    '            </ul>',
    '            <!-- THUMB-CREDITS:END -->',
].join('\n');

const file = join(root, 'copyright.html');
let page = readFileSync(file, 'utf8');
const crlf = page.includes('\r\n');
page = page.replace(/\r\n/g, '\n');
const re = /[ \t]*<!-- THUMB-CREDITS:START -->[\s\S]*?<!-- THUMB-CREDITS:END -->/;
if (re.test(page)) page = page.replace(re, html.replace(/^/, '            ').replace(/^ {12}( {12})/, '$1'));
else {
    const anchor = /(<h2>4\. 안내<\/h2>\s*<p>[\s\S]*?<\/p>)/;
    if (!anchor.test(page)) { console.error('삽입 위치(4. 안내)를 찾지 못했습니다.'); process.exit(1); }
    page = page.replace(anchor, `$1\n\n            ${html.trimStart()}`);
}
console.log(`공개 중 ${rows.length}개 / 전체 ${credits.length}개 기록 → copyright.html`);
if (dry) { console.log(html.split('\n').slice(0, 14).join('\n')); process.exit(0); }
writeFileSync(file, crlf ? page.replace(/\n/g, '\r\n') : page, 'utf8');
