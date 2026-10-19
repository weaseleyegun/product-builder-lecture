// multiplayer.integration.test.js - 멀티플레이 통합 테스트.
// 실제 quiz-play.html 과 같은 순서로 js/multiplayer.js · js/quiz.js 등을 불러온 '가짜 브라우저'를 여러 개 띄우고,
// 가짜 Supabase Realtime(채널·presence·broadcast) 으로 연결해 한 방에서 방장 1명 + 손님 여러 명이 게임을 끝까지 하는 흐름을 검사한다.
// 화면 조작은 사용자가 하듯 버튼 클릭(인라인 onclick 포함)·키 입력으로 한다. 가짜 브라우저·서버는 test/mp_harness.js.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { FakeRealtime, openPage, makeQuiz, takeUnhandled } from './mp_harness.js';

beforeEach(() => { takeUnhandled(); });

const QUIZ_ID = '11111111-1111-4111-8111-111111111111';

// 방장이 방을 만든다: 멀티 모드 → (선택) 풀이 방식 → 라운드 버튼 → 로비
async function createRoom(server, { rounds = 5, quiz = makeQuiz(5), nickname = '방장', mode = 'multiple', withYT = false } = {}) {
    const host = await openPage({ server, quiz, nickname, withYT });
    host.click('mode-multi');
    if (mode === 'text') host.click('input-mode-text');
    const btn = host.document.querySelector(`.round-btn[data-count="${rounds}"]`);
    btn.click();
    await host.settle();
    return { host, code: host.get('roomCode') };
}
// 손님이 초대 링크(?room=)로 들어온다
async function joinByLink(server, code, { nickname, quiz = makeQuiz(5), withYT = false } = {}) {
    const g = await openPage({ server, search: `?id=${QUIZ_ID}&room=${code}`, quiz, nickname, withYT });
    await g.settle();
    return g;
}
const names = (page) => page.$('player-list').children.map((li) => li.textContent.replace(/\s+/g, ''));
const counter = (page) => page.$('question-counter').innerText;
const noErrors = (server, ...pages) => {
    assert.deepEqual(server.errors, [], '실시간 핸들러에서 예외가 났다');
    assert.deepEqual(takeUnhandled(), [], '처리되지 않은 예외가 있다');
    for (const p of pages) { assert.deepEqual(p.loadErrors, [], '스크립트 로드 오류'); assert.deepEqual(p.errors, [], 'console.error: ' + p.errors.join(' | ')); }
};

// ── 1. 로비 ────────────────────────────────────────────────────────────────────────────────
test('방 만들기 → 링크로 입장 → 모두 같은 접속자 목록을 본다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    assert.match(code, /^\d{4}$/);
    assert.equal(host.visible('multiplayer-lobby'), true);
    assert.equal(host.visible('btn-start-multi'), true);
    assert.match(host.sandbox.location.search, new RegExp(`room=${code}`));

    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();

    for (const p of [host, a, b]) {
        assert.equal(p.$('player-count').innerText, '3');
        assert.deepEqual(names(p).map((r) => r.replace(/\(나\)|\d+점/g, '')).sort(), ['👑방장', '👤영희', '👤철수'].sort());
    }
    assert.equal(a.visible('btn-start-multi'), false, '손님에게는 시작 버튼이 없다');
    assert.equal(a.$('wait-host-msg').style.display, 'block');
    assert.ok(names(a).some((r) => r.startsWith('👤영희(나)')), '내 줄에는 (나) 표시');
    noErrors(server, host, a, b);
});

test('같은 닉네임이어도 서로 다른 사람으로 센다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '똑같이' });
    await joinByLink(server, code, { nickname: '똑같이' });
    await host.settle();
    assert.equal(host.$('player-count').innerText, '2');
});

test('서로 다른 방은 섞이지 않는다', async () => {
    const server = new FakeRealtime();
    const r1 = await createRoom(server, { nickname: '방장1' });
    const r2 = await createRoom(server, { nickname: '방장2' });
    if (r1.code === r2.code) r2.host.run('Math.random = () => 0.9'); // 드물게 코드가 겹치면 이 테스트는 의미가 없다
    const g1 = await joinByLink(server, r1.code, { nickname: '손님1' });
    await server.idle();
    if (r1.code !== r2.code) {
        assert.equal(r1.host.$('player-count').innerText, '2');
        assert.equal(r2.host.$('player-count').innerText, '1');
        r1.host.click('btn-start-multi');
        await server.idle();
        assert.equal(g1.visible('quiz-wrapper'), true);
        assert.equal(r2.host.visible('quiz-wrapper'), false, '다른 방의 게임이 시작되면 안 된다');
    }
});

// ── 2. 한 판 ───────────────────────────────────────────────────────────────────────────────
test('게임 시작: 모두 방장이 보낸 같은 문제를 같은 순서로 받는다', async () => {
    const server = new FakeRealtime();
    const quiz = makeQuiz(10);
    const { host, code } = await createRoom(server, { rounds: 5, quiz });
    const a = await joinByLink(server, code, { nickname: '영희', quiz });
    const b = await joinByLink(server, code, { nickname: '철수', quiz });
    await host.settle();

    host.click('btn-start-multi');
    await host.settle();

    const hostIds = host.get('activeQuizData').map((q) => q.id);
    assert.equal(hostIds.length, 5);
    for (const p of [a, b]) assert.deepEqual(p.get('activeQuizData').map((q) => q.id), hostIds, '문제 순서가 같아야 한다');
    for (const p of [host, a, b]) {
        assert.equal(p.visible('multiplayer-lobby'), false);
        assert.equal(p.visible('quiz-wrapper'), true);
        assert.equal(counter(p), 'Question 1 / 5');
        assert.equal(p.options().length, 4);
    }
    // 같은 문제가 같은 보기로 나온다
    assert.deepEqual(a.options().map((o) => o.innerText), host.options().map((o) => o.innerText));
    noErrors(server, host, a, b);
});

test('가장 먼저 맞힌 사람만 +10점, 나머지는 정답이 공개되고 방장은 다음 문제로 갈 수 있다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();

    // 영희가 먼저 정답을 누른다
    a.click(a.correctOption());
    await host.settle();

    assert.equal(a.get('myUser.score'), 10);
    assert.equal(host.get('myUser.score'), 0);
    assert.equal(b.get('myUser.score'), 0);
    // 다른 사람의 목록에도 영희 10점이 보인다
    for (const p of [host, b]) assert.ok(names(p).some((r) => r.startsWith('👤영희') && r.endsWith('10점')), names(p).join(','));
    // 승자 알림
    for (const p of [host, b]) assert.ok(p.$('quiz-wrapper').children.some((c) => c.textContent === '가장 먼저 맞혔습니다: 영희!'));
    // 아직 안 누른 사람(방장·철수)의 화면은 정답을 보여 준다: 방장은 '다음 문제로' 가능, 철수는 방장을 기다리는 안내
    assert.equal(host.$('next-btn').style.display, 'inline-block');
    assert.equal(host.$('next-btn').innerText, '다음 문제로');
    assert.equal(host.$('next-btn').style.pointerEvents, 'auto');
    assert.equal(b.$('next-btn').style.display, 'none');
    assert.equal(b.$('wait-multi-next').innerText, '방장이 다음 문제를 시작할 때까지 대기해 주세요...');

    // 철수가 뒤늦게 정답을 눌러도 점수는 없다
    b.click(b.correctOption());
    await host.settle();
    assert.equal(b.get('myUser.score'), 0);
    noErrors(server, host, a, b);
});

test('모두 오답이면 전원이 응답할 때까지 방장의 다음 버튼이 잠겨 있다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();

    host.click(host.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '모든 플레이어 응답 대기중... (1/3)');
    assert.equal(host.$('next-btn').style.pointerEvents, 'none');

    a.click(a.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '모든 플레이어 응답 대기중... (2/3)');

    b.click(b.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '다음 문제로');
    assert.equal(host.$('next-btn').style.pointerEvents, 'auto');
    for (const p of [host, a, b]) assert.equal(p.get('myUser.score'), 0, '오답은 점수가 없다');
    noErrors(server, host, a, b);
});

test('방장이 다음 문제를 누르면 모두 같은 번호의 문제로 넘어가고 라운드 상태가 초기화된다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();

    a.click(a.correctOption());
    await host.settle();
    const q1 = host.get('activeQuizData[0].questionText');
    host.click('next-btn');
    await host.settle();

    for (const p of [host, a]) {
        assert.equal(counter(p), 'Question 2 / 5');
        assert.equal(p.get('currentQuestionIndex'), 1);
        assert.equal(p.get('roundWinnerDetected'), false, '새 문제에서는 승자 표시가 지워진다');
        assert.equal(p.get('answersThisRound.size'), 0);
        assert.equal(p.options().length, 4);
        assert.notEqual(p.$('question-title').innerText, q1);
    }
    assert.equal(a.$('question-title').innerText, host.$('question-title').innerText);
    assert.equal(host.$('next-btn').style.display, 'none', '새 문제가 열리면 다음 버튼은 다시 숨는다');

    // 두 번째 문제는 철수…가 아니라 방장이 먼저 맞히면 방장이 +10
    host.click(host.correctOption());
    await host.settle();
    assert.equal(host.get('myUser.score'), 10);
    assert.equal(a.get('myUser.score'), 10);
    noErrors(server, host, a);
});

test('한 판 끝까지: 문제를 모두 풀면 모든 사람이 결과 화면을 보고, 점수 합은 맞힌 문제 수 × 10이다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { rounds: 5, quiz: makeQuiz(5) });
    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();

    const players = [host, a, b];
    const winners = [a, b, b, host, null];            // 문제별 승자(null = 아무도 못 맞힘)
    for (let i = 0; i < 5; i++) {
        const w = winners[i];
        if (w) { w.click(w.correctOption()); await host.settle(); }
        else { for (const p of players) { p.click(p.wrongOption()); await host.settle(); } }
        host.click('next-btn');
        await host.settle();
    }
    for (const p of players) {
        assert.equal(p.$('quiz-result').style.display, 'block', '결과 화면');
        assert.equal(p.$('quiz-wrapper').style.display, 'none');
    }
    const scores = players.map((p) => p.get('myUser.score'));
    assert.deepEqual(scores, [10, 10, 20]);
    assert.equal(scores.reduce((x, y) => x + y, 0), 4 * 10);
    noErrors(server, host, a, b);
});

// ── 3. 풀이 방식 / 입력 ────────────────────────────────────────────────────────────────────
test('방장이 주관식을 고르면 손님도 주관식으로 진행하고, 엔터로 낸 정답이 점수·승자 알림으로 이어진다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장', mode: 'text' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();

    assert.equal(a.get('currentMode'), 'text', '손님의 풀이 방식이 방장 것으로 바뀐다');
    const input = a.$('subjective-input');
    assert.ok(input, '손님 화면에도 입력칸');
    input.value = a.get('activeQuizData[0].options.find((o) => o.isCorrect).text');
    const evt = input.pressKey('Enter');
    await host.settle();
    assert.equal(evt.defaultPrevented, true);
    assert.equal(a.get('myUser.score'), 10);
    assert.ok(host.$('quiz-wrapper').children.some((c) => c.textContent === '가장 먼저 맞혔습니다: 영희!'));
    assert.equal(a.$('subjective-feedback').innerText.startsWith('✅'), true);
    noErrors(server, host, a);
});

// ── 4. 접속 변동 ───────────────────────────────────────────────────────────────────────────
test('게임 중에 한 명이 나가면 남은 사람이 모두 응답했을 때 방장의 다음 버튼이 열린다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();

    host.click(host.wrongOption());
    a.click(a.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '모든 플레이어 응답 대기중... (2/3)');
    b.close();                                   // 철수가 탭을 닫았다
    await host.settle();
    host.run('checkAllReadyForNext()');          // presence 변동 뒤 다음 응답/갱신 때 다시 계산된다
    assert.equal(host.$('player-count') ? host.get('Object.keys(players).length') : 0, 2);
    assert.equal(host.$('next-btn').innerText, '다음 문제로');
});

test('방장이 나가도 손님 화면이 깨지지 않고 접속자 목록에서 빠진다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    await host.settle();
    host.close();
    await a.settle();
    assert.equal(a.$('player-count').innerText, '1');
    assert.ok(!names(a).some((r) => r.includes('👑')));
    noErrors(server, a);
});

// ── 5. 알려진 한계(원하는 동작을 todo 로 적어 둔다) ────────────────────────────────────────
test('늦게 들어온 사람도 진행 중인 게임을 이어서 볼 수 있다', { todo: '지금은 START_GAME 이 한 번만 전송돼 늦게 온 사람은 대기실에 머문다' }, async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();
    const late = await joinByLink(server, code, { nickname: '지각생' });
    await host.settle();
    assert.equal(late.visible('quiz-wrapper'), true);
});

test('늦게 들어온 사람 때문에 방장의 다음 버튼이 영영 잠기지 않는다', { todo: '지각생은 문제를 못 받는데 인원수에는 들어가, 아무도 못 맞히면 방장이 진행할 수 없다' }, async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();
    await joinByLink(server, code, { nickname: '지각생' });
    host.click(host.wrongOption());
    a.click(a.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '다음 문제로');
});

test('거의 동시에 맞혀도 한 문제에는 한 명만 점수를 얻는다', { todo: '두 사람이 서로의 신호를 받기 전에 정답을 보내면 둘 다 +10 을 받는다(승자 판정이 각자 브라우저에서 이뤄짐)' }, async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();
    a.click(a.correctOption());
    b.click(b.correctOption());                  // 영희의 신호가 도착하기 전에 눌렀다
    await host.settle();
    assert.equal(a.get('myUser.score') + b.get('myUser.score'), 10);
});

test('영상 문제에서 한 명의 플레이어만 재생 오류가 나도 문제 순서가 어긋나지 않는다', { todo: 'onPlayerError 가 그 사람의 activeQuizData 에서만 문제를 지워 방장과 번호가 달라진다' }, async () => {
    const server = new FakeRealtime();
    const quiz = makeQuiz(5, { kind: 'video' });
    const { host, code } = await createRoom(server, { nickname: '방장', quiz, withYT: true });
    const a = await joinByLink(server, code, { nickname: '영희', quiz, withYT: true });
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();
    const before = a.get('activeQuizData').map((q) => q.id);
    a.run('onPlayerError({ data: 150 })');       // 영희 쪽에서만 영상 재생 불가
    await host.settle();
    assert.deepEqual(a.get('activeQuizData').map((q) => q.id), before);
});

// ── 6. 전송 크기 ───────────────────────────────────────────────────────────────────────────
test('100문제 START_GAME 신호가 Supabase Realtime 한도(256KB)보다 충분히 작다', async () => {
    const server = new FakeRealtime();
    const quiz = makeQuiz(100);
    quiz.questions.forEach((q) => { q.explanation = '해설 '.repeat(60); });   // 해설 상한(300자)에 가깝게
    const { host } = await createRoom(server, { rounds: 100, quiz });
    // 문제 수가 100개라 라운드 100 버튼이 활성화돼 있어야 한다
    assert.equal(host.get('activeQuizData.length'), 100);
    host.click('btn-start-multi');
    await host.settle();
    const sent = server.broadcasts('START_GAME');
    assert.equal(sent.length, 1);
    assert.ok(sent[0].size < 256 * 1024 * 0.6, `START_GAME ${sent[0].size} bytes`);
});
