import { renderListPage, TIER_LIKE } from './_lib/list-ssr.js';

// GET /worldcup-list  → 정적 worldcup-list.html + 서버가 미리 넣은 월드컵 카드 목록
export const onRequestGet = (context) => renderListPage(context, [
    { selector: '#worldcup-grid', path: '/api/worldcups?sort=latest', kind: 'worldcup', filter: (w) => !TIER_LIKE.test(w.title || '') },
]);
