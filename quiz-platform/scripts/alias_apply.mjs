// alias_apply.mjs - 별칭 파이프라인 결과(results.jsonl)를 Worker 엔드포인트로 반영하고, 변경을 되돌리는 SQL 을 만든다.
//
//   node scripts/alias_apply.mjs <run_dir> [--approve FILE] [--api URL] [--apply] [--live] [--chunk N]
//       기본은 DRY-RUN(서버가 검증만 하고 아무것도 쓰지 않는다). --apply 가 있어야 반영한다.
//       --live 는 운영 Worker(LIVE_API), 기본 대상은 http://127.0.0.1:8787(wrangler dev — 같은 .dev.vars 의 실제 DB 에 연결되므로 --apply 는 어디든 실제 반영이다).
//       HIGH 별칭은 항상, LOW 별칭·표시 이름은 --approve 파일(approve.template.json 에서 "approve": true 로 바꾼 것)에 든 것만 보낸다.
//   node scripts/alias_apply.mjs --rollback-sql <batch_id>
//       alias_changes 를 읽어 되돌리는 SQL 만 출력한다(DB 쓰기 없음). 실행은 사람이 한다(Supabase SQL 편집기).
//
// 관리자 비밀번호·토큰은 .dev.vars 에서만 읽고 출력하지 않는다. batch_id = run_dir 폴더 이름.
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildItems, chunk, rollbackSql, parseArgs, tallyResults, pairResults, postWithRetry } from './lib/alias_apply.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const USAGE = '사용: node scripts/alias_apply.mjs <run_dir> [--approve FILE] [--api URL] [--apply] [--live] [--chunk N]\n      node scripts/alias_apply.mjs --rollback-sql <batch_id>';

let opts;
try { opts = parseArgs(process.argv.slice(2)); } catch (e) { console.error(e.message + '\n' + USAGE); process.exit(2); }

dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { SUPABASE_URL, SUPABASE_ANON_KEY, ADMIN_EMAIL, ADMIN_PASSWORD } = process.env;
if (!SUPABASE_URL || !SUPABASE_ANON_KEY || !ADMIN_EMAIL || !ADMIN_PASSWORD) { console.error('.dev.vars 에 SUPABASE_URL / SUPABASE_ANON_KEY / ADMIN_EMAIL / ADMIN_PASSWORD 가 필요합니다.'); process.exit(1); }
const sb = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, { auth: { persistSession: false } });
const { data: auth, error: loginError } = await sb.auth.signInWithPassword({ email: ADMIN_EMAIL, password: ADMIN_PASSWORD });
if (loginError || !auth || !auth.session) { console.error('관리자 로그인 실패'); process.exit(1); }
const token = auth.session.access_token;

if (opts.mode === 'rollback') {
    const { data, error } = await sb.from('alias_changes').select('*').eq('batch_id', opts.batchId).order('created_at', { ascending: false });
    if (error) { console.error('alias_changes 조회 실패:', error.message); process.exit(1); }
    console.log(rollbackSql(data));
    process.exit(0);
}

const runDir = resolve(opts.runDir);
const resultsPath = join(runDir, 'results.jsonl');
if (!existsSync(resultsPath)) { console.error(`results.jsonl 이 없습니다: ${resultsPath}`); process.exit(1); }
const batchId = basename(runDir);
if (!/^[A-Za-z0-9_-]{6,64}$/.test(batchId)) { console.error(`폴더 이름 '${batchId}' 이 batch_id 규칙([A-Za-z0-9_-]{6,64})에 맞지 않습니다.`); process.exit(2); }

const results = readFileSync(resultsPath, 'utf8').split('\n').filter((l) => l.trim()).map((l) => JSON.parse(l));
const approvals = opts.approve ? JSON.parse(readFileSync(resolve(opts.approve), 'utf8')) : [];
const items = buildItems(results, approvals);
const chunks = chunk(items, opts.chunkSize);
console.log(`모드: ${opts.apply ? 'APPLY(실제 반영)' : 'DRY-RUN(쓰기 없음)'} → ${opts.api} · batch_id=${batchId} · 항목 ${items.length}개 (요청 ${chunks.length}번)`);
if (!items.length) { console.log('보낼 항목이 없습니다(HIGH 별칭도 승인된 항목도 없음).'); process.exit(0); }

const model = (results.find((r) => r.model) || {}).model || null;
const responses = [];
for (const [i, c] of chunks.entries()) {
    let res;
    try {
        res = await postWithRetry(`${opts.api}/api/admin/aliases/apply`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
            body: JSON.stringify({ batch_id: batchId, model, dry_run: !opts.apply, items: c }),
        }, { sleep: (ms) => { process.stdout.write(`  요청 ${i + 1} 재시도 대기 ${ms / 1000}s\r`); return new Promise((r) => setTimeout(r, ms)); } });
    } catch (e) { console.error(`요청 ${i + 1}/${chunks.length} 실패(연결): ${e.message}`); process.exit(1); }
    if (!res.ok) { console.error(`요청 ${i + 1}/${chunks.length} 실패: HTTP ${res.status} ${(await res.text()).slice(0, 200)}`); process.exit(1); }
    responses.push((await res.json()).results);
    process.stdout.write(`  요청 ${i + 1}/${chunks.length} 완료\r`);
}
const t = tallyResults(responses);
console.log('\n상태별:', t.statuses);
if (Object.keys(t.reasons).length) console.log('건너뜀/거절 사유별:', t.reasons);
// 항목 단위 기록(어느 문제가 applied/rejected/not_found 였는지)을 run_dir 에 남긴다 — docs/private/ 아래라 커밋되지 않는다.
const reportPath = join(runDir, `apply-${opts.apply ? 'apply' : 'dryrun'}-${new Date().toISOString().replace(/[:.]/g, '-')}.json`);
writeFileSync(reportPath, JSON.stringify({ batch_id: batchId, api: opts.api, apply: opts.apply, generated_at: new Date().toISOString(), items: pairResults(chunks, responses) }, null, 1));
console.log('항목별 기록:', reportPath);
if (!opts.apply) console.log('DRY-RUN 입니다. 실제로 반영하려면 --apply 를 붙여 다시 실행하세요.');
