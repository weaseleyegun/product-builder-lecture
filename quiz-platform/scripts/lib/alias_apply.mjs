// scripts/lib/alias_apply.mjs - 별칭 파이프라인 결과 → Worker 요청 항목, 인자 파싱, 롤백 SQL (순수 함수; 네트워크·DB 접근 없음)
import AnswerMatch from '../../js/utils/answer-match.js';

const norm = (s) => AnswerMatch.normalize(s);
const BATCH_ID_RE = /^[A-Za-z0-9_-]{6,64}$/;

// Worker 호출 수 = 1(문제 조회) + 퀴즈 문제 페이지 수(최대 10) + 1(로그) + 바뀐 문제 수 → 최악에도 무료 플랜 서브요청 한도(요청당 50회) 아래로
export const DEFAULT_CHUNK = 30;
export const DEFAULT_API = 'http://127.0.0.1:8787';
export const LIVE_API = 'https://quiz-platform-worker.rlaehrjs03.workers.dev';   // 사이트(quiz-rank.com)는 정적 페이지라 /api 가 없다 — 화면(js)이 부르는 Worker 주소

const summaryOf = (sources, yt) => `${(sources || []).join('+')}${yt ? ` (유튜브 제목 ${yt}곳)` : ''}`;

// results: results.jsonl 한 줄씩 파싱한 EnrichResult[] / approvals: approve.template.json 에서 사람이 승인한 항목
//   - HIGH 별칭은 항상 적용, LOW 별칭·표시 이름은 approve:true 인 것만(곡 키 + 정규화한 별칭으로 맞춘다)
//   - 곡의 모든 문제에 항목 하나씩(별칭 항목이 먼저, 표시 이름 항목이 뒤)
export function buildItems(results, approvals = []) {
    const approved = approvals.filter((a) => a && a.approve === true);
    const approvedAlias = new Set(approved.filter((a) => a.alias).map((a) => `${a.song_key}::${norm(a.alias)}`));
    const approvedDisplay = new Set(approved.filter((a) => a.display).map((a) => `${a.song_key}::${norm(a.display)}`));
    const aliasItems = [];
    const displayItems = [];
    for (const r of results) {
        if (r.error) continue;
        const key = r.song.key;
        const use = (r.aliases || []).filter((a) => a.grade === 'HIGH' || approvedAlias.has(`${key}::${norm(a.text)}`));
        for (const q of r.song.questions || []) {
            if (use.length) {
                aliasItems.push({
                    question_id: q.id, kind: 'aliases', aliases: use.map((a) => a.text),
                    evidence_summary: use.map((a) => `${a.text}: ${summaryOf(a.sources, a.yt_hits)}`).join('; ').slice(0, 500),
                });
            }
            if (r.display && approvedDisplay.has(`${key}::${norm(r.display.text)}`)) {
                displayItems.push({ question_id: q.id, kind: 'display', suffix: r.display.text, evidence_summary: summaryOf(r.display.sources).slice(0, 500) });
            }
        }
    }
    return [...aliasItems, ...displayItems];
}

export function chunk(items, n = DEFAULT_CHUNK) {
    const out = [];
    for (let i = 0; i < items.length; i += n) out.push(items.slice(i, i + n));
    return out;
}

const q = (v) => `'${String(v == null ? '' : v).replace(/'/g, "''")}'`;
const jsonb = (v) => `${q(JSON.stringify(v))}::jsonb`;

// alias_changes 행들 → 되돌리는 SQL(출력만; 실행은 사람이 한다). 최신 변경부터 역순으로, 현재 options 가 그 변경이 만든 값일 때만 복원한다(이후 수정을 덮어쓰지 않는 가드).
// 순서는 seq(삽입 순서 identity)가 정한다: 한 요청이 일괄 insert 한 행들은 created_at(now())이 모두 같아서 시각으로는 순서를 알 수 없다.
export function rollbackSql(rows) {
    if (!rows || !rows.length) return '-- 되돌릴 기록이 없습니다.';
    const ordered = rows.map((r, i) => ({ r, i }))
        .sort((a, b) => {
            const sa = Number(a.r.seq);
            const sb = Number(b.r.seq);
            if (Number.isFinite(sa) && Number.isFinite(sb) && sa !== sb) return sb - sa;
            if (a.r.created_at !== b.r.created_at) return a.r.created_at < b.r.created_at ? 1 : -1;
            return b.i - a.i;
        })
        .map((x) => x.r);
    const lines = [`-- ${ordered.length}건 되돌리기 (최신 변경부터). 현재 options 가 변경 직후 값과 같을 때만 복원한다.`];
    for (const r of ordered) {
        const sets = [`options = ${jsonb(r.prev_options)}`];
        if (r.kind === 'display') sets.push(`answer = ${q(r.prev_answer)}`);
        lines.push(`update quiz_questions set ${sets.join(', ')} where id = ${q(r.question_id)} and options = ${jsonb(r.new_options)};`);
    }
    return lines.join('\n');
}

// argv(실행 파일 이름 제외) → 옵션. 기본은 dry-run(쓰기 없음)이고 --apply 가 있어야 반영한다.
export function parseArgs(argv) {
    const args = [...argv];
    const i = args.indexOf('--rollback-sql');
    if (i >= 0) {
        const batchId = args[i + 1];
        if (!batchId || !BATCH_ID_RE.test(batchId)) throw new Error('--rollback-sql 에는 batch_id([A-Za-z0-9_-]{6,64})가 필요합니다.');
        return { mode: 'rollback', batchId };
    }
    const opts = { mode: 'apply', runDir: null, approve: null, api: DEFAULT_API, apply: false, chunkSize: DEFAULT_CHUNK };
    for (let k = 0; k < args.length; k++) {
        const a = args[k];
        if (a === '--apply') opts.apply = true;
        else if (a === '--live') opts.api = LIVE_API;
        else if (a === '--api') opts.api = args[++k];
        else if (a === '--approve') opts.approve = args[++k];
        else if (a === '--chunk') {
            const n = Number(args[++k]);
            if (!Number.isInteger(n) || n < 1) throw new Error('--chunk 는 1 이상의 정수여야 합니다.');
            opts.chunkSize = n;
        } else if (a.startsWith('--')) throw new Error(`알 수 없는 옵션: ${a}`);
        else if (!opts.runDir) opts.runDir = a;
        else throw new Error(`예상하지 못한 인자: ${a}`);
    }
    if (!opts.runDir) throw new Error('run_dir(enrich 출력 폴더)가 필요합니다.');
    return opts;
}

// 청크별 요청 항목과 서버 응답 results 를 순서대로 짝지어 항목 단위 기록을 만든다(서버는 요청 순서대로 돌려준다). 응답이 모자라면 no_response.
export function pairResults(itemChunks, responseChunks) {
    const out = [];
    itemChunks.forEach((items, i) => items.forEach((item, j) => {
        const result = (responseChunks[i] || [])[j];
        if (!result) { out.push({ question_id: item.question_id, kind: item.kind, status: 'no_response' }); return; }
        const { question_id: _ignored, ...rest } = result;
        out.push({ question_id: item.question_id, kind: item.kind, ...rest });
    }));
    return out;
}

// 청크별 응답 results 를 합산한다. 별칭 문자열은 출력하지 않는다(상태·사유별 개수만).
export function tallyResults(chunks) {
    const statuses = {};
    const reasons = {};
    for (const results of chunks) {
        for (const r of results) {
            statuses[r.status] = (statuses[r.status] || 0) + 1;
            for (const s of r.skipped || []) reasons[s.reason] = (reasons[s.reason] || 0) + 1;
            for (const e of r.errors || []) reasons[e] = (reasons[e] || 0) + 1;
        }
    }
    return { statuses, reasons };
}

// 운영 Worker 가 가끔 Cloudflare 503 을 돌려준다(같은 요청을 다시 보내면 성공). 서버 반영은 멱등(이미 있는 별칭은 unchanged)이라
// 5xx·429·연결 오류는 지수 대기 후 다시 보낸다. 4xx(인증·검증 오류)는 다시 보내도 같으므로 그대로 돌려준다.
export async function postWithRetry(url, init, { fetchFn = fetch, sleep = (ms) => new Promise((r) => setTimeout(r, ms)), retries = 4, baseDelayMs = 2000 } = {}) {
    for (let attempt = 0; ; attempt++) {
        let res;
        try {
            res = await fetchFn(url, init);
        } catch (e) {
            if (attempt >= retries) throw e;
            await sleep(baseDelayMs * 2 ** attempt);
            continue;
        }
        const transient = res.status >= 500 || res.status === 429;
        if (!transient || attempt >= retries) return res;
        await sleep(baseDelayMs * 2 ** attempt);
    }
}
