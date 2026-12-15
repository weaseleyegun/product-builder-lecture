// scripts/lib/answer_audit.mjs - 정답("가수 - 곡명")과 실제 YouTube 영상(oEmbed 캐시)을 기계적으로 대조하는 순수 함수들.
import { parseAnswer } from './alias_targets.mjs';
import { strictMatch } from './video_quality.mjs';

const DEAD = new Set([401, 403, 404]);

// info: oEmbed 캐시 항목 { ok:true,title,author } | { ok:false,status } | undefined
export function classify(answer, info) {
    const p = parseAnswer(answer);
    if (!p) return { status: 'ok', why: 'unparsed' };
    if (!info || info.ok !== true) {
        const status = info ? info.status : 0;
        if (DEAD.has(status)) return { status: 'dead', why: `영상 없음 ${status}` };
        return { status: 'skip', why: `확인 불가 ${status}` };
    }
    const r = strictMatch({ title: info.title, channel: info.author }, p.artist, p.title);
    return r.ok ? { status: 'ok', why: '' } : { status: 'mismatch', why: r.why };
}

// 캐시 항목이 없거나 fetched_at 이 없거나 days 일보다 오래됐으면 다시 받는다.
export function isStale(info, now, days = 30) {
    if (!info || !info.fetched_at) return true;
    const t = Date.parse(info.fetched_at);
    if (Number.isNaN(t)) return true;
    return now.getTime() - t > days * 86400000;
}
