// answer_audit.mjs - 영상 문제의 정답과 실제 YouTube 영상 제목·채널을 기계적으로 대조한다(읽기 전용, DB 접근 없음).
//   node scripts/answer_audit.mjs <in.json> <out.json>
// in: [{question_id, video_id, answer}] / out: [{question_id, status, why, video_title, channel}]
// oEmbed 캐시 docs/private/yt-audit.json 을 쓰며, 없거나 30일 지난 영상만 새로 받는다. 마지막 줄에 요약 JSON 을 출력한다.
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { classify, isStale, cacheable } from './lib/answer_audit.mjs';

const [inFile, outFile] = process.argv.slice(2);
if (!inFile || !outFile) { console.error('사용법: node scripts/answer_audit.mjs <in.json> <out.json>'); process.exit(1); }

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const CACHE = join(root, 'docs', 'private', 'yt-audit.json');
const cache = existsSync(CACHE) ? JSON.parse(readFileSync(CACHE, 'utf8')) : {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const saveCache = () => { mkdirSync(dirname(CACHE), { recursive: true }); writeFileSync(CACHE, JSON.stringify(cache)); };

const items = JSON.parse(readFileSync(inFile, 'utf8'));
const isYt = (id) => id && !String(id).startsWith('http');
const now = new Date();
const todo = [...new Set(items.map((q) => q.video_id).filter(isYt))].filter((id) => isStale(cache[id], now));

const transient = new Map(); // 일시 실패(0/429/5xx): 캐시에 쓰지 않고 이번 실행에서만 skip
let n = 0;
await Promise.all(Array.from({ length: 4 }, async (_, w) => {
    for (let k = w; k < todo.length; k += 4) {
        const id = todo[k];
        const at = new Date().toISOString();
        let result;
        try {
            const r = await fetch('https://www.youtube.com/oembed?format=json&url=' + encodeURIComponent('https://www.youtube.com/watch?v=' + id), { signal: AbortSignal.timeout(15000) }); // 시간 초과는 catch 로 가서 status 0(일시 실패)
            result = r.status === 200
                ? { ok: true, ...(await r.json().then((j) => ({ title: j.title, author: j.author_name }))), fetched_at: at }
                : { ok: false, status: r.status, fetched_at: at };
        } catch (e) { result = { ok: false, status: 0, fetched_at: at }; }
        if (cacheable(result)) cache[id] = result; else transient.set(id, result);
        if (++n % 50 === 0) saveCache();
        await sleep(120);
    }
}));
if (todo.length) saveCache();

const sum = { checked: items.length, fetched: todo.length, ok: 0, mismatch: 0, dead: 0, skip: 0 };
const out = items.map((q) => {
    if (!isYt(q.video_id)) { sum.skip++; return { question_id: q.question_id, status: 'skip', why: '이미지/외부 URL', video_title: '', channel: '' }; }
    const info = transient.get(q.video_id) || cache[q.video_id];
    const c = classify(q.answer, info);
    sum[c.status]++;
    return { question_id: q.question_id, status: c.status, why: c.why, video_title: info && info.ok ? info.title : '', channel: info && info.ok ? info.author : '' };
});
writeFileSync(outFile, JSON.stringify(out, null, 1));
console.log(JSON.stringify(sum));
