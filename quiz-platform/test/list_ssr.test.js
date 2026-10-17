import test from 'node:test';
import assert from 'node:assert';
import { cardHtml } from '../functions/_lib/list-ssr.js';

test('server-rendered card escapes title/description and links to the play page by slug', () => {
    const html = cardHtml('quiz', { id: 'abc', slug: 'q-abc', title: '<script>alert(1)</script> 퀴즈', description: '설명 "따옴표" & <b>태그</b> [HASHTAGS:a,b]', thumbnail_url: null });
    assert(!html.includes('<script>') && !html.includes('<b>'), html);
    assert(html.includes('href="https://quiz-rank.com/quiz-play?id=q-abc"'));
    assert(html.includes('&lt;script&gt;'));
    assert(!html.includes('HASHTAGS'));
});

test('server-rendered card only uses https thumbnails and the right page per kind', () => {
    assert(!cardHtml('worldcup', { id: 'w1', title: '월드컵 제목', description: '', thumbnail_url: 'javascript:alert(1)' }).includes('javascript:'));
    assert(cardHtml('worldcup', { id: 'w1', title: '월드컵 제목', description: '', thumbnail_url: 'https://api.test/t.jpg' }).includes("url('https://api.test/t.jpg')"));
    assert(cardHtml('worldcup', { id: 'w1', title: 'x' }).includes('/worldcup-play?id=w1'));
    const b = cardHtml('balance', { id: 'b1', slug: 'food', title: '음식 밸런스', description: '설명', question_count: 9 });
    assert(b.includes('/balance-play?id=food') && b.includes('9개 질문'));
});
