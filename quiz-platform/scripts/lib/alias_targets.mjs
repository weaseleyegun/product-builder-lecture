// scripts/lib/alias_targets.mjs - 별칭 보강 대상 곡을 고르는 순수 함수들 (DB 접근 없음).
// 정답은 "가수 - 곡명" 형식이다. 같은 곡이 여러 퀴즈에 있으므로 (가수, 곡명) 단위로 묶어 한 번만 처리한다.
import AnswerMatch from '../../js/utils/answer-match.js';

const HANGUL = /[가-힣]/;
const KANA_OR_HAN = /\p{Script=Hiragana}|\p{Script=Katakana}|\p{Script=Han}/u;

// "가수 - 곡명" → { artist, title }. 첫 " - " 에서 나눈다(곡명에 " - " 가 더 있어도 곡명에 남는다). 구분자가 없으면 null(연도 정답 등).
export function parseAnswer(answer) {
    const s = String(answer == null ? '' : answer).trim();
    const i = s.indexOf(' - ');
    if (i <= 0) return null;
    const artist = s.slice(0, i).trim();
    const title = s.slice(i + 3).trim();
    return artist && title ? { artist, title } : null;
}

// 한국 통용명 별칭이 가장 필요한 순서: 0 제목에 가나·한자 / 1 가수·곡명 모두 한글 아님 / 2 한쪽만 한글 / null 둘 다 한글(대상 아님)
export function scriptPriority(artist, title) {
    if (KANA_OR_HAN.test(title)) return 0;
    const a = HANGUL.test(artist);
    const t = HANGUL.test(title);
    if (!a && !t) return 1;
    if (a && t) return null;
    return 2;
}

function parseOptions(options) {
    if (Array.isArray(options)) return options;
    if (typeof options === 'string') {
        try { const v = JSON.parse(options); return Array.isArray(v) ? v : []; } catch { return []; }
    }
    return [];
}

// 정답 보기에 이미 비어 있지 않은 aliases 가 있으면 이미 처리한 문제다.
function hasAliases(options) {
    const correct = parseOptions(options).find((o) => o && o.isCorrect === true);
    return !!(correct && Array.isArray(correct.aliases) && correct.aliases.length > 0);
}

// 모든 정답 제목(한글 곡·이미 처리한 곡 포함)을 정규화한 제목 → 곡 키로 색인한다. 파이프라인이 '다른 곡 제목과 같은 별칭'을 경고하는 데 쓴다.
export function knownTitles(rows) {
    const out = {};
    for (const r of rows) {
        const p = parseAnswer(r.answer);
        if (!p) continue;
        const title = AnswerMatch.normalize(p.title);
        if (title && !(title in out)) out[title] = `${AnswerMatch.normalize(p.artist)}|${title}`;
    }
    return out;
}

// rows: [{ id, quiz_id, answer, options? }] → Song[] ({ key, artist, title, priority, questions:[{id,quiz_id}] }), priority → key 순
export function groupSongs(rows) {
    const map = new Map();
    for (const r of rows) {
        const parsed = parseAnswer(r.answer);
        if (!parsed) continue;
        if (hasAliases(r.options)) continue;
        const priority = scriptPriority(parsed.artist, parsed.title);
        if (priority === null) continue;
        const key = `${AnswerMatch.normalize(parsed.artist)}|${AnswerMatch.normalize(parsed.title)}`;
        if (!map.has(key)) map.set(key, { key, artist: parsed.artist, title: parsed.title, priority, questions: [] });
        map.get(key).questions.push({ id: r.id, quiz_id: r.quiz_id });
    }
    return [...map.values()].sort((a, b) => a.priority - b.priority || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
}

// 영상 문제 전부를 점검용으로 내보낸다. quizTitles: quiz_id → 퀴즈 제목(없으면 '').
export function videoRows(rows, quizTitles) {
    return rows.map((r) => ({
        question_id: r.id,
        quiz_id: r.quiz_id,
        quiz_title: quizTitles.get(r.quiz_id) || '',
        video_id: r.video_id,
        answer: r.answer,
    }));
}

// quiz_id → 제목. 제목은 점검 보고용일 뿐이므로 조회가 실패해도 멈추지 않는다(경고만 남기고 빈 제목으로 계속).
// fetchChunk(ids) → { data, error }. 한 번에 chunkSize(기본 100)개씩 보낸다(URL 길이 제한 때문).
export async function loadQuizTitles(quizIds, fetchChunk, warn = () => {}, chunkSize = 100) {
    const titles = new Map();
    for (let i = 0; i < quizIds.length; i += chunkSize) {
        let res;
        try { res = await fetchChunk(quizIds.slice(i, i + chunkSize)); } catch (e) { res = { error: e }; }
        if (res.error) { warn(`퀴즈 제목 조회 실패(빈 제목으로 계속): ${res.error.message || res.error}`); continue; }
        for (const q of res.data || []) titles.set(q.id, q.title);
    }
    return titles;
}
