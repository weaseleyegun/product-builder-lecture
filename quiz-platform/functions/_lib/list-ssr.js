// functions/_lib/list-ssr.js - 홈·목록 페이지의 카드 목록을 서버에서 HTML로 미리 넣는다.
// 정적 HTML에는 "데이터를 불러오는 중입니다..."만 있어서, 자바스크립트를 실행하지 않는(또는 늦게 실행하는) 크롤러에게는 내용이 없는 화면으로 보인다.
// 여기서 넣은 카드는 app.js 가 같은 자리를 다시 그릴 때 그대로 교체된다(실패하면 서버가 넣은 목록이 그대로 남는다).
//
// - API 장애 → 정적 페이지를 그대로 반환 (페이지는 항상 열린다)
// - 모든 값은 escapeAttr 로 이스케이프한다

import { API, SITE, escapeAttr, cleanDescription } from './seo.js';

const PAGE = { quiz: 'quiz-play', worldcup: 'worldcup-play', balance: 'balance-play' };
const TYPE = { quiz: '퀴즈', worldcup: '🏆 월드컵', balance: '⚖️ 밸런스' };
const GRAD = {
    quiz: 'linear-gradient(135deg, #AE3EC9, #7048E8)',
    worldcup: 'linear-gradient(135deg, #F59F00, #FCC419)',
    balance: 'linear-gradient(135deg, #db2777, #7c3aed)',
};
const TIER_LIKE = /티어|등급|랭킹|리스트/;
const isHttps = (u) => { try { return new URL(u).protocol === 'https:'; } catch { return false; } };

async function getJson(path) {
    try {
        const r = await fetch(API + path, { cf: { cacheTtl: 300, cacheEverything: true } });
        return r.ok ? await r.json() : null;
    } catch { return null; }
}

export function cardHtml(kind, item) {
    const href = `${SITE}/${PAGE[kind]}?id=${encodeURIComponent(item.slug || item.id)}`;
    const thumb = isHttps(item.thumbnail_url) ? `url('${escapeAttr(item.thumbnail_url)}') center/cover no-repeat, ` : '';
    const title = String(item.title || '').trim();
    const desc = cleanDescription(item.description, 110);
    const count = kind === 'balance' && item.question_count ? (item.kind === 'budget' ? `예산 조합 · ${item.question_count}칸` : `${item.question_count}개 질문`) : '';
    return `<div class="card ${kind}-card"><div class="card-image" style="background: ${thumb}${GRAD[kind]};"><span class="card-type">${TYPE[kind]}</span></div>` +
        `<div class="card-content"><h3 class="card-title"><a href="${href}" style="color: inherit; text-decoration: none;">${escapeAttr(title)}</a></h3>` +
        (desc ? `<p>${escapeAttr(desc)}</p>` : '') +
        (count ? `<div class="card-stats"><span>${count}</span></div>` : '') + `</div></div>`;
}

// sections: [{ selector, path, kind, limit?, filter?, hideEmptySelector? , showSelector? }]
export async function renderListPage(context, sections, extra = {}) {
    const response = await context.next();
    if (!(response.headers.get('content-type') || '').includes('text/html')) return response;

    const results = await Promise.all(sections.map((s) => getJson(s.path)));
    const pick = (s, data) => {
        let rows = Array.isArray(data) ? data : [];
        if (s.filter) rows = rows.filter(s.filter);
        return rows.slice(0, s.limit || rows.length);
    };
    const pickedSections = sections.map((s, i) => ({ s, rows: results[i] ? pick(s, results[i]) : null }));
    // 모든 API가 실패했으면 정적 페이지를 그대로 둔다
    if (pickedSections.every((x) => x.rows === null)) return response;

    const headers = new Headers(response.headers);
    headers.delete('content-length');
    headers.delete('etag');
    headers.delete('last-modified');
    headers.set('Cache-Control', 'public, max-age=0, s-maxage=300');

    const rewriter = new HTMLRewriter();
    for (const { s, rows } of pickedSections) {
        if (rows === null) continue;
        rewriter.on(s.selector, { element(e) { e.setInnerContent(rows.map((r) => cardHtml(s.kind, r)).join(''), { html: true }); } });
        if (rows.length === 0 && s.hideSelector) rewriter.on(s.hideSelector, { element(e) { e.setAttribute('style', 'display: none;'); } });
        if (rows.length > 0 && s.showSelector) rewriter.on(s.showSelector, { element(e) { e.removeAttribute('style'); } });
    }
    // 공개된 항목이 하나도 없는 목록 페이지는 내용이 없는 화면이므로 검색 제외 + 광고 로더 제거 (항목이 생기면 자동으로 정상 페이지가 된다)
    if (extra.emptyGuard && pickedSections.every((x) => !x.rows || x.rows.length === 0)) {
        rewriter.on('head', { element(e) { e.append('<meta name="robots" content="noindex">', { html: true }); } });
        rewriter.on('script[src*="adsbygoogle"]', { element(e) { e.remove(); } });
    }
    if (extra.dailyPick) {
        const pick = await getJson('/api/daily-pick');
        if (pick && pick.title) rewriter.on('#daily-title', { element(e) { e.setInnerContent(String(pick.title)); } });
    }
    return rewriter.transform(new Response(response.body, { status: response.status, headers }));
}

export { TIER_LIKE };
