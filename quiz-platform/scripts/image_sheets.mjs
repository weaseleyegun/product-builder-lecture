// image_sheets.mjs - 이미지 퀴즈의 사진↔정답을 눈으로 대조하기 위한 컨택트 시트(HTML)를 만든다.
//   node scripts/image_sheets.mjs <출력폴더>   → <출력폴더>/sheet-N.html (한 장에 24개), 퀴즈별로 이어서 나열
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const out = process.argv[2];
if (!out) { console.error('사용: node scripts/image_sheets.mjs <출력폴더>'); process.exit(1); }
mkdirSync(out, { recursive: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
const { data: quizzes } = await sb.from('quizzes').select('id,title,status,reveal_mode').in('status', ['published', 'draft']).not('reveal_mode', 'is', null).order('created_at');
const cells = [];
for (const q of quizzes) {
    const { data: kids } = await sb.from('quiz_questions').select('answer,video_id,reveal').eq('quiz_id', q.id).like('video_id', 'http%').order('created_at');
    (kids || []).forEach((k, i) => cells.push({ quiz: q.title.slice(0, 22), n: i + 1, answer: k.answer, url: k.video_id }));
}
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const PER = 24;
let pages = 0;
for (let i = 0; i < cells.length; i += PER) {
    const chunk = cells.slice(i, i + PER);
    const html = `<!doctype html><meta charset=utf-8><style>body{background:#1c1c1c;color:#eee;font:12px sans-serif;margin:6px;display:grid;grid-template-columns:repeat(6,1fr);gap:6px;width:940px}figure{margin:0}img{width:100%;height:140px;object-fit:contain;background:#000}b{color:#9cf}.q{color:#999;font-size:10px}</style>` +
        chunk.map((c) => `<figure><img src="${esc(c.url)}" loading="eager"><figcaption><b>${esc(c.answer)}</b><br><span class="q">${esc(c.quiz)} #${c.n}</span></figcaption></figure>`).join('');
    writeFileSync(join(out, `sheet-${++pages}.html`), html);
}
console.log(`${cells.length}장, ${pages}페이지`);
