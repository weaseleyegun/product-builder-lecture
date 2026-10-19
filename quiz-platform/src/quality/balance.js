// balance.js - 밸런스 게임 초안 검증 (validate.js 와 같은 방식: 통과하지 못한 초안은 저장하지 않는다)
//
// draft = {
//   kind?: 'classic'(기본) | 'budget',
//   title, description,
//   questions: [{ prompt, pickCount?, options: [{ id, label, image_url }] }],
//   credits:   [{ label, creator, license, page }]   // 이미지 출처 표시(CC BY 계열은 필수)
// }
// budget(예산 조합) 세트는 아래를 더 쓴다:
//   rules: { budget: 100, mode: 'exact'|'max', unit: '만 원', tiers: [10, 20, 30, 40] }
//   questions: 한 행 = 한 문항 (prompt = 행 이름, pickCount 는 1), options 는 tiers 마다 정확히 하나씩 { id, label, cost, image_url? }
//   image_url 은 선택(없으면 글자 카드). 이미지가 하나라도 있으면 credits 필요.
// ctx   = { existingTitles: string[], existingDescriptions: string[] }
// 반환  = { ok, errors: string[], warnings: string[] }

import { normalizeText, isBlocked, ALLOWED_IMAGE_HOSTS, LIMITS } from './constants.js';
import { jaccard3 } from './validate.js';

export const BUDGET_LIMITS = {
    rows: [2, 8],
    tiers: [2, 6],
    prompt: [2, 40],
    budget: [1, 100000],
    unit: [1, 8],
};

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

// 예산 조건을 만족하는 조합의 수 (행마다 하나씩, exact: 합계가 예산과 같음 / max: 합계가 예산 이하)
export function budgetCombos(rows, rules) {
    let ways = new Map([[0, 1]]);
    for (const costs of rows) {
        const next = new Map();
        for (const [sum, n] of ways) for (const c of costs) next.set(sum + c, (next.get(sum + c) || 0) + n);
        ways = next;
    }
    let total = 0;
    for (const [sum, n] of ways) if (rules.mode === 'max' ? sum <= rules.budget : sum === rules.budget) total += n;
    return total;
}

function validateBudgetDraft(d, ctx) {
    const errors = [];
    const warnings = [];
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

    // 규칙
    const rules = d.rules && typeof d.rules === 'object' ? d.rules : null;
    let tiers = [];
    if (!rules) errors.push('rules: 필요 { budget, mode, unit, tiers }');
    else {
        if (!Number.isInteger(rules.budget) || !between(rules.budget, BUDGET_LIMITS.budget)) errors.push(`rules.budget: ${BUDGET_LIMITS.budget[0]}~${BUDGET_LIMITS.budget[1]} 정수`);
        if (rules.mode !== 'exact' && rules.mode !== 'max') errors.push("rules.mode: 'exact' 또는 'max'");
        if (!isStr(rules.unit) || !between(Array.from(rules.unit).length, BUDGET_LIMITS.unit)) errors.push(`rules.unit: ${BUDGET_LIMITS.unit[0]}~${BUDGET_LIMITS.unit[1]}자`);
        tiers = Array.isArray(rules.tiers) ? rules.tiers : [];
        if (!between(tiers.length, BUDGET_LIMITS.tiers) || !tiers.every((t) => Number.isInteger(t) && t > 0) || new Set(tiers).size !== tiers.length
            || tiers.some((t, i) => i > 0 && t <= tiers[i - 1])) {
            errors.push(`rules.tiers: 양의 정수 ${BUDGET_LIMITS.tiers[0]}~${BUDGET_LIMITS.tiers[1]}개, 오름차순, 중복 없음`);
            tiers = [];
        }
    }

    // 행
    const qs = Array.isArray(d.questions) ? d.questions : [];
    if (!between(qs.length, BUDGET_LIMITS.rows)) errors.push(`questions: ${BUDGET_LIMITS.rows[0]}~${BUDGET_LIMITS.rows[1]}행`);
    const prompts = new Set();
    let imageCount = 0, cellCount = 0;
    const rowCosts = [];
    qs.forEach((q, i) => {
        const tag = `행${i + 1}`;
        if (!q || typeof q !== 'object') { errors.push(`${tag}: 객체여야 함`); return; }
        const prompt = isStr(q.prompt) ? q.prompt.trim() : '';
        if (!between(Array.from(prompt).length, BUDGET_LIMITS.prompt)) errors.push(`${tag} prompt: ${BUDGET_LIMITS.prompt[0]}~${BUDGET_LIMITS.prompt[1]}자`);
        if (isBlocked(prompt)) errors.push(`${tag} blocked: 행 이름에 제외어 포함`);
        const np = normalizeText(prompt);
        if (np && prompts.has(np)) errors.push(`${tag} prompt: 같은 행 이름이 중복됨`);
        prompts.add(np);
        if (q.pickCount !== undefined && q.pickCount !== 1) errors.push(`${tag} pickCount: 조합 세트의 행은 1개만 고른다`);

        const opts = Array.isArray(q.options) ? q.options : [];
        if (tiers.length && opts.length !== tiers.length) errors.push(`${tag} options: 가격대(${tiers.length}개)마다 정확히 하나씩 필요`);
        const ids = new Set(), labels = new Set(), costs = [];
        opts.forEach((o, k) => {
            const ot = `${tag} 칸${k + 1}`;
            cellCount += 1;
            if (!o || typeof o !== 'object') { errors.push(`${ot}: 객체여야 함`); return; }
            if (!isStr(o.id) || !/^[a-z0-9]{1,8}$/.test(o.id)) errors.push(`${ot} id: 영소문자·숫자 1~8자`);
            else if (ids.has(o.id)) errors.push(`${ot} id: 중복`);
            else ids.add(o.id);
            const label = isStr(o.label) ? o.label.trim() : '';
            if (!between(Array.from(label).length, BALANCE_LIMITS.label)) errors.push(`${ot} label: ${BALANCE_LIMITS.label[0]}~${BALANCE_LIMITS.label[1]}자`);
            if (isBlocked(label)) errors.push(`${ot} blocked: 제외어 포함`);
            const nl = normalizeText(label);
            if (nl && labels.has(nl)) errors.push(`${ot} label: 같은 행 안에서 중복`);
            labels.add(nl);
            if (!Number.isInteger(o.cost) || (tiers.length && !tiers.includes(o.cost))) errors.push(`${ot} cost: rules.tiers 중 하나여야 함`);
            else costs.push(o.cost);
            if (o.image_url !== undefined && o.image_url !== null && o.image_url !== '') {
                imageCount += 1;
                if (!httpsUrl(o.image_url, ALLOWED_IMAGE_HOSTS)) errors.push(`${ot} image_url: 허용된 호스트의 https 주소여야 함`);
            }
        });
        if (tiers.length && new Set(costs).size !== costs.length) errors.push(`${tag}: 같은 가격대가 두 번 있음`);
        rowCosts.push(costs);
    });

    // 조건을 만족하는 조합이 있어야 한다 (없으면 아무도 확정할 수 없다)
    if (rules && tiers.length && rowCosts.length >= BUDGET_LIMITS.rows[0] && rowCosts.every((c) => c.length === tiers.length) && Number.isInteger(rules.budget) && (rules.mode === 'exact' || rules.mode === 'max')) {
        const n = budgetCombos(rowCosts, rules);
        if (n === 0) errors.push('rules.budget: 예산 조건을 만족하는 조합이 하나도 없음');
        else if (n < 3) warnings.push(`rules.budget: 가능한 조합이 ${n}개뿐이라 선택의 폭이 좁음`);
    }

    // 이미지 출처
    const credits = Array.isArray(d.credits) ? d.credits : [];
    if (imageCount > 0 && credits.length === 0) errors.push('credits: 이미지 출처가 필요함');
    credits.forEach((c, i) => {
        const tag = `credit ${i + 1}`;
        if (!c || typeof c !== 'object') { errors.push(`${tag}: 객체여야 함`); return; }
        if (!isStr(c.label) || !c.label.trim()) errors.push(`${tag} label: 필요`);
        if (!isStr(c.license) || !OK_LICENSE.test(c.license.trim())) errors.push(`${tag} license: CC0 / 퍼블릭 도메인 / CC BY / CC BY-SA 만 허용`);
        if (!isStr(c.creator) || !c.creator.trim()) warnings.push(`${tag} creator: 작성자 정보가 비어 있음`);
        if (!httpsUrl(c.page)) errors.push(`${tag} page: 출처 페이지 https 주소 필요`);
    });
    if (imageCount === 0 && cellCount > 0) warnings.push('이미지가 하나도 없는 글자 카드 세트');
    return { ok: errors.length === 0, errors, warnings };
}

export function validateBalanceDraft(d, ctx = {}) {
    const errors = [];
    const warnings = [];
    if (!d || typeof d !== 'object') return { ok: false, errors: ['draft: 객체여야 함'], warnings };
    if (d.kind === 'budget') return validateBudgetDraft(d, ctx);
    if (d.kind !== undefined && d.kind !== 'classic') return { ok: false, errors: ["kind: 'classic' 또는 'budget'"], warnings };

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
        let withImage = 0;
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
            // 사진은 선택이다: 없으면 글자 카드. 있으면 허용된 호스트의 https 주소여야 한다.
            const hasImage = o.image_url !== undefined && o.image_url !== null && o.image_url !== '';
            if (hasImage) {
                withImage += 1;
                if (!httpsUrl(o.image_url, ALLOWED_IMAGE_HOSTS)) errors.push(`${ot} image_url: 허용된 호스트의 https 주소여야 함`);
            }
        });
        // 한 질문 안에서 사진 카드와 글자 카드가 섞이면 화면이 어색하다
        if (withImage > 0 && withImage < opts.length) errors.push(`${tag} image_url: 한 질문의 선택지는 모두 사진이 있거나 모두 없어야 함(글자 카드)`);
    });

    const credits = Array.isArray(d.credits) ? d.credits : [];
    const anyImage = qs.some((q) => q && Array.isArray(q.options) && q.options.some((o) => o && o.image_url !== undefined && o.image_url !== null && o.image_url !== ''));
    if (anyImage && credits.length === 0) errors.push('credits: 이미지 출처가 필요함');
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
    if (!anyImage && qs.length > 0) warnings.push('이미지가 하나도 없는 글자 카드 세트');

    return { ok: errors.length === 0, errors, warnings };
}
