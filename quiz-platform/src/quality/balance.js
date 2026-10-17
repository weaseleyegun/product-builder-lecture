// balance.js - 밸런스 게임 초안 검증 (validate.js 와 같은 방식: 통과하지 못한 초안은 저장하지 않는다)
//
// draft = {
//   title, description,
//   questions: [{ prompt, pickCount?, options: [{ id, label, image_url }] }],
//   credits:   [{ label, creator, license, page }]   // 이미지 출처 표시(CC BY 계열은 필수)
// }
// ctx   = { existingTitles: string[], existingDescriptions: string[] }
// 반환  = { ok, errors: string[], warnings: string[] }

import { normalizeText, isBlocked, ALLOWED_IMAGE_HOSTS, LIMITS } from './constants.js';
import { jaccard3 } from './validate.js';

export const BALANCE_LIMITS = {
    title: [8, 80],
    description: [80, 600],
    questions: [5, 20],
    prompt: [4, 120],
    options: [2, 9],
    label: [1, 30],
    pickCount: [1, 3],
};

const isStr = (v) => typeof v === 'string';
const between = (n, [lo, hi]) => typeof n === 'number' && n >= lo && n <= hi;
const OK_LICENSE = /^(cc0|public domain|pd|cc[- ]by(?![- ]n[cd])(?:[- ]sa)?)\b/i;

function httpsUrl(value, hosts) {
    if (!isStr(value) || value.length > LIMITS.urlMax) return false;
    try { const u = new URL(value); return u.protocol === 'https:' && (!hosts || hosts.includes(u.hostname)); } catch { return false; }
}

export function validateBalanceDraft(d, ctx = {}) {
    const errors = [];
    const warnings = [];
    if (!d || typeof d !== 'object') return { ok: false, errors: ['draft: 객체여야 함'], warnings };

    const title = isStr(d.title) ? d.title : '';
    const desc = isStr(d.description) ? d.description : '';
    if (!between(Array.from(title).length, BALANCE_LIMITS.title)) errors.push(`title: ${BALANCE_LIMITS.title[0]}~${BALANCE_LIMITS.title[1]}자`);
    if (isBlocked(title)) errors.push('blocked: 제목에 제외어 포함');
    if (!between(Array.from(desc).length, BALANCE_LIMITS.description)) errors.push(`description: ${BALANCE_LIMITS.description[0]}~${BALANCE_LIMITS.description[1]}자`);
    const nt = normalizeText(title);
    if (nt && (ctx.existingTitles || []).some((t) => normalizeText(t) === nt)) errors.push('duplicate_title');
    const nd = normalizeText(desc);
    if (nd && (ctx.existingDescriptions || []).some((x) => jaccard3(normalizeText(x), nd) >= LIMITS.duplicateDescriptionSimilarity)) {
        errors.push('duplicate_description: 기존 설명과 너무 비슷함(템플릿 문구 금지)');
    }

    const qs = Array.isArray(d.questions) ? d.questions : [];
    if (!between(qs.length, BALANCE_LIMITS.questions)) errors.push(`questions: ${BALANCE_LIMITS.questions[0]}~${BALANCE_LIMITS.questions[1]}개`);
    const prompts = new Set();
    qs.forEach((q, i) => {
        const tag = `Q${i + 1}`;
        if (!q || typeof q !== 'object') { errors.push(`${tag}: 객체여야 함`); return; }
        const prompt = isStr(q.prompt) ? q.prompt.trim() : '';
        if (!between(Array.from(prompt).length, BALANCE_LIMITS.prompt)) errors.push(`${tag} prompt: ${BALANCE_LIMITS.prompt[0]}~${BALANCE_LIMITS.prompt[1]}자`);
        if (isBlocked(prompt)) errors.push(`${tag} blocked: 질문에 제외어 포함`);
        const np = normalizeText(prompt);
        if (np && prompts.has(np)) errors.push(`${tag} prompt: 같은 질문이 중복됨`);
        prompts.add(np);

        const pick = q.pickCount === undefined ? 1 : q.pickCount;
        if (!Number.isInteger(pick) || !between(pick, BALANCE_LIMITS.pickCount)) errors.push(`${tag} pickCount: 1~3 정수`);

        const opts = Array.isArray(q.options) ? q.options : [];
        if (!between(opts.length, BALANCE_LIMITS.options)) errors.push(`${tag} options: ${BALANCE_LIMITS.options[0]}~${BALANCE_LIMITS.options[1]}개`);
        if (Number.isInteger(pick) && pick >= opts.length) errors.push(`${tag} pickCount: 선택지 수보다 작아야 함`);
        const ids = new Set();
        const labels = new Set();
        opts.forEach((o, k) => {
            const ot = `${tag} option ${k + 1}`;
            if (!o || typeof o !== 'object') { errors.push(`${ot}: 객체여야 함`); return; }
            if (!isStr(o.id) || !/^[a-z0-9]{1,8}$/.test(o.id)) errors.push(`${ot} id: 영소문자·숫자 1~8자`);
            else if (ids.has(o.id)) errors.push(`${ot} id: 중복`);
            else ids.add(o.id);
            const label = isStr(o.label) ? o.label.trim() : '';
            if (!between(Array.from(label).length, BALANCE_LIMITS.label)) errors.push(`${ot} label: ${BALANCE_LIMITS.label[0]}~${BALANCE_LIMITS.label[1]}자`);
            if (isBlocked(label)) errors.push(`${ot} blocked: 제외어 포함`);
            const nl = normalizeText(label);
            if (nl && labels.has(nl)) errors.push(`${ot} label: 같은 질문 안에서 중복`);
            labels.add(nl);
            if (!httpsUrl(o.image_url, ALLOWED_IMAGE_HOSTS)) errors.push(`${ot} image_url: 허용된 호스트의 https 주소여야 함`);
        });
    });

    const credits = Array.isArray(d.credits) ? d.credits : [];
    if (credits.length === 0) errors.push('credits: 이미지 출처가 필요함');
    credits.forEach((c, i) => {
        const tag = `credit ${i + 1}`;
        if (!c || typeof c !== 'object') { errors.push(`${tag}: 객체여야 함`); return; }
        if (!isStr(c.label) || !c.label.trim()) errors.push(`${tag} label: 필요`);
        if (!isStr(c.license) || !OK_LICENSE.test(c.license.trim())) errors.push(`${tag} license: CC0 / 퍼블릭 도메인 / CC BY / CC BY-SA 만 허용`);
        if (!isStr(c.creator) || !c.creator.trim()) warnings.push(`${tag} creator: 작성자 정보가 비어 있음`);
        if (!httpsUrl(c.page)) errors.push(`${tag} page: 출처 페이지 https 주소 필요`);
    });
    const imageCount = new Set(qs.flatMap((q) => (q && Array.isArray(q.options) ? q.options.map((o) => o && o.image_url) : [])).filter(Boolean)).size;
    if (credits.length < imageCount) warnings.push(`credits: 이미지 ${imageCount}장에 출처 ${credits.length}개 (같은 이미지를 재사용했다면 정상)`);

    return { ok: errors.length === 0, errors, warnings };
}
