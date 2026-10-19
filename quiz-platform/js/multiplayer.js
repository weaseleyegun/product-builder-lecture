// multiplayer.js - Handles Supabase Realtime multiplayer logic

var supabaseClient = null;
var myUser = { id: '', nickname: 'Guest' + Math.floor(Math.random() * 9000 + 1000), score: 0 };
var roomCode = '';
var roomChannel = null;
var isHost = false;
var players = {};
var multiplayerEnabled = false;
var answersThisRound = new Set();
// 대기실은 게임 시작 전 준비 단계에서만 쓴다. 시작하는 순간 방은 닫히고, 그때 대기실에 있던 사람만 '참가자'가 된다.
var gameStarted = false;      // 이 브라우저가 게임이 시작됐다는 것을 안다(방장은 시작을 누른 때, 손님은 START_GAME 을 받은 때)
var participants = null;      // 시작 순간의 참가자 id 집합(대기실 단계에서는 null). 인원수·응답 집계·점수는 이 사람들만 대상으로 한다
var skippedIds = new Set();   // 방장이 이미 건너뛰라고 알린 문제(중복 신고 방지)
var roomClosedHandled = false;
var notifiedClosed = new Set();

// 닉네임은 다른 사람 화면에도 그대로 나가므로 길이를 제한하고 제어 문자를 뺀다(화면에 넣을 때는 항상 textContent 로)
var NICK_MAX = 20;
function cleanNick(v) {
    var s = String(v == null ? '' : v), out = '';
    for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        out += (c < 32 || c === 127) ? ' ' : s.charAt(i);   // 제어 문자는 공백으로
    }
    return out.split(/\s+/).join(' ').trim().slice(0, NICK_MAX);
}
// Pre-fill nickname if available
document.addEventListener('DOMContentLoaded', () => {
    var nickInput = document.getElementById('multi-nickname');
    if (nickInput && nickInput.value === '') {
        nickInput.value = myUser.nickname;
    }

    // Check if URL has ?room= parameter
    const urlParams = new URLSearchParams(window.location.search);
    const joinCode = urlParams.get('room');
    if (joinCode) {
        setGameMode('multi');
        document.getElementById('mode-multi').click(); // visual toggle
        roomCode = joinCode;

        // 바로 대기실로 자동 입장
        joinMultiplayerRoom();
    }
});

function setGameMode(mode) {
    if (mode === 'single') {
        document.getElementById('multi-settings').style.display = 'none';

        document.getElementById('mode-single').style.backgroundColor = 'var(--primary-color)';
        document.getElementById('mode-single').style.color = '#fff';
        document.getElementById('mode-single').style.border = '2px solid var(--primary-color)';
        document.getElementById('mode-multi').style.backgroundColor = 'var(--card-bg)';
        document.getElementById('mode-multi').style.color = 'var(--text-color)';
        document.getElementById('mode-multi').style.border = '2px solid var(--primary-color)';
        multiplayerEnabled = false;

        // Restore round buttons if hidden
        document.getElementById('round-buttons').style.display = 'grid';
        var promptEl = document.getElementById('round-prompt');
        if (promptEl) promptEl.style.display = 'block';
    } else {
        document.getElementById('multi-settings').style.display = 'block';

        document.getElementById('mode-multi').style.backgroundColor = 'var(--primary-color)';
        document.getElementById('mode-multi').style.color = '#fff';
        document.getElementById('mode-multi').style.border = '2px solid var(--primary-color)';
        document.getElementById('mode-single').style.backgroundColor = 'var(--card-bg)';
        document.getElementById('mode-single').style.color = 'var(--text-color)';
        document.getElementById('mode-single').style.border = '2px solid var(--primary-color)';
        multiplayerEnabled = true;

        if (!roomCode) {
            document.getElementById('round-buttons').style.display = 'grid';
            var promptEl = document.getElementById('round-prompt');
            if (promptEl) promptEl.innerText = "🏆 방을 먼저 생성할까요? 몇 문제에 도전할지 골라주세요!";
        }
    }
}

window.isMultiplayerActive = function () {
    return multiplayerEnabled && !!roomCode;
};

async function initSupabase() {
    if (supabaseClient) return true;
    try {
        const res = await fetch(API_BASE_URL + '/api/config');
        const config = await res.json();
        // Uses global supabase from CDN
        supabaseClient = supabase.createClient(config.SUPABASE_URL, config.SUPABASE_ANON_KEY);
        myUser.id = 'usr_' + Math.random().toString(36).substr(2, 9);
        myUser.nickname = cleanNick(document.getElementById('multi-nickname').value) || myUser.nickname;
        return true;
    } catch (e) {
        console.error("Failed to init supabase", e);
        alert('멀티플레이 서버에 접속할 수 없습니다.');
        return false;
    }
}

// Host creates room by selecting round length (hijacks selectRound in quiz.js)
window.createMultiplayerRoom = async function (count) {
    // 서버에 접속하지 못했으면 대기실로 넘어가지 않는다(안내는 initSupabase 가 이미 했다) — 라운드 선택 화면에서 다시 시도할 수 있다
    if (!(await initSupabase())) { roomCode = ''; isHost = false; return; }
    isHost = true;
    resetRoomState();
    roomCode = Math.floor(1000 + Math.random() * 9000).toString();

    // Hide standard round UI and show Lobby
    document.getElementById('round-select').style.display = 'none';
    document.getElementById('multiplayer-lobby').style.display = 'block';
    document.getElementById('lobby-room-code').innerText = roomCode;
    document.getElementById('btn-start-multi').style.display = 'block';

    // Formulate a link
    var qId = typeof quizId !== 'undefined' ? quizId : new URLSearchParams(window.location.search).get('id');
    window.history.replaceState({}, '', window.location.pathname + '?id=' + qId + '&room=' + roomCode);

    setupRoomChannel();
};

window.manualJoinRoom = async function () {
    var code = document.getElementById('multi-room-code').value.trim();
    if (!code) {
        alert('방 코드를 입력해주세요!');
        return;
    }
    var qId = typeof quizId !== 'undefined' ? quizId : new URLSearchParams(window.location.search).get('id');
    window.history.replaceState({}, '', window.location.pathname + '?id=' + qId + '&room=' + code);

    roomCode = code;
    await joinMultiplayerRoom();
};

window.joinMultiplayerRoom = async function () {
    if (!(await initSupabase())) { roomCode = ''; isHost = false; return; }
    isHost = false;
    resetRoomState();

    document.getElementById('round-select').style.display = 'none';
    document.getElementById('multiplayer-lobby').style.display = 'block';
    document.getElementById('lobby-room-code').innerText = roomCode;
    document.getElementById('wait-host-msg').style.display = 'block';

    setupRoomChannel();
};

function resetRoomState() {
    gameStarted = false;
    participants = null;
    roomClosedHandled = false;
    skippedIds = new Set();
    notifiedClosed = new Set();
}

// 내 presence(다른 사람에게 보이는 내 상태). 방장은 시작 뒤 started/participants 를 함께 실어 늦게 온 사람이 닫힌 방임을 알 수 있게 한다.
// track() 은 상태를 통째로 바꾸므로, 점수를 갱신할 때도 항상 이 함수로 만든 값을 쓴다.
function myPresence() {
    var st = { nickname: myUser.nickname, score: myUser.score, isHost: isHost };
    if (isHost && gameStarted && participants) { st.started = true; st.participants = Array.from(participants); }
    return st;
}

// 시작 뒤에 들어온(또는 시작 순간 대기실에 없던) 사람의 화면: 대기실에서 나와 처음 화면으로 돌아간다. 방 인원에는 들어가지 않는다.
function leaveClosedRoom() {
    if (roomClosedHandled || isHost) return;
    roomClosedHandled = true;
    var ch = roomChannel;
    roomChannel = null;
    try {
        if (ch) {
            if (supabaseClient && typeof supabaseClient.removeChannel === 'function') supabaseClient.removeChannel(ch);
            else if (typeof ch.unsubscribe === 'function') ch.unsubscribe();
        }
    } catch (e) { /* 이미 끊긴 연결 */ }
    roomCode = '';
    players = {};
    participants = null;
    gameStarted = false;
    document.getElementById('multiplayer-lobby').style.display = 'none';
    document.getElementById('wait-host-msg').style.display = 'none';
    document.getElementById('round-select').style.display = '';
    setGameMode('single');
    var qId = typeof quizId !== 'undefined' ? quizId : new URLSearchParams(window.location.search).get('id');
    window.history.replaceState({}, '', window.location.pathname + '?id=' + qId);
    alert('이미 게임이 시작된 방이라 들어갈 수 없습니다. 방장에게 새 방을 만들어 달라고 부탁해 보세요.');
}

// 방장: 시작 뒤에 들어온 사람에게 방이 닫혔다고 알린다(손님 쪽 확인이 먼저 동작하지만, 이중으로 막는다)
function closeDoorToLateComers() {
    if (!isHost || !gameStarted || !participants || !roomChannel) return;
    for (var id in players) {
        if (participants.has(id) || notifiedClosed.has(id)) continue;
        notifiedClosed.add(id);
        roomChannel.send({ type: 'broadcast', event: 'ROOM_CLOSED', payload: { userId: id } });
    }
}

// 건너뛰기: 모든 참가자가 같은 문제 목록을 유지해야 번호가 어긋나지 않는다
function applySkipQuestion(p) {
    if (!p || typeof activeQuizData === 'undefined') return;
    var q = activeQuizData[p.index];
    if (!q || q.id !== p.id) return;                  // 이미 지나갔거나 다른 문제
    activeQuizData.splice(p.index, 1);
    var nextBtn = document.getElementById('next-btn');
    if (nextBtn) nextBtn.style.display = 'none';
    var lDiv = document.querySelector('.youtube-link-reveal');
    if (lDiv && lDiv.parentNode) lDiv.parentNode.removeChild(lDiv);
    if (activeQuizData.length === 0) {
        document.getElementById('question-title').innerText = '모든 비디오가 재생 불가능합니다.';
        return;
    }
    if (typeof currentQuestionIndex !== 'undefined') currentQuestionIndex = p.index;
    if (typeof loadQuestion === 'function') {
        if (p.index < activeQuizData.length) loadQuestion(p.index);
        else if (typeof showResult === 'function') showResult();
    }
}

function setupRoomChannel() {
    roomChannel = supabaseClient.channel('room:' + roomCode, {
        config: {
            presence: { key: myUser.id },
            broadcast: { self: true }
        }
    });

    roomChannel
        .on('presence', { event: 'sync' }, () => {
            if (!roomChannel) return;
            const newState = roomChannel.presenceState();
            players = {};
            for (const id in newState) {
                players[id] = newState[id][0]; // get the first connection state
            }
            if (!isHost && !gameStarted) {
                // 방장이 이미 시작을 눌렀고 참가자 명단에 내가 없으면 늦게 온 사람이다
                var hostState = null;
                for (const id in players) if (players[id] && players[id].isHost && players[id].started) hostState = players[id];
                if (hostState && !(Array.isArray(hostState.participants) && hostState.participants.indexOf(myUser.id) >= 0)) { leaveClosedRoom(); return; }
            }
            closeDoorToLateComers();
            updatePlayerList();
        })
        .on('broadcast', { event: 'START_GAME' }, payload => {
            // Host sent start signal with questions data
            var info = payload.payload || {};
            if (Array.isArray(info.players)) {
                if (info.players.indexOf(myUser.id) < 0) { leaveClosedRoom(); return; }   // 시작 순간 대기실에 없던 사람
                participants = new Set(info.players);
            }
            gameStarted = true;
            activeQuizData = info.questions;
            if (info.mode && typeof currentMode !== 'undefined') {
                currentMode = info.mode;
            }
            document.getElementById('multiplayer-lobby').style.display = 'none';
            document.getElementById('quiz-wrapper').style.display = 'block';
            if (typeof loadQuestion === 'function') loadQuestion(0); // fixes empty array index start
        })
        .on('broadcast', { event: 'ROOM_CLOSED' }, payload => {
            if (payload.payload && payload.payload.userId === myUser.id && !gameStarted) leaveClosedRoom();
        })
        .on('broadcast', { event: 'NEXT_QUESTION' }, payload => {
            var idx = payload.payload.index;
            var nextBtn = document.getElementById('next-btn');
            if (nextBtn) nextBtn.style.display = 'none';
            var lDiv = document.querySelector('.youtube-link-reveal');
            if (lDiv && lDiv.parentNode) {
                lDiv.parentNode.removeChild(lDiv);
            }
            if (typeof player !== 'undefined' && player && typeof player.stopVideo === 'function') {
                player.stopVideo();
            }
            if (typeof currentQuestionIndex !== 'undefined') currentQuestionIndex = idx;
            if (typeof loadQuestion === 'function') {
                if (idx < activeQuizData.length) loadQuestion(idx);
                else { if (typeof showResult === 'function') showResult(); }
            }
        })
        .on('broadcast', { event: 'ANSWER' }, payload => {
            // Someone answered. Display their result.
            let p = payload.payload;
            handleOpponentAnswer(p.userId, p.isCorrect, p.score);
        })
        .on('broadcast', { event: 'VIDEO_ERROR' }, payload => {
            // 누군가의 영상이 재생되지 않는다 → 방장이 판단해 모두 같은 문제를 건너뛴다(한 명만 목록을 바꾸면 번호가 어긋난다)
            if (!isHost || !gameStarted) return;
            var p = payload.payload || {};
            if (participants && !participants.has(p.userId)) return;
            var q = typeof activeQuizData !== 'undefined' ? activeQuizData[currentQuestionIndex] : null;
            if (!q || q.id !== p.id || p.index !== currentQuestionIndex) return;   // 이미 지난 문제에 대한 늦은 신고
            if (roundWinnerDetected || answersThisRound.size > 0) return;           // 누군가 이미 답했으면 건너뛰지 않는다
            if (skippedIds.has(q.id)) return;
            skippedIds.add(q.id);
            roomChannel.send({ type: 'broadcast', event: 'SKIP_QUESTION', payload: { index: p.index, id: p.id } });
        })
        .on('broadcast', { event: 'SKIP_QUESTION' }, payload => {
            if (gameStarted) applySkipQuestion(payload.payload);
        })
        .subscribe(async (status) => {
            if (status === 'SUBSCRIBED' && roomChannel) {
                await roomChannel.track(myPresence());
            }
        });
}

function updatePlayerList() {
    const list = document.getElementById('player-list');
    list.innerHTML = '';
    let count = 0;
    for (const id in players) {
        count++;
        const p = players[id] || {};
        const li = document.createElement('li');
        li.style.padding = '0.5rem 0';
        li.style.borderBottom = '1px solid rgba(255,255,255,0.1)';

        const icon = document.createElement('span');
        icon.style.fontSize = '1.2rem';
        icon.style.marginRight = '0.5rem';
        icon.textContent = p.isHost ? '👑' : '👤';
        li.appendChild(icon);

        const name = document.createElement('span');
        name.style.fontWeight = '600';
        name.textContent = cleanNick(p.nickname) || '이름 없음';   // 다른 사람이 보낸 값이므로 글자로만 넣는다
        li.appendChild(name);

        if (id === myUser.id) {
            const me = document.createElement('span');
            me.style.color = 'var(--text-muted)';
            me.style.fontSize = '0.8rem';
            me.textContent = ' (나)';
            li.appendChild(me);
        }

        const pts = document.createElement('span');
        pts.style.float = 'right';
        pts.style.color = 'var(--accent)';
        pts.style.fontWeight = '800';
        pts.textContent = (Math.max(0, Math.floor(Number(p.score)) || 0)) + '점';
        li.appendChild(pts);

        list.appendChild(li);
    }
    document.getElementById('player-count').innerText = count;
}

window.copyLobbyLink = function () {
    const url = window.location.href;
    navigator.clipboard.writeText(url).then(() => {
        alert('초대 링크가 복사되었습니다!');
    });
};

window.startMultiplayerGame = function () {
    if (!isHost || !roomChannel || gameStarted) return;
    // 이 순간부터 방은 닫힌다: 지금 대기실에 있는 사람만 참가자이고, 늦게 온 사람은 들어올 수 없다.
    gameStarted = true;
    var ids = Object.keys(players);
    if (ids.indexOf(myUser.id) < 0) ids.push(myUser.id);
    participants = new Set(ids);
    roomChannel.track(myPresence());       // started + participants 를 presence 에 실어 늦게 온 사람이 확인할 수 있게 한다
    // Host already fetched 'activeQuizData' via selectRound -> fetchQuizData -> startQuiz -> hijacked
    roomChannel.send({
        type: 'broadcast',
        event: 'START_GAME',
        payload: {
            questions: activeQuizData,
            mode: typeof currentMode !== 'undefined' ? currentMode : 'multiple',
            players: ids
        }
    });
};

// quiz.js 의 영상 재생 오류를 방에 알린다(멀티에서는 혼자 문제를 지우지 않는다). 알렸으면 true.
window.multiplayerReportVideoError = function (index) {
    if (!multiplayerEnabled || !roomChannel || !gameStarted) return false;
    var q = typeof activeQuizData !== 'undefined' ? activeQuizData[index] : null;
    if (!q) return false;
    roomChannel.send({ type: 'broadcast', event: 'VIDEO_ERROR', payload: { index: index, id: q.id, userId: myUser.id } });
    return true;
};

var roundWinnerDetected = false;

// Integrate with quiz.js: Send answer result over socket
window.multiplayerSendAnswer = function (isCorrect) {
    if (!multiplayerEnabled || !roomChannel) return true;   // 방에 들어가지 못했으면 혼자 푸는 것처럼 진행한다

    if (isCorrect && !roundWinnerDetected) {
        myUser.score += 10;
        // Update presence score
        roomChannel.track(myPresence());
    }

    answersThisRound.add(myUser.id);
    if (typeof checkAllReadyForNext === 'function') checkAllReadyForNext();

    roomChannel.send({
        type: 'broadcast',
        event: 'ANSWER',
        payload: {
            userId: myUser.id,
            isCorrect: isCorrect,
            score: myUser.score
        }
    });

    return true; // proceed with local visuals
};

function handleOpponentAnswer(userId, isCorrect, score) {
    if (participants && !participants.has(userId)) return;   // 시작 뒤에 들어온 사람의 신호는 무시한다
    if (players[userId]) {
        players[userId].score = score;
        updatePlayerList();
    }

    answersThisRound.add(userId);
    if (typeof checkAllReadyForNext === 'function') checkAllReadyForNext();

    if (isCorrect && !roundWinnerDetected) {
        roundWinnerDetected = true;

        // Show winner floating UI
        const name = players[userId] ? (cleanNick(players[userId].nickname) || '누군가') : '누군가';
        const modal = document.createElement('div');
        modal.innerText = `가장 먼저 맞혔습니다: ${name}!`;
        modal.style = "position:absolute; top:20px; left:50%; transform:translateX(-50%); background:var(--accent); color:#fff; padding:10px 20px; border-radius:20px; font-weight:bold; z-index:999; box-shadow:0 10px 20px rgba(0,0,0,0.5);";
        document.getElementById('quiz-wrapper').appendChild(modal);
        setTimeout(() => modal.remove(), 2500);

        // Round is over because someone got it right
        if (userId !== myUser.id) {
            clearTimeout(playTimer);
            showAnswerResult(null); // Force show answer in quiz.js
        }
    }

    // 승자가 정해졌으면 방장의 '다음 문제' 버튼을 연다. (위의 첫 점검은 승자 표시를 하기 전이라, 여기서 한 번 더 계산하지 않으면
    // 정답자가 나와도 나머지가 모두 응답할 때까지 버튼이 잠긴 채 남는다)
    if (typeof checkAllReadyForNext === 'function') checkAllReadyForNext();
}

window.multiplayerSendNext = function (nextIndex) {
    if (!multiplayerEnabled || !roomChannel) return;
    roomChannel.send({
        type: 'broadcast',
        event: 'NEXT_QUESTION',
        payload: { index: nextIndex }
    });
};

window.resetMultiplayerRound = function () {
    roundWinnerDetected = false;
    answersThisRound.clear();
    if (typeof checkAllReadyForNext === 'function') checkAllReadyForNext();
};

// 응답을 기다릴 인원: 게임이 시작된 뒤에는 참가자 중 아직 접속해 있는 사람만(늦게 온 대기자는 세지 않는다)
function activePlayerCount() {
    var ids = Object.keys(players);
    if (participants) ids = ids.filter(function (id) { return participants.has(id); });
    return ids.length;
}

window.checkAllReadyForNext = function () {
    if (!isHost || !multiplayerEnabled) return;
    var nextBtn = document.getElementById('next-btn');
    if (!nextBtn) return;

    var totalPlayers = activePlayerCount() || 1;

    if (answersThisRound.size >= totalPlayers || roundWinnerDetected) {
        nextBtn.classList.remove('disabled');
        nextBtn.style.opacity = '1';
        nextBtn.style.pointerEvents = 'auto';
        nextBtn.innerText = '다음 문제로';
    } else {
        nextBtn.classList.add('disabled');
        nextBtn.style.opacity = '0.5';
        nextBtn.style.pointerEvents = 'none';
        nextBtn.innerText = '모든 플레이어 응답 대기중... (' + answersThisRound.size + '/' + totalPlayers + ')';
    }
};
