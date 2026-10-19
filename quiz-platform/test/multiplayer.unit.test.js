// multiplayer.unit.test.js - js/multiplayer.js 단위 테스트.
// quiz.js 는 빼고(가짜 loadQuestion 등으로 대체) multiplayer.js 만 실제 quiz-play.html 구조 위에서 실행해, 함수 하나하나의 동작을 확인한다.
// 가짜 브라우저·가짜 Supabase Realtime 은 test/mp_harness.js.
import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { FakeRealtime, openPage, takeUnhandled } from './mp_harness.js';

const QUIZ = 'quiz-xyz';
const SEARCH = `?id=${QUIZ}`;

// quiz.js 가 전역으로 제공하는 것들을 기록용 가짜로 대체한다.
async function unitPage({ server = new FakeRealtime(), search = SEARCH, ...opts } = {}) {
    const calls = [];
    const page = await openPage({
        server, search, scripts: ['js/utils/config.js', 'js/multiplayer.js'],
        stubs: {
            loadQuestion: (i) => calls.push(['loadQuestion', i]),
            showAnswerResult: (v) => calls.push(['showAnswerResult', v]),
            showResult: () => calls.push(['showResult']),
            activeQuizData: [], currentMode: 'multiple', currentQuestionIndex: 0, playTimer: 0, quizId: QUIZ,
            player: { stopVideo: () => calls.push(['stopVideo']) },
        },
        ...opts,
    });
    page.calls = calls;
    return page;
}

// 방에 들어와 있는 '다른 사람'(브라우저 없이 채널만) — 사람 수·점수·메시지를 흉내 낸다.
function peer(server, code, key, state) {
    const page = { channels: [] };
    const ch = server.clientFor(page).channel('room:' + code, { config: { presence: { key }, broadcast: { self: false } } });
    const got = [];
    ch.on('presence', { event: 'sync' }, () => {}).on('broadcast', { event: 'ANSWER' }, (m) => got.push(m.payload));
    ch.subscribe(async (s) => { if (s === 'SUBSCRIBED' && state) await ch.track(state); });
    return { ch, page, got, send: (event, payload) => ch.send({ type: 'broadcast', event, payload }), track: (st) => ch.track(st), leave: () => ch.unsubscribe() };
}

const hostRoom = async (page, count = 5) => { page.click('mode-multi'); page.run(`createMultiplayerRoom(${count})`); await page.settle(); return page.get('roomCode'); };
const listText = (page) => page.$('player-list').children.map((li) => li.textContent.replace(/\s+/g, ''));   // 칸 사이 공백은 무시하고 내용만 비교
// 앞선 테스트가 남긴 비동기 예외가 다음 테스트로 새지 않게 비운다
beforeEach(() => { takeUnhandled(); });
const noUnhandled = () => assert.deepEqual(takeUnhandled(), [], '처리되지 않은 예외가 있다');

// ── 모드 전환 ──────────────────────────────────────────────────────────────────────────────
test('setGameMode: 멀티는 설정 패널을 열고 켜진 상태가 되며, 싱글은 되돌린다', async () => {
    const page = await unitPage();
    assert.equal(page.get('multiplayerEnabled'), false);
    page.click('mode-multi');
    assert.equal(page.$('multi-settings').style.display, 'block');
    assert.equal(page.get('multiplayerEnabled'), true);
    assert.equal(page.$('mode-multi').style.backgroundColor, 'var(--primary-color)');
    assert.equal(page.$('mode-single').style.backgroundColor, 'var(--card-bg)');
    assert.match(page.$('round-prompt').innerText, /방을 먼저 생성/);

    page.click('mode-single');
    assert.equal(page.$('multi-settings').style.display, 'none');
    assert.equal(page.get('multiplayerEnabled'), false);
    assert.equal(page.$('mode-single').style.backgroundColor, 'var(--primary-color)');
    assert.equal(page.$('round-buttons').style.display, 'grid');
    assert.equal(page.$('round-prompt').style.display, 'block');
});

test('isMultiplayerActive: 멀티 모드이면서 방 코드가 있을 때만 참', async () => {
    const page = await unitPage();
    for (const [enabled, code, want] of [[false, '', false], [true, '', false], [false, '1234', false], [true, '1234', true]]) {
        page.run(`multiplayerEnabled = ${enabled}; roomCode = '${code}'`);
        assert.equal(page.get('isMultiplayerActive()'), want, `enabled=${enabled} code='${code}'`);
    }
});

test('닉네임 칸은 Guest+숫자 4자리로 미리 채워지고, 이미 쓴 값은 건드리지 않는다', async () => {
    const a = await unitPage();
    assert.match(a.$('multi-nickname').value, /^Guest\d{4}$/);
    const b = await unitPage({ nickname: '내닉네임' });
    assert.equal(b.$('multi-nickname').value, '내닉네임');
});

// ── 방 만들기 / 입장 ──────────────────────────────────────────────────────────────────────
test('createMultiplayerRoom: 4자리 방 코드(1000~9999), 방장 표시, 로비·시작 버튼, 주소에 room 이 붙는다', async () => {
    for (const [rnd, want] of [[0, '1000'], [0.999999999, '9999'], [0.5, '5500']]) {
        const server = new FakeRealtime();
        const page = await unitPage({ server });
        page.click('mode-multi');
        page.run(`var __n = 0; Math.random = () => (__n++ === 0 ? 0.123456789 : ${rnd})`);   // 첫 호출은 사용자 id, 다음이 방 코드
        page.run('createMultiplayerRoom(5)');
        await page.settle();
        assert.equal(page.get('roomCode'), want);
        assert.equal(page.get('isHost'), true);
        assert.equal(page.$('lobby-room-code').innerText, want);
        assert.equal(page.visible('multiplayer-lobby'), true);
        assert.equal(page.visible('round-select'), false);
        assert.equal(page.$('btn-start-multi').style.display, 'block');
        assert.equal(page.sandbox.location.search, `?id=${QUIZ}&room=${want}`);
        assert.ok(server.rooms.has('room:' + want), '채널 이름은 room:<코드>');
        assert.match(page.get('myUser.id'), /^usr_[a-z0-9]+$/);
        noUnhandled();
    }
});

test('joinMultiplayerRoom(주소의 ?room=): 자동으로 손님으로 대기실에 들어간다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server, search: `?id=${QUIZ}&room=4321` });
    await page.settle();
    assert.equal(page.get('isHost'), false);
    assert.equal(page.get('roomCode'), '4321');
    assert.equal(page.get('multiplayerEnabled'), true);
    assert.equal(page.$('lobby-room-code').innerText, '4321');
    assert.equal(page.visible('multiplayer-lobby'), true);
    assert.equal(page.$('wait-host-msg').style.display, 'block');
    assert.equal(page.visible('btn-start-multi'), false, '손님에게는 시작 버튼이 없다');
    assert.ok(server.rooms.has('room:4321'));
    noUnhandled();
});

test('manualJoinRoom: 코드를 비우면 안내만, 공백은 잘라서 입장하고 주소를 바꾼다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    page.click('mode-multi');
    const joinBtn = page.document.querySelector('[onclick="manualJoinRoom()"]');
    page.$('multi-room-code').value = '   ';
    joinBtn.click();
    await page.settle();
    assert.deepEqual(page.alerts, ['방 코드를 입력해주세요!']);
    assert.equal(page.get('roomCode'), '');
    assert.equal(server.rooms.size, 0);

    page.$('multi-room-code').value = ' 5555 ';
    joinBtn.click();
    await page.settle();
    assert.equal(page.get('roomCode'), '5555');
    assert.equal(page.sandbox.location.search, `?id=${QUIZ}&room=5555`);
    assert.equal(page.visible('multiplayer-lobby'), true);
    noUnhandled();
});

test('방 코드에 HTML 이 섞여 있어도 글자로만 표시한다', async () => {
    const evil = '<img src=x onerror=alert(1)>';
    const page = await unitPage({ search: `?id=${QUIZ}&room=${encodeURIComponent(evil)}` });
    await page.settle();
    assert.equal(page.$('lobby-room-code').innerText, evil);
    assert.equal(page.$('lobby-room-code').children.length, 0);
    noUnhandled();
});

// ── 서버 연결 ─────────────────────────────────────────────────────────────────────────────
test('initSupabase: 설정은 한 번만 받고, 받은 URL·키로 클라이언트를 만든다. 닉네임은 입력칸 값(공백 제거)', async () => {
    const page = await unitPage({ nickname: '  민수  ' });
    await hostRoom(page);
    page.run('createMultiplayerRoom(5)');           // 한 번 더 호출해도
    await page.settle();
    assert.equal(page.fetchLog.filter((u) => u.includes('/api/config')).length, 1);
    assert.deepEqual(page.supabaseArgs, ['https://example.supabase.co', 'anon-key-for-tests']);
    assert.equal(page.get('myUser.nickname'), '민수');
});

test('닉네임을 비우면 Guest 기본값을 쓴다', async () => {
    const page = await unitPage({ nickname: '   ' });
    await hostRoom(page);
    assert.match(page.get('myUser.nickname'), /^Guest\d{4}$/);
});

test('닉네임은 20자까지만 쓴다(길이 제한)', async () => {
    const page = await unitPage({ nickname: '가'.repeat(100) });
    await hostRoom(page);
    assert.equal(page.get('myUser.nickname').length, 20);
});

test('서버(/api/config)에 접속하지 못하면 안내하고, 대기실로 넘어가거나 예외를 던지지 않는다 — 방 만들기', async () => {
    const page = await unitPage({ fetchFail: true });
    page.click('mode-multi');
    page.run('createMultiplayerRoom(5)');
    await page.settle();
    assert.deepEqual(page.alerts, ['멀티플레이 서버에 접속할 수 없습니다.']);
    assert.equal(page.visible('multiplayer-lobby'), false);
    assert.equal(page.visible('round-select'), true, '다시 시도할 수 있게 라운드 선택 화면을 그대로 둔다');
    assert.equal(page.get('isMultiplayerActive()'), false, '방 코드가 남아 있으면 안 된다');
    noUnhandled();
});

test('서버(/api/config)에 접속하지 못하면 안내하고 예외를 던지지 않는다 — 링크로 입장', async () => {
    const page = await unitPage({ fetchFail: true, search: `?id=${QUIZ}&room=7777` });
    await page.settle();
    assert.deepEqual(page.alerts, ['멀티플레이 서버에 접속할 수 없습니다.']);
    assert.equal(page.visible('multiplayer-lobby'), false);
    assert.equal(page.get('isMultiplayerActive()'), false);
    noUnhandled();
});

test('방에 들어가지 않은 상태(채널 없음)에서 답·다음 문제 신호를 보내도 예외가 없다', async () => {
    const page = await unitPage();
    page.run('multiplayerEnabled = true');
    assert.equal(page.get('multiplayerSendAnswer(true)'), true);
    page.run('multiplayerSendNext(1)');
    page.run('isHost = true; startMultiplayerGame()');
    assert.equal(page.server.sent.length, 0);
});

// ── 대기실(접속자 목록) ───────────────────────────────────────────────────────────────────
test('대기실 목록: 방장 👑 / 손님 👤, 나 표시, 점수, 인원 수', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server, nickname: '방장님' });
    const code = await hostRoom(page);
    peer(server, code, 'usr_guest1', { nickname: '철수', score: 30, isHost: false });
    await page.settle();
    const rows = listText(page);
    assert.equal(rows.length, 2);
    assert.equal(rows.find((r) => r.includes('방장님')), '👑방장님(나)0점');
    assert.equal(rows.find((r) => r.includes('철수')), '👤철수30점');
    assert.equal(page.$('player-count').innerText, '2');
});

test('접속자가 나가면 목록과 인원 수가 줄어든다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    const code = await hostRoom(page);
    const a = peer(server, code, 'usr_a', { nickname: '가', score: 0, isHost: false });
    const b = peer(server, code, 'usr_b', { nickname: '나', score: 0, isHost: false });
    await page.settle();
    assert.equal(page.$('player-count').innerText, '3');
    a.leave();
    await page.settle();
    assert.equal(page.$('player-count').innerText, '2');
    assert.ok(!listText(page).some((r) => r.startsWith('👤가')));
    b.leave();
    await page.settle();
    assert.equal(page.$('player-count').innerText, '1');
});

test('닉네임에 HTML 이 들어 있어도 태그로 해석하지 않는다(다른 사람에게 퍼지는 XSS 방지)', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    const code = await hostRoom(page);
    const evil = '<img src=x onerror=alert(document.cookie)>';
    peer(server, code, 'usr_evil', { nickname: evil, score: 0, isHost: false });
    peer(server, code, 'usr_evil2', { nickname: '<script>alert(1)</script>', score: 0, isHost: false });
    peer(server, code, 'usr_evil3', { nickname: '점수 조작', score: '<img src=x onerror=alert(2)>', isHost: false });   // 점수 칸으로도 들어올 수 있다
    await page.settle();
    assert.equal(page.$('player-list').querySelectorAll('img').length, 0, 'img 태그가 만들어졌다');
    assert.equal(page.$('player-list').querySelectorAll('script').length, 0, 'script 태그가 만들어졌다');
    assert.ok(page.$('player-list').textContent.includes(evil.slice(0, 20)), '글자 그대로(20자까지) 보여 줘야 한다');
    assert.ok(listText(page).some((r) => r.includes('점수조작') && r.endsWith('0점')), '숫자가 아닌 점수는 0점으로 본다');
});

test('다른 사람의 아주 긴 닉네임은 잘라서 보여 준다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    const code = await hostRoom(page);
    peer(server, code, 'usr_long', { nickname: 'ㅋ'.repeat(500), score: 0, isHost: false });
    await page.settle();
    const row = listText(page).find((r) => r.includes('ㅋ'));
    assert.ok(row.length < 40, `표시 길이 ${row.length}`);
});

// ── 게임 시작 ─────────────────────────────────────────────────────────────────────────────
const QS = [{ id: 'a', options: [{ id: 'A', text: '정답', isCorrect: true }] }, { id: 'b', options: [{ id: 'A', text: '정답2', isCorrect: true }] }];

test('startMultiplayerGame: 방장만 START_GAME 을 보내고, 문제 목록과 풀이 방식을 함께 보낸다', async () => {
    const server = new FakeRealtime();
    const guest = await unitPage({ server, search: `?id=${QUIZ}&room=2468` });
    await guest.settle();
    guest.run('startMultiplayerGame()');
    await guest.settle();
    assert.equal(server.broadcasts('START_GAME').length, 0, '손님은 보내지 못한다');

    const host = await unitPage({ server: new FakeRealtime() });
    await hostRoom(host);
    host.sandbox.activeQuizData = JSON.parse(JSON.stringify(QS));
    host.sandbox.currentMode = 'text';
    host.run('startMultiplayerGame()');
    await host.settle();
    const sent = host.server.broadcasts('START_GAME');
    assert.equal(sent.length, 1);
    assert.deepEqual(sent[0].payload, { questions: QS, mode: 'text', players: [host.get('myUser.id')] }, '시작 순간의 참가자 명단도 함께 보낸다');
});

test('START_GAME 수신: 문제·풀이 방식을 받고 대기실을 닫고 첫 문제를 연다', async () => {
    const server = new FakeRealtime();
    const guest = await unitPage({ server, search: `?id=${QUIZ}&room=2468` });
    await guest.settle();
    const hostPeer = peer(server, '2468', 'usr_host', { nickname: '방장', score: 0, isHost: true });
    await guest.settle();
    hostPeer.send('START_GAME', { questions: QS, mode: 'text' });
    await guest.settle();
    assert.deepEqual(guest.get('activeQuizData'), QS);
    assert.equal(guest.get('currentMode'), 'text');
    assert.equal(guest.visible('multiplayer-lobby'), false);
    assert.equal(guest.$('quiz-wrapper').style.display, 'block');
    assert.deepEqual(guest.calls.filter((c) => c[0] === 'loadQuestion'), [['loadQuestion', 0]]);

    // mode 가 없으면 현재 값을 그대로 둔다
    const g2 = await unitPage({ server, search: `?id=${QUIZ}&room=2469` });
    await g2.settle();
    const h2 = peer(server, '2469', 'usr_host2', { nickname: '방장2', score: 0, isHost: true });
    await g2.settle();
    h2.send('START_GAME', { questions: QS });
    await g2.settle();
    assert.equal(g2.get('currentMode'), 'multiple');
    noUnhandled();
});

test('NEXT_QUESTION 수신: 다음 버튼·원본 링크·영상을 치우고 해당 문제로 이동, 끝이면 결과 화면', async () => {
    const server = new FakeRealtime();
    const guest = await unitPage({ server, search: `?id=${QUIZ}&room=3333` });
    await guest.settle();
    guest.sandbox.activeQuizData = JSON.parse(JSON.stringify(QS));
    const hostPeer = peer(server, '3333', 'usr_host', { nickname: '방장', score: 0, isHost: true });
    await guest.settle();

    guest.$('next-btn').style.display = 'inline-block';
    const link = guest.document.createElement('div'); link.className = 'youtube-link-reveal'; guest.document.body.appendChild(link);
    hostPeer.send('NEXT_QUESTION', { index: 1 });
    await guest.settle();
    assert.equal(guest.$('next-btn').style.display, 'none');
    assert.equal(guest.document.querySelector('.youtube-link-reveal'), null);
    assert.equal(guest.get('currentQuestionIndex'), 1);
    assert.deepEqual(guest.calls.filter((c) => c[0] === 'stopVideo').length, 1);
    assert.deepEqual(guest.calls.filter((c) => c[0] === 'loadQuestion'), [['loadQuestion', 1]]);

    hostPeer.send('NEXT_QUESTION', { index: 2 });          // 문제 수(2)와 같으면 끝
    await guest.settle();
    assert.equal(guest.calls.filter((c) => c[0] === 'showResult').length, 1);
    assert.equal(guest.calls.filter((c) => c[0] === 'loadQuestion').length, 1, '끝에서는 문제를 더 열지 않는다');
});

// ── 답 보내기 · 점수 ──────────────────────────────────────────────────────────────────────
test('multiplayerSendAnswer: 멀티가 아니면 아무것도 보내지 않는다', async () => {
    const page = await unitPage();
    assert.equal(page.get('multiplayerSendAnswer(true)'), true);
    assert.equal(page.server.sent.length, 0);
    assert.equal(page.get('myUser.score'), 0);
});

test('multiplayerSendAnswer: 정답이면 +10점(내 presence 에도 반영), 오답이면 0점, 둘 다 ANSWER 를 보낸다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    const code = await hostRoom(page);
    const watcher = peer(server, code, 'usr_w', { nickname: '관전', score: 0, isHost: false });
    await page.settle();

    page.run('multiplayerSendAnswer(false)');
    assert.equal(page.get('myUser.score'), 0);
    page.run('resetMultiplayerRound()');
    page.run('multiplayerSendAnswer(true)');
    assert.equal(page.get('myUser.score'), 10);
    await page.settle();

    const answers = server.broadcasts('ANSWER').map((m) => m.payload);
    assert.deepEqual(answers.map((a) => [a.isCorrect, a.score]), [[false, 0], [true, 10]]);
    assert.equal(answers[0].userId, page.get('myUser.id'));
    assert.equal(watcher.got.length, 2, '다른 사람도 ANSWER 를 받는다');
    const mine = Object.values(watcher.ch.presenceState()).map((a) => a[0]).find((s) => s.score === 10);
    assert.ok(mine, '내 점수가 presence 에 반영돼 다른 사람에게 보인다');
});

test('이미 누가 맞힌 문제에서는 정답을 눌러도 점수를 주지 않는다(한 문제에 한 명)', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    await hostRoom(page);
    page.run('roundWinnerDetected = true');
    page.run('multiplayerSendAnswer(true)');
    assert.equal(page.get('myUser.score'), 0);
    assert.equal(page.get('answersThisRound.has(myUser.id)'), true, '응답한 것으로는 센다');
});

// ── 상대 답 받기 ──────────────────────────────────────────────────────────────────────────
async function withPlayers(extra = {}) {
    const server = new FakeRealtime();
    const page = await unitPage({ server, nickname: '나', ...extra });
    const code = await hostRoom(page);
    const a = peer(server, code, 'usr_a', { nickname: '영희', score: 0, isHost: false });
    const b = peer(server, code, 'usr_b', { nickname: '철수', score: 0, isHost: false });
    await page.settle();
    return { server, page, code, a, b };
}

test('상대의 ANSWER: 그 사람의 점수를 목록에 반영하고, 응답한 사람으로 센다', async () => {
    const { page, a } = await withPlayers();
    a.send('ANSWER', { userId: 'usr_a', isCorrect: false, score: 20 });
    await page.settle();
    assert.ok(listText(page).some((r) => r.includes('영희') && r.includes('20점')));
    assert.equal(page.get('answersThisRound.has("usr_a")'), true);
    assert.equal(page.get('roundWinnerDetected'), false, '오답은 승자를 만들지 않는다');
});

test('가장 먼저 맞힌 사람 알림: 한 문제에 한 번, 2.5초 뒤 사라진다', async () => {
    const { page, a, b } = await withPlayers();
    a.send('ANSWER', { userId: 'usr_a', isCorrect: true, score: 10 });
    await page.settle();
    const modals = () => page.$('quiz-wrapper').children.filter((c) => /가장 먼저 맞혔습니다/.test(c.textContent));
    assert.equal(modals().length, 1);
    assert.equal(modals()[0].textContent, '가장 먼저 맞혔습니다: 영희!');
    b.send('ANSWER', { userId: 'usr_b', isCorrect: true, score: 10 });
    await page.settle();
    assert.equal(modals().length, 1, '두 번째 정답은 알림을 또 띄우지 않는다');
    page.timers.advance(2500);
    assert.equal(modals().length, 0);
});

test('다른 사람이 먼저 맞히면 내 화면은 정답을 공개하고 영상 타이머를 멈춘다. 내가 맞힌 경우는 그렇지 않다', async () => {
    const { page, a } = await withPlayers();
    const timerId = page.run('playTimer = setTimeout(() => {}, 5000)');
    a.send('ANSWER', { userId: 'usr_a', isCorrect: true, score: 10 });
    await page.settle();
    assert.deepEqual(page.calls.filter((c) => c[0] === 'showAnswerResult'), [['showAnswerResult', null]]);
    assert.equal(page.timers.q.has(timerId), false, 'playTimer 가 취소돼야 한다');

    const me = await withPlayers();
    me.page.run('multiplayerSendAnswer(true)');
    await me.page.settle();
    assert.equal(me.page.calls.filter((c) => c[0] === 'showAnswerResult').length, 0, '내가 맞힌 경우는 quiz.js 가 직접 결과를 보여 준다');
});

test('목록에 없는 사람이 맞히면 "누군가"로 알린다', async () => {
    const { page } = await withPlayers();
    page.run(`handleOpponentAnswer('usr_ghost', true, 10)`);
    assert.ok(page.$('quiz-wrapper').children.some((c) => c.textContent === '가장 먼저 맞혔습니다: 누군가!'));
});

test('받은 승자 닉네임은 화면에 HTML 로 해석되지 않는다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    const code = await hostRoom(page);
    const x = peer(server, code, 'usr_x', { nickname: '<b onmouseover=alert(1)>해커</b>', score: 0, isHost: false });
    await page.settle();
    x.send('ANSWER', { userId: 'usr_x', isCorrect: true, score: 10 });
    await page.settle();
    const modal = page.$('quiz-wrapper').children.find((c) => /가장 먼저/.test(c.textContent));
    assert.ok(modal);
    assert.equal(modal.children.length, 0);
});

// ── 라운드 초기화 · 다음 문제 잠금 ─────────────────────────────────────────────────────────
test('resetMultiplayerRound: 승자 표시와 응답 기록을 지운다', async () => {
    const { page } = await withPlayers();
    page.run(`roundWinnerDetected = true; answersThisRound.add('usr_a')`);
    page.run('resetMultiplayerRound()');
    assert.equal(page.get('roundWinnerDetected'), false);
    assert.equal(page.get('answersThisRound.size'), 0);
});

test('checkAllReadyForNext: 손님은 다음 버튼을 건드리지 않는다', async () => {
    const server = new FakeRealtime();
    const guest = await unitPage({ server, search: `?id=${QUIZ}&room=8888` });
    await guest.settle();
    const before = guest.$('next-btn').innerText;
    guest.run('checkAllReadyForNext()');
    assert.equal(guest.$('next-btn').innerText, before);
    assert.equal(guest.$('next-btn').style.pointerEvents, undefined);
});

test('checkAllReadyForNext(방장): 모두 응답할 때까지 잠그고 (응답수/인원) 을 보여 준다, 다 응답하면 연다', async () => {
    const { page } = await withPlayers();            // 나 + 영희 + 철수 = 3명
    const btn = page.$('next-btn');
    page.run('resetMultiplayerRound()');
    assert.equal(btn.innerText, '모든 플레이어 응답 대기중... (0/3)');
    assert.equal(btn.style.pointerEvents, 'none');
    assert.equal(btn.style.opacity, '0.5');
    assert.ok(btn.classList.contains('disabled'));

    page.run(`answersThisRound.add('a'); answersThisRound.add('b'); checkAllReadyForNext()`);
    assert.equal(btn.innerText, '모든 플레이어 응답 대기중... (2/3)');
    page.run(`answersThisRound.add('c'); checkAllReadyForNext()`);
    assert.equal(btn.innerText, '다음 문제로');
    assert.equal(btn.style.pointerEvents, 'auto');
    assert.equal(btn.style.opacity, '1');
    assert.ok(!btn.classList.contains('disabled'));
});

test('checkAllReadyForNext(방장): 누군가 정답을 맞혔으면 나머지가 안 눌러도 연다', async () => {
    const { page } = await withPlayers();
    page.run(`resetMultiplayerRound(); roundWinnerDetected = true; checkAllReadyForNext()`);
    assert.equal(page.$('next-btn').innerText, '다음 문제로');
});

test('checkAllReadyForNext(방장): 접속자 정보를 아직 못 받았어도 최소 1명으로 계산한다', async () => {
    const page = await unitPage();
    await hostRoom(page);
    page.run('players = {}; resetMultiplayerRound()');
    assert.equal(page.$('next-btn').innerText, '모든 플레이어 응답 대기중... (0/1)');
});

// ── 초대 링크 ─────────────────────────────────────────────────────────────────────────────
test('copyLobbyLink: 현재 주소(room 포함)를 복사하고 알려 준다', async () => {
    const page = await unitPage();
    const code = await hostRoom(page);
    page.run('copyLobbyLink()');
    await page.settle();
    assert.equal(page.clipboard.length, 1);
    assert.match(page.clipboard[0], new RegExp(`room=${code}`));
    assert.deepEqual(page.alerts, ['초대 링크가 복사되었습니다!']);
});

// ── 페이지 계약: multiplayer.js 가 쓰는 요소와 quiz.js 가 부르는 함수 ───────────────────────
test('계약: multiplayer.js 가 찾는 요소 id 는 모두 quiz-play.html 에 있다', () => {
    const js = readFileSync(new URL('../js/multiplayer.js', import.meta.url), 'utf8');
    const html = readFileSync(new URL('../quiz-play.html', import.meta.url), 'utf8');
    const ids = [...new Set([...js.matchAll(/getElementById\('([^']+)'\)/g)].map((m) => m[1]))];
    const dynamic = new Set([]);   // 스크립트가 만드는 요소가 있으면 여기에 적는다
    const missing = ids.filter((id) => !dynamic.has(id) && !new RegExp(`id="${id}"`).test(html));
    assert.deepEqual(missing, []);
});

test('계약: quiz.js 가 multiplayer.js 에 기대는 전역 함수·변수를 모두 제공한다', async () => {
    const page = await unitPage();
    for (const name of ['isMultiplayerActive', 'createMultiplayerRoom', 'multiplayerSendAnswer', 'multiplayerSendNext', 'resetMultiplayerRound', 'startMultiplayerGame', 'manualJoinRoom', 'joinMultiplayerRoom', 'copyLobbyLink', 'checkAllReadyForNext', 'setGameMode']) {
        assert.equal(page.get(`typeof ${name}`), 'function', name);
    }
    for (const name of ['multiplayerEnabled', 'isHost']) assert.notEqual(page.get(`typeof ${name}`), 'undefined', name);
});

// ── 닫힌 방 / 건너뛰기 보조 동작 ───────────────────────────────────────────────────────────
test('방장은 자기 방을 닫힌 방으로 보고 나가지 않는다(leaveClosedRoom 은 손님 전용)', async () => {
    const page = await unitPage();
    await hostRoom(page);
    page.run('leaveClosedRoom()');
    assert.equal(page.get('isHost'), true);
    assert.equal(page.get('isMultiplayerActive()'), true);
    assert.deepEqual(page.alerts, []);
});

test('startMultiplayerGame 은 한 번만 동작하고, 시작 뒤 presence 에 started·참가자 명단을 싣는다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    await hostRoom(page);
    page.sandbox.activeQuizData = JSON.parse(JSON.stringify(QS));
    page.run('startMultiplayerGame(); startMultiplayerGame();');
    await page.settle();
    assert.equal(server.broadcasts('START_GAME').length, 1);
    const me = Object.values(page.channels[0].presenceState()).map((a) => a[0])[0];
    assert.equal(me.started, true);
    assert.deepEqual(me.participants, [page.get('myUser.id')]);
    assert.equal(page.get('myPresence().started'), true);
});

test('게임이 시작되기 전의 presence 에는 started 가 없다', async () => {
    const page = await unitPage();
    await hostRoom(page);
    assert.equal(page.get('myPresence().started'), undefined);
    assert.equal(page.get('myPresence().isHost'), true);
});

test('multiplayerReportVideoError: 게임 시작 전이거나 없는 문제면 아무것도 보내지 않는다', async () => {
    const server = new FakeRealtime();
    const page = await unitPage({ server });
    await hostRoom(page);
    assert.equal(page.get('multiplayerReportVideoError(0)'), false, '시작 전');
    page.sandbox.activeQuizData = JSON.parse(JSON.stringify(QS));
    page.run('startMultiplayerGame()');
    await page.settle();
    assert.equal(page.get('multiplayerReportVideoError(5)'), false, '없는 문제');
    assert.equal(page.get('multiplayerReportVideoError(0)'), true);
    assert.equal(server.broadcasts('VIDEO_ERROR').length, 1);
});
