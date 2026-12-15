// alias_verify.mjs - 반영된 별칭이 운영 채점기에서 의도대로 동작하는지 검사한다(순수 함수). 사용처: scripts/alias_verify.mjs
// 브라우저와 같은 채점기(js/utils/answer-match.js)와 발음 사전을 쓴다.
import AnswerMatch from '../../js/utils/answer-match.js';
import phon from '../../js/data/phon-en.js';
import { answerTitle, poolTitles } from '../../src/quality/alias.js';

AnswerMatch.setPhoneticDict(phon);

const correctOf = (options) => (Array.isArray(options) ? options.filter((o) => o && o.isCorrect === true) : []);
const plainKey = (s) => String(s == null ? '' : s).replace(/\([^)]*\)|\[[^\]]*\]/g, ' ').toLowerCase().replace(/\s+/g, '');
const withoutAliases = (options) => JSON.stringify((options || []).map((o) => { const { aliases: _a, ...rest } = o || {}; return rest; }));

// { questionId, prevOptions(변경 전), liveOptions(지금 DB), quizRows: 같은 퀴즈의 [{id, options}](이 문제 포함) } → { ok, problems }
//   problems: no_correct_option | other_fields_changed | original_not_accepted | not_accepted:<별칭> | already_accepted:<별칭> | accepted_by_other:<별칭>
export function verifyChange({ questionId, prevOptions, liveOptions, quizRows }) {
    const problems = [];
    const live = correctOf(liveOptions);
    const before = correctOf(prevOptions);
    if (live.length !== 1 || before.length !== 1) return { ok: false, problems: ['no_correct_option'] };
    if (withoutAliases(prevOptions) !== withoutAliases(liveOptions)) problems.push('other_fields_changed');

    const title = answerTitle(live[0].text);
    const rows = quizRows.map((r) => (r.id === questionId ? { ...r, options: liveOptions } : r));
    const pool = poolTitles(rows);
    const prevAliases = Array.isArray(before[0].aliases) ? before[0].aliases : [];
    const liveAliases = Array.isArray(live[0].aliases) ? live[0].aliases : [];
    const added = liveAliases.filter((a) => !prevAliases.includes(a));

    if (!AnswerMatch.isCorrect(title, title, liveAliases, pool)) problems.push('original_not_accepted');
    for (const a of added) {
        if (!AnswerMatch.isCorrect(a, title, liveAliases, pool)) problems.push(`not_accepted:${a}`);
        else if (AnswerMatch.isCorrect(a, title, prevAliases, pool)) problems.push(`already_accepted:${a}`);
        for (const r of rows) {
            if (r.id === questionId) continue;
            const c = correctOf(r.options);
            if (c.length !== 1) continue;
            const t = answerTitle(c[0].text);
            if (plainKey(t) === plainKey(title)) continue;   // 같은 곡이 한 퀴즈에 두 번 나온 경우는 '다른 정답'이 아니다
            if (AnswerMatch.isCorrect(a, t, c[0].aliases, pool)) { problems.push(`accepted_by_other:${a}`); break; }
        }
    }
    return { ok: problems.length === 0, problems };
}

// Supabase(PostgREST)는 한 번에 최대 1000행만 돌려준다. page(from, to) 를 1000행씩 불러 빈·덜 찬 페이지가 나올 때까지 모은다.
export async function fetchAllPages(page, size = 1000) {
    const out = [];
    for (let from = 0; ; from += size) {
        const { data, error } = await page(from, from + size - 1);
        if (error) throw new Error(error.message || String(error));
        out.push(...data);
        if (data.length < size) return out;
    }
}
