// functions/_lib/play-page.js - 퀴즈/월드컵 플레이 페이지에 퀴즈별 메타(title, description, canonical, OG)를 서버에서 넣는다.
// 검색엔진과 카카오톡·SNS 크롤러는 JavaScript를 실행하지 않거나 늦게 실행하므로, 정적 HTML에 이미 들어 있어야 한다.
// - 정상: 퀴즈별 메타를 주입한 HTML
// - 없는/숨겨진 콘텐츠: 404 상태 + noindex (soft-404 방지)
// - API 장애: 정적 페이지를 그대로 반환 (페이지는 항상 열린다)

import { API, SITE, buildMeta, escapeAttr, isValidId, cleanDescription } from './seo.js';

const LISTS = {
    quiz: { path: '/api/daily-quiz?sort=latest', page: '/quiz-play', label: '다른 퀴즈 풀어보기', listPath: '/quiz-list', home: '퀴즈' },
    worldcup: { path: '/api/worldcups?sort=latest', page: '/worldcup-play', label: '다른 월드컵 즐기기', listPath: '/worldcup-list', home: '월드컵' },
    balance: { path: '/api/balance-games', page: '/balance-play', label: '다른 밸런스 게임 하기', listPath: '/balance-list', home: '밸런스 게임' },
};

// 검색엔진이 따라갈 수 있는 "다른 콘텐츠" 링크 목록(서버에서 HTML로 넣는다). 현재 항목은 빼고, 항목마다 시작 위치를 달리해 링크가 한곳에 몰리지 않게 한다.
async function relatedHtml(kind, currentKey) {
    const L = LISTS[kind];
    try {
        const r = await fetch(API + L.path, { cf: { cacheTtl: 600, cacheEverything: true } });
        if (!r.ok) return '';
        const all = (await r.json()).filter((x) => x && x.title && (x.slug || x.id) && (x.slug || x.id) !== currentKey && (kind === 'quiz' || !/티어|등급|랭킹|리스트/.test(x.title)));
        if (!all.length) return '';
        const seed = Array.from(String(currentKey)).reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
        const start = seed % all.length;
        const picked = Array.from({ length: Math.min(6, all.length) }, (_, i) => all[(start + i) % all.length]);
        const items = picked.map((x) => `<li><a href="${SITE}${L.page}?id=${encodeURIComponent(x.slug || x.id)}">${escapeAttr(String(x.title).replace(/ — .*/, ''))}</a></li>`).join('');
        return `<nav class="related-links" aria-label="${L.label}"><h2>${L.label}</h2><ul>${items}</ul><a class="related-more" href="${SITE}${L.listPath}">전체 보기 →</a></nav>`;
    } catch { return ''; }
}

const ENDPOINTS = {
    quiz: (id) => `/api/quiz-play?id=${encodeURIComponent(id)}&limit=1`,
    worldcup: (id) => `/api/worldcup-play?id=${encodeURIComponent(id)}`,
    balance: (id) => `/api/balance-play?id=${encodeURIComponent(id)}`,
};

export async function renderPlayPage(context, kind) {
    const response = await context.next();                    // 정적 HTML (quiz-play.html / worldcup-play.html)
    const id = new URL(context.request.url).searchParams.get('id');
    if (!isValidId(id) || !(response.headers.get('content-type') || '').includes('text/html')) return response;

    let item = null;
    let notFound = false;
    try {
        const r = await fetch(API + ENDPOINTS[kind](id), { cf: { cacheTtl: 300, cacheEverything: true } });
        if (r.status === 404) notFound = true;
        else if (r.ok) {
            const json = await r.json();
            item = kind === 'quiz' ? json.quiz : kind === 'worldcup' ? json.worldcup : json.game;
        }
    } catch { /* API 장애 → 정적 페이지 */ }
    if (!item && !notFound) return response;

    const headers = new Headers(response.headers);
    headers.delete('content-length');
    headers.delete('etag');                 // 본문이 API 데이터에 따라 바뀐다 → 정적 파일의 ETag/Last-Modified로 재검증(304)되면 안 된다
    headers.delete('last-modified');
    headers.set('Cache-Control', 'public, max-age=0, s-maxage=300');

    const rewriter = new HTMLRewriter();
    if (notFound) {
        rewriter.on('head', { element(e) { e.append('<meta name="robots" content="noindex">', { html: true }); } });
        return rewriter.transform(new Response(response.body, { status: 404, headers }));
    }

    const m = buildMeta(kind, item);
    const related = await relatedHtml(kind, item.slug || item.id);
    const shownTitle = String(item.title || '').trim();
    const ld = {
        '@context': 'https://schema.org',
        '@type': 'WebPage',
        name: shownTitle,
        description: m.description,
        url: m.canonical,
        inLanguage: 'ko-KR',
        isPartOf: { '@type': 'WebSite', name: 'Quiz-Rank.com', url: SITE },
        breadcrumb: {
            '@type': 'BreadcrumbList',
            itemListElement: [
                { '@type': 'ListItem', position: 1, name: '홈', item: SITE + '/' },
                { '@type': 'ListItem', position: 2, name: LISTS[kind].home, item: SITE + LISTS[kind].listPath },
                { '@type': 'ListItem', position: 3, name: shownTitle, item: m.canonical },
            ],
        },
    };
    const ldJson = JSON.stringify(ld).replace(/</g, '\\u003c');
    const set = (selector, attr, value) => rewriter.on(selector, { element(e) { e.setAttribute(attr, value); } });
    rewriter.on('title', { element(e) { e.setInnerContent(m.title); } });          // setInnerContent는 텍스트를 이스케이프한다
    set('meta[name="description"]', 'content', m.description);
    set('link[rel="canonical"]', 'href', m.canonical);
    set('meta[property="og:title"]', 'content', m.title);
    set('meta[property="og:description"]', 'content', m.description);
    set('meta[property="og:url"]', 'content', m.canonical);
    set('meta[name="twitter:title"]', 'content', m.title);
    set('meta[name="twitter:description"]', 'content', m.description);
    if (m.image) {                       // 퀴즈 썸네일이 있으면 정적 페이지의 기본 브랜드 이미지 대신 쓴다
        set('meta[property="og:image"]', 'content', m.image);
        set('meta[name="twitter:image"]', 'content', m.image);
        rewriter.on('meta[property="og:image:width"], meta[property="og:image:height"]', { element(e) { e.remove(); } });
    }
    rewriter.on('head', { element(e) { e.append(`<script type="application/ld+json">${ldJson}</script>`, { html: true }); } });
    // 정적 HTML에는 "불러오는 중..."만 있어서, 크롤러가 볼 수 있도록 제목과 소개 글을 서버에서 넣는다 (사용자에게도 그대로 보이는 '이 콘텐츠에 대하여' 영역)
    const aboutText = cleanDescription(item.description, 1200);
    const noun = kind === 'quiz' ? '이 퀴즈' : kind === 'worldcup' ? '이 월드컵' : '이 밸런스 게임';
    const about = aboutText ? `<section class="about-this"><h2>${noun}에 대하여</h2><h3>${escapeAttr(shownTitle)}</h3><p>${escapeAttr(aboutText)}</p></section>` : '';
    const loadingTitle = { quiz: '#round-quiz-title', worldcup: '#setup-title', balance: '#bal-title' }[kind];
    if (loadingTitle && shownTitle) rewriter.on(loadingTitle, { element(e) { e.setInnerContent(shownTitle); } });
    if (kind === 'balance' && aboutText) rewriter.on('#bal-desc', { element(e) { e.setInnerContent(cleanDescription(item.description, 300)); } });
    if (about || related) rewriter.on('footer', { element(e) { e.before(about + related, { html: true }); } });
    return rewriter.transform(new Response(response.body, { status: response.status, headers }));
}
