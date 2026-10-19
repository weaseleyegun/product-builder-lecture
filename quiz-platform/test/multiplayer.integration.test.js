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

// ── 5. 시작 뒤에는 방이 닫힌다(늦게 온 사람) ───────────────────────────────────────────────
// 대기실은 게임 시작 전 준비 단계에서만 쓴다. 시작하는 순간 방은 닫히고, 늦게 온 사람은 방 코드를 써도 들어올 수 없으며 인원수에도 들어가지 않는다.
// 방장이 시작을 누르기 전에 들어온 사람만 참가자다.
async function startedRoom(server, { guests = 2 } = {}) {
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const g = [];
    for (let i = 0; i < guests; i++) g.push(await joinByLink(server, code, { nickname: `손님${i + 1}` }));
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();
    return { host, code, guests: g };
}
const CLOSED_MSG = '이미 게임이 시작된 방이라 들어갈 수 없습니다. 방장에게 새 방을 만들어 달라고 부탁해 보세요.';

test('시작 뒤에 초대 링크로 들어온 사람은 입장하지 못하고 처음 화면으로 돌아간다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await startedRoom(server);
    const late = await joinByLink(server, code, { nickname: '지각생' });
    await host.settle();

    assert.deepEqual(late.alerts, [CLOSED_MSG]);
    assert.equal(late.visible('multiplayer-lobby'), false, '대기실이 열려 있으면 안 된다');
    assert.equal(late.visible('quiz-wrapper'), false);
    assert.equal(late.visible('round-select'), true, '처음 화면(라운드 선택)으로 돌아간다');
    assert.equal(late.get('isMultiplayerActive()'), false);
    assert.equal(late.get('roomCode'), '');
    assert.equal(late.get('multiplayerEnabled'), false, '싱글 모드로 돌아간다');
    assert.ok(!/room=/.test(late.sandbox.location.search), '주소에서 room 이 지워진다');
    assert.equal(late.channels.every((c) => !c.joined), true, '채널에서도 나갔다');
    noErrors(server, host, late);
});

test('시작 뒤에 방 코드를 직접 입력해도 들어올 수 없다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await startedRoom(server);
    const late = await openPage({ server, quiz: makeQuiz(5), nickname: '지각생' });
    late.click('mode-multi');
    late.$('multi-room-code').value = code;
    late.document.querySelector('[onclick="manualJoinRoom()"]').click();
    await host.settle();
    assert.deepEqual(late.alerts, [CLOSED_MSG]);
    assert.equal(late.visible('multiplayer-lobby'), false);
    assert.equal(late.get('isMultiplayerActive()'), false);
});

test('늦게 온 사람은 인원수에 들어가지 않아 방장의 다음 버튼이 막히지 않는다', async () => {
    const server = new FakeRealtime();
    const { host, code, guests: [a] } = await startedRoom(server, { guests: 1 });
    await joinByLink(server, code, { nickname: '지각생' });
    await host.settle();

    host.click(host.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '모든 플레이어 응답 대기중... (1/2)', '분모는 참가자(방장+손님1)만');
    a.click(a.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '다음 문제로');
    assert.equal(host.$('next-btn').style.pointerEvents, 'auto');
});

test('시작 순간 대기실에 있던 사람만 참가자로 기록되고, 방장의 presence 에 명단이 실린다', async () => {
    const server = new FakeRealtime();
    const { host, guests: [a, b] } = await startedRoom(server);
    const ids = [host, a, b].map((p) => p.get('myUser.id')).sort();
    assert.deepEqual(server.broadcasts('START_GAME')[0].payload.players.slice().sort(), ids);
    for (const p of [host, a, b]) assert.deepEqual([...p.get('participants')].sort(), ids);
    const hostState = Object.values(host.channels[0].presenceState()).map((x) => x[0]).find((s) => s.isHost);
    assert.equal(hostState.started, true);
    assert.deepEqual(hostState.participants.slice().sort(), ids);
});

test('방장은 시작 뒤에도 점수가 바뀔 때 started/참가자 명단을 잃지 않는다', async () => {
    const server = new FakeRealtime();
    const { host, guests: [a] } = await startedRoom(server, { guests: 1 });
    host.click(host.correctOption());                      // 방장 +10 → presence 갱신
    await host.settle();
    const hostState = Object.values(host.channels[0].presenceState()).map((x) => x[0]).find((s) => s.isHost);
    assert.equal(hostState.score, 10);
    assert.equal(hostState.started, true);
    assert.equal(hostState.participants.length, 2);
    // 그 뒤에 온 사람도 여전히 거절된다
    const late = await joinByLink(server, host.get('roomCode'), { nickname: '지각생' });
    assert.deepEqual(late.alerts, [CLOSED_MSG]);
});

test('손님 쪽 확인을 건너뛰는(고쳐진 화면이 아닌) 접속자가 있어도 방장이 방이 닫혔다고 알리고, 그 사람의 신호는 무시한다', async () => {
    const server = new FakeRealtime();
    const { host, guests: [a] } = await startedRoom(server, { guests: 1 });
    // 브라우저 없이 채널만으로 몰래 들어온 접속자
    const sneaky = { channels: [] };
    const ch = server.clientFor(sneaky).channel('room:' + host.get('roomCode'), { config: { presence: { key: 'usr_sneaky' }, broadcast: { self: false } } });
    const closed = [];
    ch.on('presence', { event: 'sync' }, () => {}).on('broadcast', { event: 'ROOM_CLOSED' }, (m) => closed.push(m.payload));
    ch.subscribe(async (s) => { if (s === 'SUBSCRIBED') await ch.track({ nickname: '몰래', score: 0, isHost: false }); });
    await host.settle();
    assert.deepEqual(closed, [{ userId: 'usr_sneaky' }], '방장이 닫힘을 알렸다');
    assert.equal(server.broadcasts('ROOM_CLOSED').length, 1, '한 번만 알린다');

    // 몰래 보낸 '정답' 신호는 승자·점수·응답 집계에 영향이 없다
    ch.send({ type: 'broadcast', event: 'ANSWER', payload: { userId: 'usr_sneaky', isCorrect: true, score: 10 } });
    await host.settle();
    for (const p of [host, a]) {
        assert.equal(p.get('roundWinnerDetected'), false);
        assert.equal(p.get('answersThisRound.size'), 0);
    }
    // 방장의 분모에도 들어가지 않는다
    host.click(host.wrongOption());
    a.click(a.wrongOption());
    await host.settle();
    assert.equal(host.$('next-btn').innerText, '다음 문제로');
});

test('시작 직전 대기실에 있던 사람이 명단에 없다면(시작 신호를 받고도) 방에서 나간다', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    await host.settle();
    // 방장 쪽 명단에 영희가 아직 반영되기 전에 시작한 것처럼: 방장의 players 에서 영희를 뺀다
    host.run(`delete players[${JSON.stringify(a.get('myUser.id'))}]`);
    host.run('startMultiplayerGame()');
    await host.settle();
    assert.deepEqual(a.alerts, [CLOSED_MSG]);
    assert.equal(a.visible('quiz-wrapper'), false);
});

test('게임 시작 전에는 얼마든지 들어오고 나갈 수 있다(대기실 단계)', async () => {
    const server = new FakeRealtime();
    const { host, code } = await createRoom(server, { nickname: '방장' });
    const a = await joinByLink(server, code, { nickname: '영희' });
    const b = await joinByLink(server, code, { nickname: '철수' });
    await host.settle();
    assert.equal(host.$('player-count').innerText, '3');
    b.close();
    await host.settle();
    assert.equal(host.$('player-count').innerText, '2');
    const c = await joinByLink(server, code, { nickname: '새손님' });
    await host.settle();
    assert.equal(host.$('player-count').innerText, '3');
    assert.deepEqual(c.alerts, []);
    assert.equal(c.visible('multiplayer-lobby'), true);
});

test('이미 시작한 게임에서 방장이 시작 버튼을 다시 눌러도 신호는 한 번만 나간다', async () => {
    const server = new FakeRealtime();
    const { host } = await startedRoom(server, { guests: 1 });
    host.run('startMultiplayerGame()');
    await host.settle();
    assert.equal(server.broadcasts('START_GAME').length, 1);
});

// ── 6. 영상 재생 오류: 한 명에게만 나도 모두 같은 문제를 건너뛴다 ─────────────────────────────
async function videoRoom(server, { guests = 2, n = 5 } = {}) {
    const quiz = makeQuiz(n, { kind: 'video' });
    const { host, code } = await createRoom(server, { nickname: '방장', quiz, withYT: true, rounds: 5 });
    const g = [];
    for (let i = 0; i < guests; i++) g.push(await joinByLink(server, code, { nickname: `손님${i + 1}`, quiz, withYT: true }));
    await host.settle();
    host.click('btn-start-multi');
    await host.settle();
    return { host, code, guests: g, all: [host, ...g] };
}
const ids = (p) => p.get('activeQuizData').map((q) => q.id);

test('한 명만 영상 재생 오류가 나면 모두 같은 문제를 건너뛰고 문제 목록·번호가 같게 유지된다', async () => {
    const server = new FakeRealtime();
    const { host, guests: [a, b], all } = await videoRoom(server);
    const before = ids(host);
    const skippedId = before[0];
    a.run('onPlayerError({ data: 150 })');
    await host.settle();

    for (const p of all) {
        assert.deepEqual(ids(p), before.slice(1), '모두 같은 문제가 빠졌다');
        assert.equal(p.get('currentQuestionIndex'), 0);
        assert.equal(counter(p), 'Question 1 / 4');
        assert.equal(p.get('activeQuizData[currentQuestionIndex].id'), before[1], '이제 다음 문제가 첫 문제다');
    }
    assert.equal(server.broadcasts('SKIP_QUESTION').length, 1);
    assert.equal(server.broadcasts('SKIP_QUESTION')[0].payload.id, skippedId);
    // 이후 진행도 계속 일치한다: 방장이 다음 문제로 가면 모두 같은 번호
    b.click(b.correctOption());
    await host.settle();
    host.click('next-btn');
    await host.settle();
    for (const p of all) { assert.equal(counter(p), 'Question 2 / 4'); assert.equal(p.get('activeQuizData[currentQuestionIndex].id'), before[2]); }
    assert.equal(b.get('myUser.score'), 10, '건너뛴 문제는 점수에 영향이 없고, 다음 문제부터 정상 진행');
    noErrors(server, host, a, b);
});

test('방장이 오류를 겪어도 같은 규칙으로 모두 건너뛴다', async () => {
    const server = new FakeRealtime();
    const { host, all } = await videoRoom(server);
    const before = ids(host);
    host.run('onPlayerError({ data: 101 })');
    await host.settle();
    for (const p of all) assert.deepEqual(ids(p), before.slice(1));
});

test('여러 명이 동시에 같은 문제의 오류를 알려도 문제는 한 번만 건너뛴다', async () => {
    const server = new FakeRealtime();
    const { host, all } = await videoRoom(server, { guests: 2, n: 6 });
    const before = ids(host);
    for (const p of all) p.run('onPlayerError({ data: 150 })');
    await host.settle();
    assert.equal(server.broadcasts('VIDEO_ERROR').length, 3);
    assert.equal(server.broadcasts('SKIP_QUESTION').length, 1);
    for (const p of all) assert.deepEqual(ids(p), before.slice(1));
});

test('이미 누군가 답한 뒤 들어온 오류 신고는 무시한다(문제를 도중에 바꾸지 않는다)', async () => {
    const server = new FakeRealtime();
    const { host, guests: [a], all } = await videoRoom(server, { guests: 1 });
    const before = ids(host);
    host.click(host.wrongOption());
    await host.settle();
    a.run('onPlayerError({ data: 150 })');
    await host.settle();
    assert.equal(server.broadcasts('SKIP_QUESTION').length, 0);
    for (const p of all) assert.deepEqual(ids(p), before);
});

test('지나간 문제에 대한 늦은 신고는 현재 문제에 영향이 없다', async () => {
    const server = new FakeRealtime();
    const { host, guests: [a], all } = await videoRoom(server, { guests: 1 });
    const before = ids(host);
    host.click(host.correctOption());
    await host.settle();
    host.click('next-btn');
    await host.settle();
    // 첫 문제에 대한 신고가 뒤늦게 도착
    a.run(`multiplayerReportVideoError(0)`);
    await host.settle();
    assert.equal(server.broadcasts('SKIP_QUESTION').length, 0);
    for (const p of all) assert.deepEqual(ids(p), before);
});

test('마지막 문제에서 오류가 나면 모두 결과 화면으로 간다', async () => {
    const server = new FakeRealtime();
    const { host, all } = await videoRoom(server, { guests: 1, n: 5 });
    // 4문제를 정답으로 넘기고 마지막 문제로
    for (let i = 0; i < 4; i++) { host.click(host.correctOption()); await host.settle(); host.click('next-btn'); await host.settle(); }
    assert.equal(counter(host), 'Question 5 / 5');
    host.run('onPlayerError({ data: 150 })');
    await host.settle();
    for (const p of all) { assert.equal(p.$('quiz-result').style.display, 'block'); assert.equal(ids(p).length, 4); }
});

test('혼자 풀 때(싱글)는 예전처럼 그 사람의 목록에서 문제를 지우고 다음 문제를 연다', async () => {
    const server = new FakeRealtime();
    const solo = await openPage({ server, quiz: makeQuiz(5, { kind: 'video' }), withYT: true });
    solo.document.querySelector('.round-btn[data-count="5"]').click();
    await solo.settle();
    const before = ids(solo);
    solo.run('onPlayerError({ data: 150 })');
    assert.deepEqual(ids(solo), before.slice(1));
    assert.equal(solo.get('currentQuestionIndex'), 0);
    assert.equal(server.sent.length, 0, '방에는 아무 신호도 보내지 않는다');
});

// ── 7. 알려진 한계(원하는 동작을 todo 로 적어 둔다) ────────────────────────────────────────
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

// ── 8. 전송 크기 ───────────────────────────────────────────────────────────────────────────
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
