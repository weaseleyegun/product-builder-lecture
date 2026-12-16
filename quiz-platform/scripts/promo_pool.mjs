// promo_pool.mjs - 홍보 소재 읽기 CLI. Python 홍보 단계가 호출한다.
//   node scripts/promo_pool.mjs <pool|refstats> <in.json> <out.json>
//   pool      → {generated_at, questions:[PoolQ]}  (공개 읽기: anon key, 로그인 없음)
//   refstats  → Worker GET /api/admin/stats/ref 응답 그대로 (관리자 로그인)
// in.json 은 받기만 하고 쓰지 않는다(Python 호출 규약 [cli, cmd, in, out] 에 맞춤).
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { readPool, refstatsCmd } from './lib/promo_pool.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');

export async function main(argv) {
    const [cmd, , outPath] = argv;
    if (!['pool', 'refstats'].includes(cmd) || !outPath) throw new Error('사용: promo_pool.mjs <pool|refstats> <in.json> <out.json>');
    let out;
    if (cmd === 'pool') {
        dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
        const { SUPABASE_URL, SUPABASE_ANON_KEY } = process.env;
        if (!SUPABASE_URL || !SUPABASE_ANON_KEY) throw new Error('.dev.vars 에 SUPABASE_URL / SUPABASE_ANON_KEY 가 필요합니다.');
        const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });
        out = { generated_at: new Date().toISOString(), questions: await readPool(sb) };
    } else {
        const { adminLogin } = await import('./gen_song_quiz.mjs');
        out = await refstatsCmd({ token: await adminLogin(), api: process.env.QUIZRANK_API || 'https://quiz-platform-worker.rlaehrjs03.workers.dev' });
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
