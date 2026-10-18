// upload_picks.mjs - collect_images.mjs 로 모은 후보 중 고른 사진을 줄여서 저장소(ugc-images)에 올리고, 출처(크레딧)와 함께 JSON 으로 남긴다.
//
//   node scripts/upload_picks.mjs <picks.json> <out.json> [--dry]
//   picks.json: [{ "name": "된장찌개", "dir": "wc_food", "label": "된장찌개", "index": 2 }, ...]   (dir 은 collected/ 아래 폴더, label·index 는 candidates.json 의 항목)
//   out.json  : [{ name, image_url, credit: { label, creator, license, source, page } }, ...]   → content/extend/*.mjs 가 읽어 월드컵·퀴즈에 덧붙인다.
//
// - 허용 라이선스(CC0/PD/CC BY/CC BY-SA)가 아닌 후보는 거부한다. 이미 올린 항목은 out.json 에서 재사용한다(다시 실행해도 중복 업로드하지 않음).

import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const [picksFile, outFile] = process.argv.slice(2).filter((a) => !a.startsWith('--'));
const dry = process.argv.includes('--dry');
if (!picksFile || !outFile) { console.error('사용: node scripts/upload_picks.mjs <picks.json> <out.json> [--dry]'); process.exit(1); }
const picks = JSON.parse(readFileSync(resolve(picksFile), 'utf8'));
const done = existsSync(resolve(outFile)) ? JSON.parse(readFileSync(resolve(outFile), 'utf8')) : [];
const UA = { 'User-Agent': 'QuizRankImageCuration/1.0 (admin@quiz-rank.com)' };
const OK_LICENSE = /^(cc0|pdm|public domain|pd|cc[- ]by(?![- ]n[cd])(?:[- ]sa)?)\b/i;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tmp = join(root, 'collected', '_upload_tmp');
mkdirSync(tmp, { recursive: true });

dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });
let token = null, uid = null;
if (!dry) {
    const { data, error } = await sb.auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
    if (error) { console.error('관리자 로그인 실패'); process.exit(1); }
    token = data.session.access_token; uid = data.user.id;
}

const cache = {};
async function download(c) {
    for (let attempt = 0; attempt < 6; attempt++) {
        const r = await fetch(c.thumb, { headers: UA });
        if (r.ok && /image/.test(r.headers.get('content-type') || '')) return Buffer.from(await r.arrayBuffer());
        await sleep(3000 * (attempt + 1));
    }
    throw new Error('내려받기 실패: ' + c.thumb);
}

const out = [...done];
let n = 0;
for (const p of picks) {
    if (out.some((o) => o.name === p.name)) continue;
    cache[p.dir] ??= JSON.parse(readFileSync(join(root, 'collected', p.dir, 'candidates.json'), 'utf8'));
    const row = cache[p.dir].find((r) => r.label === p.label);
    const c = row && row.candidates[p.index];
    if (!c) { console.error('후보 없음:', JSON.stringify(p)); process.exit(1); }
    if (!OK_LICENSE.test(c.license || '')) { console.error('허용되지 않는 라이선스:', p.name, c.license); process.exit(1); }
    if (dry) { console.log('ok', p.name, c.license); continue; }
    const raw = join(tmp, `${process.pid}-${n}.raw`), jpg = join(tmp, `${process.pid}-${n}.jpg`);
    writeFileSync(raw, await download(c));
    const conv = spawnSync('python', ['-I', '-c', 'import sys;from PIL import Image,ImageOps;im=ImageOps.exif_transpose(Image.open(sys.argv[1])).convert("RGB");im.thumbnail((900,900));im.save(sys.argv[2],"JPEG",quality=82,optimize=True)', raw, jpg]);
    if (conv.status !== 0 || !existsSync(jpg)) { console.error('JPEG 변환 실패:', p.name); process.exit(1); }
    const name = `${uid}/pick-${Date.now().toString(36)}-${n}-${Math.random().toString(36).slice(2, 8)}.jpg`;
    const res = await fetch(`${SUPABASE_URL}/storage/v1/object/ugc-images/${name}`, {
        method: 'POST',
        headers: { apikey: SUPABASE_ANON_KEY, Authorization: `Bearer ${token}`, 'Content-Type': 'image/jpeg', 'x-upsert': 'false' },
        body: readFileSync(jpg),
    });
    if (!res.ok) { console.error('업로드 실패:', p.name, res.status, (await res.text()).slice(0, 120)); process.exit(1); }
    out.push({
        name: p.name,
        image_url: `${SUPABASE_URL}/storage/v1/object/public/ugc-images/${name}`,
        credit: { label: p.name, creator: (c.creator || '').replace(/\s+/g, ' ').trim().slice(0, 80) || '작성자 미상', license: c.license, source: c.source, page: c.page },
    });
    writeFileSync(resolve(outFile), JSON.stringify(out, null, 1));   // 중간 저장(중단돼도 이어서 가능)
    n++;
    if (n % 10 === 0) console.log(`  ${n}/${picks.length}`);
    await sleep(900);
}
writeFileSync(resolve(outFile), JSON.stringify(out, null, 1));
console.log(dry ? '--dry: 업로드하지 않았습니다.' : `완료: ${out.length}개`);
