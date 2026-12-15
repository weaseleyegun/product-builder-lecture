// scripts/lib/answer_audit.mjs - 정답("가수 - 곡명")과 실제 YouTube 영상(oEmbed 캐시)을 기계적으로 대조하는 순수 함수들.
import { parseAnswer } from './alias_targets.mjs';
import { strictMatch } from './video_quality.mjs';

const DEAD = new Set([401, 403, 404]);

// 캐시에 남길 결과인가: 성공 또는 영상이 없다는 확정 응답(401/403/404)만. 0·429·5xx 는 이번 실행에서만 건너뛴다.
export function cacheable(result) {
    return !!result && (result.ok === true || DEAD.has(result.status));
}

// info: oEmbed 캐시 항목 { ok:true,title,author } | { ok:false,status } | undefined
export function classify(answer, info) {
    const p = parseAnswer(answer);
    if (!info || info.ok !== true) {
        const status = info ? info.status : 0;
        if (DEAD.has(status)) return { status: 'dead', why: `영상 없음 ${status}` }; // 정답 형식과 무관하게 영상이 없으면 의심 대상
        return { status: 'skip', why: `확인 불가 ${status}` };
    }
    if (!info.title && !info.author) return { status: 'skip', why: '영상 정보 없음' }; // 유튜브가 제목·채널을 안 주면 판단할 근거가 없다
    if (!p) return { status: 'ok', why: 'unparsed' };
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
