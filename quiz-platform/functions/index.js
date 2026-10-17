import { renderListPage, TIER_LIKE } from './_lib/list-ssr.js';

// GET /  → 정적 index.html + 서버가 미리 넣은 카드 목록(크롤러가 내용을 볼 수 있게)
export const onRequestGet = (context) => renderListPage(context, [
    { selector: '#new-quiz-grid', path: '/api/daily-quiz?sort=latest&limit=5', kind: 'quiz', limit: 4 },
    { selector: '#daily-quiz-grid', path: '/api/daily-quiz?sort=rank&limit=5', kind: 'quiz', limit: 4 },
    { selector: '#worldcup-grid', path: '/api/worldcups?sort=latest', kind: 'worldcup', limit: 4, filter: (w) => !TIER_LIKE.test(w.title || '') },
    { selector: '#tier-grid', path: '/api/worldcups?sort=latest', kind: 'worldcup', limit: 4, filter: (w) => TIER_LIKE.test(w.title || ''), hideSelector: '#tier' },
    { selector: '#balance-grid', path: '/api/balance-games', kind: 'balance', limit: 4, showSelector: '#balance' },
], { dailyPick: true });
