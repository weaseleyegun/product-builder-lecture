import { renderListPage } from './_lib/list-ssr.js';

// GET /quiz-list  → 정적 quiz-list.html + 서버가 미리 넣은 퀴즈 카드 목록
export const onRequestGet = (context) => renderListPage(context, [
    { selector: '#daily-quiz-grid', path: '/api/daily-quiz?sort=latest', kind: 'quiz' },
]);
