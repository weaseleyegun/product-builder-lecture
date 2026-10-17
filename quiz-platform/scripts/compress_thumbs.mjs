// compress_thumbs.mjs - 목록 카드가 원본 큰 이미지를 썸네일로 쓰는 항목(thumbnail_url)을 640px JPEG로 줄여 thumbnail_data에 저장한다.
//   node scripts/compress_thumbs.mjs [--dry] [--min-kb=120]
// - 대상: 공개 퀴즈·월드컵 중 thumbnail_url 이 있고 원본이 --min-kb 이상인 것. 저장 후 thumbnail_url 은 비운다(목록은 /api/thumb 로 가벼운 이미지를 받는다).
// - 원본 이미지는 퀴즈 문제에도 쓰이므로 지우지 않는다. 필요: Python + Pillow.
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, writeFileSync, readFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dry = process.argv.includes('--dry');
const minArg = process.argv.find((a) => a.startsWith('--min-kb='));
const MIN = (minArg ? parseInt(minArg.slice(9), 10) : 120) * 1024;
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { error: le } = await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
if (le) { console.error('관리자 로그인 실패'); process.exit(1); }
const dir = mkdtempSync(join(tmpdir(), 'compress-thumbs-'));
let done = 0, saved = 0;
try {
    for (const table of ['quizzes', 'worldcups']) {
        const { data, error } = await sb.from(table).select('id, title, thumbnail_url').eq('status', 'published').not('thumbnail_url', 'is', null);
        if (error) { console.error(error.message); process.exit(1); }
        for (const r of data) {
            if (!/^https:\/\//.test(r.thumbnail_url)) continue;
            const res = await fetch(r.thumbnail_url);
            if (!res.ok) { console.log('  건너뜀(받기 실패):', r.title.slice(0, 20), res.status); continue; }
            const buf = Buffer.from(await res.arrayBuffer());
            if (buf.length < MIN) continue;
            const src = join(dir, 'src.bin'), out = join(dir, 'out.jpg');
            writeFileSync(src, buf);
            const conv = spawnSync('python', ['-I', '-c', 'import sys;from PIL import Image;im=Image.open(sys.argv[1]).convert("RGB");im.thumbnail((640,640));im.save(sys.argv[2],"JPEG",quality=78,optimize=True)', src, out]);
            if (conv.status !== 0 || !existsSync(out)) { console.log('  건너뜀(변환 실패):', r.title.slice(0, 20)); continue; }
            const small = readFileSync(out);
            console.log(`  ${r.title.slice(0, 24)}: ${Math.round(buf.length / 1024)}KB → ${Math.round(small.length / 1024)}KB`);
            if (dry) continue;
            const { error: ue } = await sb.from(table).update({ thumbnail_data: `data:image/jpeg;base64,${small.toString('base64')}`, thumbnail_url: null }).eq('id', r.id);
            if (ue) console.log('  저장 실패:', ue.message); else { done++; saved += buf.length - small.length; }
        }
    }
} finally { rmSync(dir, { recursive: true, force: true }); }
console.log(dry ? '--dry: 변경 없음' : `완료: ${done}개, 약 ${Math.round(saved / 1024)}KB 절감`);
