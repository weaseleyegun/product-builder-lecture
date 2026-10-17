import { renderListPage } from './_lib/list-ssr.js';

// GET /balance-list  → 정적 balance-list.html + 서버가 미리 넣은 밸런스 게임 카드 목록
export const onRequestGet = (context) => renderListPage(context, [
    { selector: '#balance-grid', path: '/api/balance-games', kind: 'balance' },
], { emptyGuard: true });
