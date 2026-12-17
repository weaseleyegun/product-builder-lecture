// quiz_result_stats.test.js - /api/quiz-result: 정답·오답 수 범위 검사와 통계 함수 호출 경로(서버 키).
// update_quiz_stats 는 공개 실행 권한을 거뒀다(sql/migrations/2026-12-17_revoke_update_quiz_stats.sql) → Worker 는 서버 키 클라이언트로 부른다.
import test from 'node:test';
import assert from 'node:assert/strict';
import { handleQuizResult } from '../src/routes/quiz.js';

const ID = '11111111-1111-4111-8111-111111111111';
const req = (body) => ({ json: async () => body });
function anonClient(calls, touched = []) {
    return {
        from() { touched.push('from'); return { select() { return { eq() { return { single: async () => ({ data: { correct_count: 0, incorrect_count: 0, game_count: 0 } }) }; }, order: async () => ({ data: null }) }; }, update() { return { eq: async () => ({}) }; } }; },
        rpc: async (n) => { calls.push(['anon', n]); return {}; },
    };
}

test('quiz-result: 정답·오답 수가 0~100 정수가 아니면 통계에 넣지 않는다(400)', async () => {
    const calls = [], touched = [];
    for (const bad of [{ correctCount: 1e9 }, { correctCount: -1 }, { correctCount: 1.5 }, { correctCount: '5' }, { correctCount: 60, incorrectCount: 60 }]) {
        const res = await handleQuizResult(req({ quizId: ID, ...bad }), anonClient(calls, touched));
        assert.equal(res.status, 400, JSON.stringify(bad));
    }
    assert.equal(touched.length, 0, '잘못된 요청은 DB 를 건드리지 않는다');
    assert.deepEqual(calls, []);
});

test('quiz-result: 통계 함수는 서버 키 클라이언트가 있으면 그것으로 부른다', async () => {
    const calls = [];
    const service = { rpc: async (n) => { calls.push(['service', n]); return {}; } };
    const ok = await handleQuizResult(req({ quizId: ID, correctCount: 2, incorrectCount: 3 }), anonClient(calls), service);
    assert.notEqual(ok.status, 400);
    assert.deepEqual(calls, [['service', 'update_quiz_stats']]);
    calls.length = 0;
    await handleQuizResult(req({ quizId: ID, correctCount: 2, incorrectCount: 3 }), anonClient(calls));
    assert.deepEqual(calls, [['anon', 'update_quiz_stats']], '키가 없으면 예전처럼');
});
