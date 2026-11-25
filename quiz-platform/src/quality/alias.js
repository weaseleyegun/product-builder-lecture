// alias.js - 정답 별칭·표시 이름의 서버 측 검증과 병합 (순수 함수; DB 접근 없음). 사용처: src/routes/aliases.js
//
// 별칭은 options[정답 보기].aliases(문자열 배열)에 저장되고, 브라우저의 채점기(js/utils/answer-match.js)가 그대로 읽는다.
// 충돌 검사는 그 채점기를 *같은 발음 사전(js/data/phon-en.js)* 으로 돌려서 브라우저와 같은 판정을 한다
// (사전이 없으면 '타겟' 같은 한글 발음이 영어 제목 'Target' 으로 인정되는 충돌을 서버가 놓친다).
import AnswerMatch from '../../js/utils/answer-match.js';
import phon from '../../js/data/phon-en.js';
import { isBlocked, GENERIC_WORDS, normalizeText } from './constants.js';

AnswerMatch.setPhoneticDict(phon);

export const ALIAS_LIMITS = { min: 2, max: 30, perQuestion: 8, perBatch: 200 };

const CONTROL_CHARS = /[\u0000-\u001f\u007f]/;
const MARKUP_CHARS = /[<>]/;

// 클라이언트(js/quiz.js)의 extractTitle 과 같다: 첫 " - " 뒤 전부. 구분자가 없으면 전체.
export function answerTitle(text) {
    const s = String(text == null ? '' : text).trim();
    return s.includes(' - ') ? s.split(' - ').slice(1).join(' - ').trim() : s;
}

// 공백을 정리한 별칭을 돌려준다. 문자열이 아니거나, 제어문자(줄바꿈·탭 포함)·꺾쇠가 있거나, 길이가 2~30자(코드포인트)가 아니면 null.
export function cleanAlias(raw) {
    if (typeof raw !== 'string') return null;
    const trimmed = raw.trim();
    if (CONTROL_CHARS.test(trimmed) || MARKUP_CHARS.test(trimmed)) return null;
    const s = trimmed.replace(/ {2,}/g, ' ');
    const len = [...s].length;
    return len >= ALIAS_LIMITS.min && len <= ALIAS_LIMITS.max ? s : null;
}

// 일반어·차단어는 별칭(또는 표시 이름)으로 쓸 수 없다.
export function validateAliasText(alias) {
    if (isBlocked(alias)) return { ok: false, error: 'blocked_word' };
    if (GENERIC_WORDS.has(normalizeText(alias))) return { ok: false, error: 'generic_word' };
    return { ok: true };
}

function parseOptions(options) {
    let list = options;
    if (typeof list === 'string') {
        try { list = JSON.parse(list); } catch { list = null; }
    }
    return Array.isArray(list) ? list.map((o) => (o && typeof o === 'object' ? { ...o } : o)) : [];
}

function correctOf(options) {
    const correct = options.filter((o) => o && o.isCorrect === true);
    if (correct.length !== 1) throw new Error('no_correct_option');
    return correct[0];
}

// 이미 채점기가 그 입력을 인정하는가(부분 문자열·발음 등). 그렇다면 별칭을 저장할 필요가 없다.
export function aliasIsRedundant(alias, ownTitle, pool) {
    return AnswerMatch.isCorrect(alias, ownTitle, null, pool);
}

// quizQuestions: [{ id, answer, options }] → [{ id, title, aliases }]. 정답 보기가 정확히 하나가 아닌 문제는 건너뛴다.
function answerRows(quizQuestions) {
    const rows = [];
    for (const row of quizQuestions) {
        const correct = parseOptions(row.options).filter((o) => o && o.isCorrect === true);
        if (correct.length !== 1) continue;
        rows.push({ id: row.id, title: answerTitle(correct[0].text), aliases: Array.isArray(correct[0].aliases) ? correct[0].aliases : [] });
    }
    return rows;
}

// 같은 퀴즈의 모든 정답 제목 — 채점기의 pool 인자(다른 정답과 같은 입력은 줄임말·부분 일치로 봐주지 않는다).
export function poolTitles(quizQuestions) {
    return answerRows(quizQuestions).map((r) => r.title);
}

// 괄호를 뺀 소문자·무공백 표기: 채점기의 pool 규칙에서 '같은 정답'을 가르는 키(plainKey)와 같다.
const plainKey = (s) => String(s == null ? '' : s).replace(/\([^)]*\)|\[[^\]]*\]/g, ' ').toLowerCase().replace(/\s+/g, '');

// 같은 퀴즈의 다른 문제 정답(또는 그 문제의 기존 별칭)이 이 별칭을 인정하면 충돌이다. 자기 문제와,
// 자기와 같은 곡이 한 퀴즈에 두 번 나온 다른 문제는 '다른 정답'이 아니므로 건너뛴다.
export function aliasConflicts(alias, ownQuestionId, quizQuestions) {
    const rows = answerRows(quizQuestions);
    const pool = rows.map((r) => r.title);
    const own = rows.find((r) => r.id === ownQuestionId);
    const ownKey = own ? plainKey(own.title) : null;
    for (const r of rows) {
        if (r.id === ownQuestionId) continue;
        if (ownKey && plainKey(r.title) === ownKey) continue;
        if (AnswerMatch.isCorrect(alias, r.title, r.aliases, pool)) return { conflict: true, with: r.title };
    }
    return { conflict: false };
}

// 정답 보기에 별칭을 병합한다(입력은 바꾸지 않는다). 이미 있는 것(정규화 기준)은 건너뛰므로 다시 적용해도 같다.
export function mergeAliases(options, aliases) {
    const opts = parseOptions(options);
    const correct = correctOf(opts);
    const existing = Array.isArray(correct.aliases) ? correct.aliases : [];
    const seen = new Set(existing.map((a) => AnswerMatch.normalize(a)));
    const added = [];
    for (const a of aliases) {
        const n = AnswerMatch.normalize(a);
        if (!n || seen.has(n)) continue;
        seen.add(n);
        added.push(a);
    }
    if (existing.length + added.length > ALIAS_LIMITS.perQuestion) throw new Error('too_many_aliases');
    if (added.length) correct.aliases = [...existing, ...added];
    return { options: opts, added };
}

// 표시 이름 병기: "<answer> (<suffix>)" 를 answer 와 정답 보기 텍스트에 함께 적용한다.
// 채점기는 괄호 안 내용도 정답 표기로 보므로 한국 이름이 주관식 정답으로도 인정된다.
export function applyDisplaySuffix(answer, options, suffix) {
    const s = cleanAlias(suffix);
    if (!s || !validateAliasText(s).ok) throw new Error('invalid_suffix');
    const opts = parseOptions(options);
    const correct = correctOf(opts);
    const current = String(answer == null ? '' : answer).trim();
    if (String(correct.text == null ? '' : correct.text).trim() !== current) throw new Error('answer_option_mismatch');
    if (current.endsWith(` (${s})`)) return { answer: current, options: opts, changed: false };   // 이미 적용됨(멱등)
    if (/[()（）]/.test(current)) throw new Error('has_parenthesis');
    const next = `${current} (${s})`;
    correct.text = next;
    return { answer: next, options: opts, changed: true };
}
