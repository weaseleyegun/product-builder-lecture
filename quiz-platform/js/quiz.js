// quiz.js - Handle YouTube IFrame API and Quiz game logic

// Read quiz ID from URL
var urlParams = new URLSearchParams(window.location.search);
var rawQuizId = urlParams.get('id');
var quizId = rawQuizId ? rawQuizId : 1;

var allQuizQuestions = []; // All fetched questions
var activeQuizData = []; // Questions for current round
var player;
var currentQuestionIndex = 0;
var score = 0;
var playTimer;
var quizTitle = '';
var currentMode = 'multiple'; // default quiz mode
var correctCount = 0;   // correct answers in current game
var incorrectCount = 0; // incorrect answers in current game

// Returns the title without the artist name (Artist - Title -> Title)
function extractTitle(text) {
    if (!text) return '';
    const clean = text.trim();
    if (clean.includes(' - ')) {
        return clean.split(' - ').slice(1).join(' - ').trim();
    }
    return clean;
}

// Normalize title to ignore case and whitespaces for subjective matching
function normalizeTitle(title) {
    if (!title) return '';
    return title.toLowerCase().replace(/\s+/g, '');
}

// Fetch quiz data from backend API (called on page load)
async function fetchQuizData() {
    try {
        var response = await fetch(API_BASE_URL + '/api/quiz-play?id=' + rawQuizId + '&limit=100');
        if (!response.ok) { var httpErr = new Error('API request failed'); httpErr.status = response.status; throw httpErr; }

        var data = await response.json();
        quizTitle = data.quiz.title || '노래 맞추기 퀴즈';
        quizId = data.quiz.id || quizId;   // 주소가 slug여도 결과 전송에는 실제 id(UUID)를 쓴다
        quizRevealMode = data.quiz.reveal_mode || null;   // 이미지 퀴즈 기본 공개 방식(줌/블러/모자이크/실루엣/가림)
        if (typeof registerPlay === 'function') registerPlay('quiz', data.quiz.id);

        // SEO: Update Meta Tags
        if (typeof updateSEOMeta === 'function') {
            updateSEOMeta(quizTitle, data.quiz.description, data.quiz.thumbnail_url);
        }

        var allAnswers = Array.from(new Set(data.questions.map(function (q) {
            return extractTitle(q.answer);
        }).filter(Boolean)));

        // Map backend data to frontend format
        allQuizQuestions = data.questions.map(function (q, index) {
            var options = q.options;
            if (typeof options === 'string') {
                options = JSON.parse(options);
            }

            // 하드코딩 필터가 아닌, 길이가 1~2자인 영단어(A, B, C, D, Ad 등)가 많이 섞여있는지 검증
            var isBadOption = false;
            if (!Array.isArray(options) || options.length < 2) {
                isBadOption = true;
            } else {
                var badCount = options.filter(function (o) {
                    return /^[A-Za-z]{1,2}$/.test(extractTitle(o.text));
                }).length;
                if (badCount >= 2) isBadOption = true;
            }

            // 올바르지 않은 보기인 경우 현재 퀴즈의 다른 풀에서 정답 포함 동적 보기 생성
            if (isBadOption && q.video_id && q.answer && allAnswers.length > 3) {
                var correctAnswer = extractTitle(q.answer);
                var wrongs = allAnswers.filter(function (a) { return a !== correctAnswer; })
                    .sort(function () { return Math.random() - 0.5; })
                    .slice(0, 3);
                var newOpts = [correctAnswer].concat(wrongs).sort(function () { return Math.random() - 0.5; });
                options = newOpts.map(function (text, i) {
                    return {
                        id: ['A', 'B', 'C', 'D'][i],
                        text: text,
                        isCorrect: text === correctAnswer
                    };
                });
            }

            return {
                id: q.id,
                quizId: quizId,
                title: quizTitle + ' (' + (index + 1) + '번 문제)',
                videoId: q.video_id || null,
                questionText: q.question_text || null,
                explanation: q.explanation || null,
                reveal: q.reveal || null,
                isText: !q.video_id && !!q.question_text,
                isYear: !!q.video_id && /^\d{4}$/.test(String(q.answer || '').trim()),
                startSeconds: q.start_time,
                endSeconds: q.end_time || (q.start_time + 5),
                options: options
            };
        });
        console.log('✅ API에서 퀴즈 데이터 로드 성공:', allQuizQuestions.length, '문제');

        // 영상/이미지 문제가 하나도 없는 퀴즈(텍스트 퀴즈)는 '노래 맞추기' 제목을 쓰지 않는다
        var roundHeading = document.getElementById('round-heading');
        if (roundHeading && allQuizQuestions.length > 0) {
            var isImg = function (q) { return !q.isText && typeof q.videoId === 'string' && q.videoId.indexOf('http') === 0; };
            if (allQuizQuestions.every(function (q) { return q.isText; })) roundHeading.innerText = '📝 퀴즈';
            else if (allQuizQuestions.every(isImg)) roundHeading.innerText = '🖼 사진 퀴즈';
            else roundHeading.innerText = '🎵 노래 맞추기 퀴즈';
        }

        showChallengeBanner();

        // Update round selection screen
        document.getElementById('round-quiz-title').innerText = quizTitle + ' (' + allQuizQuestions.length + '문제 보유)';
        document.getElementById('round-available').innerText = '현재 ' + allQuizQuestions.length + '문제를 사용할 수 있습니다.';

        // Disable round buttons that exceed available questions
        var roundBtns = document.querySelectorAll('.round-btn');
        roundBtns.forEach(function (btn) {
            var count = parseInt(btn.getAttribute('data-count'));
            if (count > allQuizQuestions.length) {
                btn.classList.add('disabled');
                btn.disabled = true;
                btn.title = '문제 수가 부족합니다 (' + allQuizQuestions.length + '문제 보유)';
            }
        });

    } catch (error) {
        console.error('퀴즈 데이터 로드 실패:', error);
        var missing = error && (error.status === 404 || error.status === 400);
        document.getElementById('round-heading').innerText = missing ? '🔍 퀴즈를 찾을 수 없어요' : '⚠️ 퀴즈를 불러오지 못했어요';
        document.getElementById('round-quiz-title').innerText = missing
            ? '주소가 잘못되었거나, 삭제·비공개로 바뀐 퀴즈예요.'
            : '잠시 뒤 다시 시도해 주세요. 문제가 계속되면 다른 퀴즈를 먼저 즐겨 보세요.';
        // 시작할 수 없으니 모드·라운드 버튼을 숨기고 목록으로 가는 길을 보여 준다
        Array.prototype.forEach.call(document.getElementById('round-select').children, function (el) {
            if (el.id !== 'round-heading' && el.id !== 'round-quiz-title') el.style.display = 'none';
        });
        var back = document.createElement('p');
        back.style.cssText = 'margin-top:1.2rem;display:flex;gap:0.6rem;justify-content:center;flex-wrap:wrap;';
        back.innerHTML = '<a class="btn-primary" href="/quiz-list" style="text-decoration:none;">퀴즈 목록 보기</a>' +
            (missing ? '' : '<button class="btn-secondary" type="button" onclick="location.reload()">다시 시도</button>');
        document.getElementById('round-select').appendChild(back);
    }
}

// User selects a round count
function selectRound(count) {
    if (allQuizQuestions.length === 0) {
        alert('퀴즈 데이터가 아직 로드되지 않았습니다.');
        return;
    }

    // currentMode determines if we use multiple or text input

    // Shuffle and slice questions
    var shuffled = allQuizQuestions.slice().sort(function () { return Math.random() - 0.5; });
    activeQuizData = shuffled.slice(0, Math.min(count, shuffled.length));

    if (typeof multiplayerEnabled !== 'undefined' && multiplayerEnabled) {
        if (typeof createMultiplayerRoom === 'function') {
            createMultiplayerRoom(count);
            return; // Wait for room code and lobby to be shown
        }
    }

    // Reset state
    currentQuestionIndex = 0;
    score = 0;
    correctCount = 0;
    incorrectCount = 0;

    // Switch views
    document.getElementById('round-select').style.display = 'none';
    document.getElementById('quiz-wrapper').style.display = 'block';

    // Start quiz
    loadQuestion(0);
}

// Fetch data immediately when the script executes (do not wait for YouTube API)
fetchQuizData();

// YouTube IFrame API callback (just to set a flag or can be left empty if not strictly needed)
window.onYouTubeIframeAPIReady = function () {
    console.log('YouTube API Ready');
};

// ── 이미지 퀴즈 단계별 공개 (줌·블러·모자이크·실루엣·일부 가림) ─────────────────
var quizRevealMode = null;
var revealCfg = null;
var revealStage = 0;           // Reveal.FULL 이면 정답 확인 후 완전 공개
var revealProgress = 0;        // 타임어택 진행도 0~1
var revealStartTs = 0;
var revealTimer = null;
var revealElapsed = 0;         // 정답을 고른 순간까지 걸린 시간(ms)

function ensureRevealFrame(imagePlayer) {
    var frame = document.getElementById('image-frame');
    if (!frame) {
        frame = document.createElement('div');
        frame.id = 'image-frame';
        frame.style.cssText = 'position: relative; overflow: hidden; border-radius: 12px; margin: 0 auto; width: 100%; max-width: 100%; display: none;';
        imagePlayer.parentNode.insertBefore(frame, imagePlayer);
        frame.appendChild(imagePlayer);
        var mask = document.createElement('div');
        mask.id = 'image-mask';
        mask.style.cssText = 'position: absolute; background: #000; display: none; pointer-events: none; border-radius: 6px;';
        frame.appendChild(mask);
        var canvas = document.createElement('canvas');
        canvas.id = 'image-mosaic';
        canvas.style.cssText = 'display: none; width: 100%; max-height: min(520px, 42vh); object-fit: contain; margin: 0 auto;';
        frame.appendChild(canvas);
    }
    return frame;
}

function drawMosaic(canvas, img, cells) {
    var w = img.naturalWidth, h = img.naturalHeight;
    if (!w || !h) return false;
    var cw = 600, ch = Math.max(1, Math.round(600 * h / w));
    canvas.width = cw;
    canvas.height = ch;
    var small = document.createElement('canvas');
    small.width = cells;
    small.height = Math.max(1, Math.round(cells * h / w));
    small.getContext('2d').drawImage(img, 0, 0, small.width, small.height);
    var ctx = canvas.getContext('2d');
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(small, 0, 0, small.width, small.height, 0, 0, cw, ch);
    return true;
}

function applyRevealStage() {
    var img = document.getElementById('image-player');
    var mask = document.getElementById('image-mask');
    var canvas = document.getElementById('image-mosaic');
    if (!img || !mask || !canvas) return;
    var done = revealStage >= Reveal.FULL;
    var st = Reveal.styleAt(revealCfg, done ? 1 : revealProgress);
    img.style.transition = done ? 'transform 0.6s ease, filter 0.6s ease' : 'transform 0.2s linear, filter 0.2s linear';
    img.style.transformOrigin = st.transformOrigin;
    img.style.transform = st.transform;
    img.style.filter = st.filter;
    if (st.mask) {
        mask.style.display = 'block';
        mask.style.left = (st.mask.x - st.mask.w / 2) + '%';
        mask.style.top = (st.mask.y - st.mask.h / 2) + '%';
        mask.style.width = st.mask.w + '%';
        mask.style.height = st.mask.h + '%';
    } else {
        mask.style.display = 'none';
    }
    if (st.mosaicCells > 0) {
        // 모자이크는 그림이 로드된 뒤에만 그릴 수 있다. 그 전에는 원본이 비치지 않도록 숨긴다.
        if (drawMosaic(canvas, img, st.mosaicCells)) { canvas.style.display = 'block'; }
        else { canvas.style.display = 'none'; }
        img.style.display = 'none';
    } else {
        canvas.style.display = 'none';
        if (img.dataset.active === '1') img.style.display = 'block';
    }
}

// ── 타임어택 HUD: 시간이 지날수록 사진이 선명해지고, 지금 맞혔을 때의 점수가 줄어든다 ──
function ensureTimeHud() {
    var hud = document.getElementById('time-hud');
    if (!hud) {
        hud = document.createElement('div');
        hud.id = 'time-hud';
        hud.innerHTML = '<div class="time-hud-row"><span id="time-hud-label">⏱ 지금 맞히면</span><strong id="time-hud-points">+100점</strong></div>' +
            '<div class="time-hud-bar"><i id="time-hud-fill"></i></div>';
        var frame = document.getElementById('image-frame');
        frame.parentNode.insertBefore(hud, frame);
    }
    return hud;
}

function renderTimeHud() {
    var pts = Reveal.timePoints(revealElapsed);
    var fill = document.getElementById('time-hud-fill');
    var pEl = document.getElementById('time-hud-points');
    var hud = document.getElementById('time-hud');
    if (!fill || !pEl) return;
    fill.style.width = (100 - Reveal.progressAt(revealElapsed) * 100) + '%';
    pEl.textContent = '+' + pts + '점';
    if (hud) hud.dataset.low = pts <= 40 ? '1' : '0';
}

function stopRevealTimer() {
    if (revealTimer) { clearInterval(revealTimer); revealTimer = null; }
    if (revealStartTs) revealElapsed = Date.now() - revealStartTs;
}

function startRevealTimer() {
    stopRevealTimer();
    revealStartTs = Date.now();
    revealElapsed = 0;
    revealProgress = 0;
    revealTimer = setInterval(function () {
        revealElapsed = Date.now() - revealStartTs;
        revealProgress = Reveal.progressAt(revealElapsed);
        if (revealStage < Reveal.FULL) applyRevealStage();
        renderTimeHud();
    }, 100);
}

function resetRevealUI() {
    stopRevealTimer();
    revealStartTs = 0;
    revealCfg = null;
    revealStage = 0;
    revealProgress = 0;
    var frame = document.getElementById('image-frame');
    if (frame) {
        frame.style.display = 'none';
        document.getElementById('image-mask').style.display = 'none';
        document.getElementById('image-mosaic').style.display = 'none';
    }
    var img = document.getElementById('image-player');
    if (img) { img.style.transform = 'none'; img.style.filter = 'none'; img.dataset.active = '0'; }
    var hud = document.getElementById('time-hud');
    if (hud) hud.style.display = 'none';
    var oldBtn = document.getElementById('hint-btn');
    if (oldBtn) oldBtn.remove();
}

function setupImageQuestion(imagePlayer, question) {
    imagePlayer.style.display = 'block';
    imagePlayer.dataset.active = '1';
    revealCfg = (typeof Reveal !== 'undefined') ? Reveal.normalize(quizRevealMode, question.reveal) : null;
    revealStage = 0;
    revealProgress = 0;
    var frame = ensureRevealFrame(imagePlayer);
    frame.style.display = 'block';
    var hud = ensureTimeHud();
    imageReady = false;
    imageFailed = false;
    imagePlayer.alt = '퀴즈 사진';
    imagePlayer.onerror = function () {
        if (imageReady) return;
        imageReady = true;
        imageFailed = true;
        stopRevealTimer();
        hud.style.display = 'block';
        hud.dataset.low = '1';
        document.getElementById('time-hud-label').textContent = '⚠️ 사진을 불러오지 못했어요. 이 문제는 점수 없이 넘어가요';
        document.getElementById('time-hud-points').textContent = '';
        setAnswerLock(false);
    };
    if (revealCfg) {
        // 사진이 화면에 보이는 순간부터 시간을 잰다
        imagePlayer.onload = function () {
            if (!imageReady) {
                imageReady = true;
                setAnswerLock(false);
                document.getElementById('time-hud-label').textContent = '⏱ 지금 맞히면';
            }
            if (!revealCfg || revealStage >= Reveal.FULL) return;
            applyRevealStage();
            if (!revealTimer) startRevealTimer();
        };
        imagePlayer.src = question.videoId;
        applyRevealStage();
        hud.style.display = 'block';
        hud.dataset.low = '0';
        document.getElementById('time-hud-label').textContent = '⏳ 사진 불러오는 중…';
        revealElapsed = 0;
        renderTimeHud();
        if (imagePlayer.complete && imagePlayer.naturalWidth) imagePlayer.onload();
    } else {
        imagePlayer.onload = function () {
            if (imageReady) return;
            imageReady = true;
            setAnswerLock(false);
        };
        imagePlayer.src = question.videoId;
        imagePlayer.style.filter = 'none';
        hud.style.display = 'none';
        if (imagePlayer.complete && imagePlayer.naturalWidth) imagePlayer.onload();
    }
}

// 정답을 고른 뒤: 타이머를 멈추고 완전 공개, HUD에 결과 표시
function finishReveal(isCorrect) {
    if (!revealCfg) return;
    stopRevealTimer();
    revealStage = Reveal.FULL;
    applyRevealStage();
    var hud = document.getElementById('time-hud');
    if (hud) {
        hud.dataset.low = '0';
        document.getElementById('time-hud-fill').style.width = '0%';
        document.getElementById('time-hud-label').textContent = isCorrect ? '✅ 정답! ' + (revealElapsed / 1000).toFixed(1) + '초 만에 맞혔어요' : '❌ 아쉬워요';
        document.getElementById('time-hud-points').textContent = isCorrect ? '+' + Reveal.timePoints(revealElapsed) + '점' : '+0점';
    }
}

// 노래 문제: 정답을 고르기 전에는 화면을 가리고 소리만 듣게 한다(영상 제목·썸네일로 정답이 드러나지 않도록). 정답 후 걷어낸다.
function setVideoCover(on) {
    var holder = document.querySelector('.yt-placeholder');
    if (!holder) return;
    var cover = document.getElementById('video-cover');
    if (!cover) {
        cover = document.createElement('div');
        cover.id = 'video-cover';
        cover.style.cssText = 'position:absolute;inset:0;z-index:5;display:none;flex-direction:column;align-items:center;justify-content:center;gap:0.3rem;background:linear-gradient(135deg,#1e1b4b,#4c1d95);color:#fff;text-align:center;padding:1rem;';
        // YouTube 임베드의 실제 음원 데이터는 읽을 수 없으므로, 재생 중일 때만 움직이는 이퀄라이저·펄스 연출을 보여 준다.
        var bars = '';
        for (var i = 0; i < 28; i++) {
            var dur = (0.5 + Math.random() * 0.7).toFixed(2), delay = (Math.random() * -1.2).toFixed(2), peak = (45 + Math.random() * 55).toFixed(0);
            bars += '<i style="animation-duration:' + dur + 's;animation-delay:' + delay + 's;--peak:' + peak + '%"></i>';
        }
        cover.innerHTML = '<div class="vc-icon"><span class="vc-ring"></span><span class="vc-ring r2"></span><span class="vc-note">🎧</span></div>' +
            '<div class="vc-title">소리만 듣고 맞혀 보세요!</div>' +
            '<div class="vc-eq" aria-hidden="true">' + bars + '</div>' +
            '<div class="vc-sub">정답을 고르면 영상이 공개됩니다</div>';
        holder.appendChild(cover);
    }
    cover.style.display = on ? 'flex' : 'none';
    if (on) cover.classList.remove('playing');   // 새 문제는 재생이 시작되면 다시 움직인다
    maskPlayerTitle();
}

// YouTube 플레이어는 iframe 제목에 영상 제목(=정답)을 넣는다. 가림막이 있는 동안에는 화면 읽기 프로그램에도 정답이 드러나지 않게 숨긴다.
function maskPlayerTitle() {
    var frame = (player && typeof player.getIframe === 'function') ? player.getIframe() : document.querySelector('.yt-placeholder iframe');
    if (!frame) return;
    var cover = document.getElementById('video-cover');
    var covered = !!cover && cover.style.display !== 'none';
    if (covered) {
        frame.setAttribute('title', '퀴즈 음악 플레이어');
        frame.setAttribute('aria-hidden', 'true');
        frame.setAttribute('tabindex', '-1');
    } else {
        frame.setAttribute('title', 'YouTube 동영상 플레이어');
        frame.removeAttribute('aria-hidden');
        frame.removeAttribute('tabindex');
    }
}

// 새 문제·결과를 띄울 때, 그 내용이 화면 위로 벗어나 있으면(고정 헤더 아래까지) 끌어올린다. 아래로는 내리지 않는다.
function revealOnScreen(el, always) {
    if (!el || typeof el.getBoundingClientRect !== 'function' || typeof window.scrollTo !== 'function') return;
    try {
        var header = document.querySelector('header.navbar');
        var offset = (header && getComputedStyle(header).position !== 'static' ? header.getBoundingClientRect().height : 0) + 8;
        var top = el.getBoundingClientRect().top;
        if (always || top < offset) window.scrollTo(0, Math.max(0, (window.scrollY || 0) + top - offset));
    } catch (e) { /* 화면 이동 실패는 게임 진행에 영향 없음 */ }
}

// 사진이 화면에 뜨기 전에는 답을 고를 수 없게 한다(타임어택 0초 만점 방지)
var imageReady = true;
var imageFailed = false;
function setAnswerLock(locked) {
    document.querySelectorAll('#options-container .btn-option').forEach(function (b) { b.disabled = locked; });
    var sub = document.getElementById('submit-subjective');
    if (sub) sub.disabled = locked;
}

// 문제 진행 막대
function updateQuestionProgress(index, total) {
    var board = document.querySelector('.score-board');
    if (!board) return;
    var bar = document.getElementById('q-progress');
    if (!bar) {
        bar = document.createElement('div');
        bar.id = 'q-progress';
        bar.innerHTML = '<i></i>';
        board.parentNode.insertBefore(bar, board.nextSibling);
    }
    bar.firstChild.style.width = (total ? (index / total) * 100 : 0) + '%';
}

// 점수가 오를 때 살짝 튀는 효과
function popScore() {
    var el = document.getElementById('score-display');
    if (!el) return;
    el.classList.remove('score-pop');
    void el.offsetWidth;   // 애니메이션 재시작
    el.classList.add('score-pop');
}

// Display a quiz question and set up the YouTube player
function loadQuestion(index) {
    if (typeof resetMultiplayerRound === 'function') resetMultiplayerRound();
    var waitHostText = document.getElementById('wait-multi-next');
    if (waitHostText) waitHostText.style.display = 'none';

    var question = activeQuizData[index];

    // Update UI headers
    document.getElementById('question-counter').innerText = (index + 1) + ' / ' + activeQuizData.length + '번 문제';
    updateQuestionProgress(index, activeQuizData.length);
    document.getElementById('question-title').innerText = question.title;
    document.getElementById('next-btn').style.display = 'none';

    // 문제 유형: 영상(YouTube) / 이미지(http…) / 텍스트(영상 없이 질문 문장 + 해설)
    var isText = !question.videoId;
    var isImage = !isText && question.videoId.startsWith('http');
    var oldExplanation = document.getElementById('answer-explanation');
    if (oldExplanation) oldExplanation.remove();
    var oldFeedback = document.getElementById('mc-feedback');
    if (oldFeedback) oldFeedback.remove();
    imageReady = true;    // 사진 문제면 setupImageQuestion 에서 다시 false 로 바꾼다
    imageFailed = false;
    var ytBox = document.querySelector('.yt-placeholder');
    if (ytBox) ytBox.style.display = isText ? 'none' : '';
    document.getElementById('question-title').innerText = isText
        ? question.questionText
        : (isImage ? (question.questionText || '사진을 보고 누군지 맞혀보세요!') : (question.questionText || '노래의 이 부분을 듣고 제목을 맞혀보세요!'));

    // SECURITY: Hide song title from Chrome Media Hub / Lock screen to prevent spoilers
    if ('mediaSession' in navigator && !isImage && !isText) {
        navigator.mediaSession.metadata = new MediaMetadata({
            title: question.isYear ? '❓ 발매 연도를 맞춰보세요!' : '❓ 노래 제목을 맞춰보세요!',
            artist: 'Quiz-Rank.com',
            album: '힌트를 확인하려면 정답을 선택하세요',
            artwork: [{ src: 'https://quiz-rank.com/og-image.png', sizes: '512x512', type: 'image/png' }]
        });
    }

    // Apply blind mode filter
    var playerDiv = document.getElementById('player');
    var imagePlayer = document.getElementById('image-player');
    var mediaControls = document.querySelector('.media-controls');

    var ytHolder = document.querySelector('.yt-placeholder');
    if (ytHolder) ytHolder.classList.toggle('is-image', isImage);   // 이미지 문제는 16:9 틀에 가두지 않고 사진 크기대로 보여 준다
    if (playerDiv) {
        resetRevealUI();
        if (!imagePlayer) {
            imagePlayer = document.createElement('img');
            imagePlayer.id = 'image-player';
            imagePlayer.style = 'display: none; max-width: 100%; max-height: min(520px, 42vh); border-radius: 12px; margin: 0 auto; object-fit: contain; width: 100%; padding: 0;';
            playerDiv.parentNode.insertBefore(imagePlayer, playerDiv.nextSibling);
        }

        if (isText) {
            playerDiv.style.display = 'none';
            imagePlayer.style.display = 'none';
            if (mediaControls) mediaControls.style.display = 'none';
        } else if (isImage) {
            playerDiv.style.display = 'none';
            imagePlayer.style.display = 'block';
            setupImageQuestion(imagePlayer, question);
            if (mediaControls) mediaControls.style.display = 'none';
        } else {
            playerDiv.style.display = 'block';
            imagePlayer.style.display = 'none';
            if (mediaControls) mediaControls.style.display = 'flex';

            // 영상은 아래 setVideoCover 로 정답 선택 전까지 가린다(소리만 듣고 맞히기). 플레이어 자체는 그대로 재생된다
            playerDiv.style.filter = 'none';
            playerDiv.style.opacity = '1';
            playerDiv.style.pointerEvents = 'auto';
            setVideoCover(true);
        }
        if (isText || isImage) setVideoCover(false);

        var existingLink = document.querySelector('.youtube-link-reveal');
        if (existingLink) existingLink.remove();
    }

    // Render answer options
    var optionsContainer = document.getElementById('options-container');
    optionsContainer.innerHTML = '';

    if (currentMode === 'multiple') {
        optionsContainer.style.display = 'grid';
        question.options.forEach(function (opt, optIdx) {
            var btn = document.createElement('button');
            btn.className = 'btn-option';
            btn.setAttribute('data-key', String(optIdx + 1));
            btn.innerText = isText ? opt.text : extractTitle(opt.text);
            btn.onclick = function () { handleAnswer(btn, opt.isCorrect); };
            optionsContainer.appendChild(btn);
        });
    } else {
        // Text Input subjective mode
        optionsContainer.style.display = 'block';

        var inputHtml = '<div style="display: flex; gap: 1rem; max-width: 500px; margin: 0 auto; flex-direction: column;">';
        inputHtml += '<input type="text" id="subjective-input" placeholder="' + (question.isYear ? '발매 연도(예: 2015)를 입력해 주세요' : '정답을 입력해 주세요 (줄임말·한글 발음도 인정돼요)') + '"' + (question.isYear ? ' inputmode="numeric"' : '') + ' aria-label="정답 입력" style="padding: 1rem; font-size: 1.2rem; border-radius: 12px; border: 2px solid var(--border-color); background: var(--card-bg); color: var(--text-color); outline: none;" autocomplete="off" autocapitalize="off" spellcheck="false">';
        inputHtml += '<button id="submit-subjective" class="btn-primary large" onclick="checkSubjectiveAnswer()">정답 제출</button>';
        inputHtml += '<p id="subjective-feedback" style="display: none; font-size: 1.2rem; font-weight: 800; margin-top: 1rem;"></p>';
        inputHtml += '</div>';
        optionsContainer.innerHTML = inputHtml;

        // 엔터로 제출한다. 한글 입력 중 엔터(조합 확정, isComposing / keyCode 229)는 제출로 보지 않는다.
        var typedInput = document.getElementById('subjective-input');
        typedInput.addEventListener('keydown', function (e) {
            if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return;
            e.preventDefault();
            window.checkSubjectiveAnswer();
        });
        ensurePhoneticDict();
        if (!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches)) typedInput.focus();   // 키보드로 바로 입력(터치 기기는 키보드가 영상을 가리지 않게 자동 포커스하지 않는다)
    }

    // Load or cue YouTube video (텍스트 문제는 재생할 미디어가 없다)
    if (isText || isImage) {   // 텍스트·이미지 문제에는 YouTube 플레이어를 만들거나 불러오지 않는다
        if (player && typeof player.stopVideo === 'function') player.stopVideo();
        clearTimeout(playTimer);
    } else if (!player) {
        player = new YT.Player('player', {
            height: '360',
            width: '640',
            videoId: question.videoId,
            playerVars: {
                'playsinline': 1,
                'controls': 1,
                'disablekb': 1,
                'fs': 0,
                'rel': 0,
                'start': question.startSeconds,
                'end': question.endSeconds,
                'origin': window.location.origin
            },
            events: {
                'onReady': onPlayerReady,
                'onStateChange': onPlayerStateChange,
                'onError': onPlayerError
            }
        });
    } else {
        player.loadVideoById({
            videoId: question.videoId,
            startSeconds: question.startSeconds,
            endSeconds: question.endSeconds
        });
        maskPlayerTitle();
    }

    // 사진이 아직 안 떴으면 답을 고를 수 없게 잠근다
    if (isImage && !imageReady) setAnswerLock(true);

    // 새 문제의 사진·재생 버튼·질문이 화면 위로 벗어나 있으면 끌어올린다(타임어택이 보이지 않는 곳에서 흐르지 않게)
    revealOnScreen(isImage ? (document.getElementById('time-hud') || document.getElementById('image-frame'))
        : (isText ? document.getElementById('question-title') : document.querySelector('.media-controls')));
}

// Handle YouTube player errors (embed blocked, deleted, etc.)
function onPlayerError(event) {
    var errorCode = event.data;
    console.warn('⚠️ YouTube 외부 재생 차단 또는 삭제됨 (코드: ' + errorCode + '). 스킵 처리합니다.');

    // 멀티플레이: 혼자 문제 목록에서 문제를 지우면 다른 사람과 번호가 어긋난다 → 방에 알리고 방장이 판단해 모두 같이 건너뛴다
    if (typeof isMultiplayerActive === 'function' && isMultiplayerActive() && typeof multiplayerReportVideoError === 'function') {
        multiplayerReportVideoError(currentQuestionIndex);
        return;
    }

    // 사용자 화면에 에러를 띄우지 않고, 몰래 현재 문제를 배열에서 삭제한 뒤 다음 문제를 즉시 불러옵니다.
    activeQuizData.splice(currentQuestionIndex, 1);

    if (activeQuizData.length === 0) {
        document.getElementById('question-title').innerText = '모든 비디오가 재생 불가능합니다.';
        return;
    }

    if (currentQuestionIndex < activeQuizData.length) {
        // 이미 렌더링된 컴포넌트들을 다음 문제로 덮어씌움
        loadQuestion(currentQuestionIndex);
    } else {
        showResult();
    }
}

// Auto-play video when ready
function onPlayerReady(event) {
    maskPlayerTitle();
    event.target.playVideo();
}

// Auto-pause when segment ends
function onPlayerStateChange(event) {
    var question = activeQuizData[currentQuestionIndex];
    var vc = document.getElementById('video-cover');
    if (vc) vc.classList.toggle('playing', event.data == YT.PlayerState.PLAYING);
    maskPlayerTitle();   // 새 영상을 불러오면 YouTube 가 제목을 다시 넣는다
    if (event.data == YT.PlayerState.PLAYING) {
        var duration = question.endSeconds - question.startSeconds;
        clearTimeout(playTimer);
        playTimer = setTimeout(function () {
            player.pauseVideo();
            var c2 = document.getElementById('video-cover');
            if (c2) c2.classList.remove('playing');
        }, duration * 1000);
    }
}

// Common logic after user answers (either multiple choice or subjective)
function showAnswerResult(isCorrect) {
    stopRevealTimer();   // 타임어택: 정답을 고른 순간까지 걸린 시간을 고정한다
    if (isCorrect && !imageFailed) {
        score += revealCfg ? Reveal.timePoints(revealElapsed) : 100;
        document.getElementById('score-display').innerText = '점수 ' + score;
        popScore();
    }

    clearTimeout(playTimer);

    // Reveal video or image after answering
    var currentQuestion = activeQuizData[currentQuestionIndex];
    var isText = !currentQuestion.videoId;
    var isImage = !isText && currentQuestion.videoId.startsWith('http');
    var playerDiv = document.getElementById('player');
    var imagePlayer = document.getElementById('image-player');

    if (isImage && imagePlayer) {
        finishReveal(isCorrect);
    } else if (playerDiv && !isText) {
        playerDiv.style.opacity = '1';
        playerDiv.style.filter = 'none';
        playerDiv.style.pointerEvents = 'auto';
        setVideoCover(false);
        // 정답을 고른 뒤 영상을 처음부터 다시 재생해 보여 준다
        if (player && typeof player.seekTo === 'function') {
            player.seekTo(currentQuestion.startSeconds, true);
            player.playVideo();
        }
    }

    // Reveal actual metadata to Media Session after answering
    if ('mediaSession' in navigator && !isImage && !isText) {
        navigator.mediaSession.metadata = new MediaMetadata({
            title: extractTitle(currentQuestion.answer),
            artist: '정답 확인 완료',
            artwork: [{ src: 'https://quiz-rank.com/og-image.png', sizes: '512x512', type: 'image/png' }]
        });
    }

    // Add direct YouTube link below video (only if not image)
    var ytPlaceholder = document.querySelector('.yt-placeholder');
    var existingLink = document.querySelector('.youtube-link-reveal');
    if (!isImage && !isText && !existingLink && ytPlaceholder) {
        var linkDiv = document.createElement('div');
        linkDiv.className = 'youtube-link-reveal';
        linkDiv.innerHTML = '<a href="https://www.youtube.com/watch?v=' + currentQuestion.videoId + '&t=' + currentQuestion.startSeconds + 's" target="_blank" style="color: var(--primary-color); font-weight: bold; text-decoration: underline; margin-top: 0.5rem; font-size: 0.9rem; display: block;">🔗 유튜브 원본 영상 보러가기</a>';
        ytPlaceholder.appendChild(linkDiv);
    }

    // Show next question button
    var nextBtn = document.getElementById('next-btn');

    // 해설: 정답을 고른 뒤에 보여 준다 (textContent 사용 — 서버 데이터를 HTML로 넣지 않는다)
    var prevExplanation = document.getElementById('answer-explanation');
    if (prevExplanation) prevExplanation.remove();
    if (currentQuestion.explanation && nextBtn && nextBtn.parentNode) {
        var explanationBox = document.createElement('div');
        explanationBox.id = 'answer-explanation';
        explanationBox.style.cssText = 'margin: 1.2rem auto 0; max-width: 640px; padding: 1rem 1.2rem; border-left: 4px solid var(--accent, #7950F2); background: rgba(255,255,255,0.06); border-radius: 8px; text-align: left; line-height: 1.7; font-size: 1rem;';
        explanationBox.textContent = '💡 ' + currentQuestion.explanation;
        nextBtn.parentNode.insertBefore(explanationBox, nextBtn);
    }

    if (typeof isMultiplayerActive === 'function' && isMultiplayerActive() && typeof isHost !== 'undefined' && !isHost) {
        nextBtn.style.display = 'none';
        var waitHostText = document.getElementById('wait-multi-next');
        if (!waitHostText) {
            waitHostText = document.createElement('p');
            waitHostText.id = 'wait-multi-next';
            waitHostText.innerText = '방장이 다음 문제를 시작할 때까지 대기해 주세요...';
            waitHostText.style = 'color: var(--accent); font-weight: bold; margin-top: 1rem; text-align: center;';
            nextBtn.parentNode.insertBefore(waitHostText, nextBtn);
        } else {
            waitHostText.style.display = 'block';
        }
    } else {
        nextBtn.style.display = 'inline-block';
        // 정답을 고른 뒤에 화면을 자동으로 내리지 않는다(그림·영상이 잘려 불편하다는 의견). 다음 문제는 버튼이나 Enter·스페이스·→ 키로 넘어간다.

        nextBtn.onclick = function () {
            try {
                if (typeof isMultiplayerActive === 'function' && isMultiplayerActive() && typeof multiplayerSendNext === 'function') {
                    multiplayerSendNext(currentQuestionIndex + 1);
                }

                var lDiv = document.querySelector('.youtube-link-reveal');
                if (lDiv && lDiv.parentNode) {
                    lDiv.parentNode.removeChild(lDiv);
                }
                if (player && typeof player.stopVideo === 'function') {
                    player.stopVideo();
                }

                currentQuestionIndex++;
                if (currentQuestionIndex < activeQuizData.length) {
                    loadQuestion(currentQuestionIndex);
                } else {
                    showResult();
                }
            } catch (err) {
                console.error('다음 문제 이동 중 에러:', err);
                alert('다음 문제 로딩 중 오류가 발생했습니다.');
            }
        };
    }
}

// Handle user answer selection (Multiple Choice)
function handleAnswer(btnElement, isCorrect) {
    var allBtns = document.querySelectorAll('.btn-option');
    allBtns.forEach(function (b) { b.disabled = true; });

    if (isCorrect) {
        btnElement.classList.add('correct');
        correctCount++;
    } else {
        btnElement.classList.add('wrong');
        incorrectCount++;
        var question = activeQuizData[currentQuestionIndex];
        var correctIdx = question.options.findIndex(function (o) { return o.isCorrect; });
        if (correctIdx !== -1) {
            allBtns[correctIdx].classList.add('correct');
        }
    }

    // 색만으로 알리지 않고 글자로도 알린다(화면 읽기 프로그램은 aria-live 로 읽는다)
    var q = activeQuizData[currentQuestionIndex];
    var right = q.options.find(function (o) { return o.isCorrect; });
    var fb = document.getElementById('mc-feedback');
    if (!fb) {
        fb = document.createElement('p');
        fb.id = 'mc-feedback';
        fb.setAttribute('role', 'status');
        fb.setAttribute('aria-live', 'polite');
        var oc = document.getElementById('options-container');
        oc.parentNode.insertBefore(fb, oc.nextSibling);
    }
    fb.className = isCorrect ? 'is-correct' : 'is-wrong';
    fb.textContent = isCorrect ? '✅ 정답입니다!' : '❌ 아쉬워요! 정답: ' + (right ? (q.isText ? right.text : extractTitle(right.text)) : '');

    if (typeof multiplayerSendAnswer === 'function') {
        multiplayerSendAnswer(isCorrect);
    }
    showAnswerResult(isCorrect);
}

// 영어 제목을 한글 발음으로 쓴 입력("링딩동")을 판정하는 데 쓰는 발음 사전(34KB). 주관식 문제가 나올 때 한 번만 불러온다.
function ensurePhoneticDict() {
    if (window.AnswerMatchPhon || document.getElementById('phon-dict')) return;
    var sc = document.createElement('script');
    sc.id = 'phon-dict';
    sc.async = true;
    sc.src = 'js/data/phon-en.js?v=20261018b';
    document.head.appendChild(sc);
}

// Handle Subjective Answer check
window.checkSubjectiveAnswer = function () {
    var inputEl = document.getElementById('subjective-input');
    var btnEl = document.getElementById('submit-subjective');
    if (!inputEl) return;

    var userAnswer = inputEl.value;
    if (!userAnswer.trim()) {
        alert("정답을 입력해주세요!");
        return;
    }

    inputEl.disabled = true;
    if (btnEl) btnEl.disabled = true;

    var question = activeQuizData[currentQuestionIndex];
    var correctOption = question.options.find(function (o) { return o.isCorrect; });
    var correctTitle = question.isText ? correctOption.text : extractTitle(correctOption.text);

    var isCorrect = false;
    var matchKind = null;   // exact | substring | initials | subsequence | alias | number

    if (window.AnswerMatch) {
        // 줄임말(나히아=나의 히어로 아카데미아)·별명·한글 발음(링딩동=Ring Ding Dong)·숫자 단위까지 한곳(js/utils/answer-match.js)에서 판정한다
        // 같은 퀴즈의 다른 정답을 입력했다면 줄임말·부분 일치로 봐주지 않도록, 문제 풀 전체의 정답을 함께 넘긴다
        var answerPool = allQuizQuestions.map(function (qq) {
            var co = (qq.options || []).find(function (o) { return o.isCorrect; });
            return co ? (qq.isText ? co.text : extractTitle(co.text)) : null;
        }).filter(Boolean);
        var verdict = window.AnswerMatch.check(userAnswer, correctTitle, correctOption.aliases || question.aliases, answerPool);
        isCorrect = verdict.ok;
        matchKind = verdict.kind;
    } else {
        // answer-match.js 를 불러오지 못했을 때의 예전 판정(띄어쓰기·대소문자 무시, 괄호 제외, 2글자 이상 부분 일치)
        var normalizedUser = normalizeTitle(userAnswer);
        var normalizedCorrect = normalizeTitle(correctTitle);

        // 연도 정답(예: 2012)은 정확히 일치해야 한다 ('20', '12' 같은 부분 입력이 정답 처리되면 안 된다). '2012년'도 허용.
        var yearAnswer = /^\d{4}$/.test(correctTitle.trim());
        if (yearAnswer) {
            isCorrect = userAnswer.trim().replace(/\s*년$/, '') === correctTitle.trim();
        } else
        // Fuzzy matching logic
        if (normalizedUser === normalizedCorrect) {
            isCorrect = true;
        } else {
            var correctTitleNoParens = correctTitle.replace(/\(.*?\)/g, '').replace(/\[.*?\]/g, '');
            var normCorrectNoParens = normalizeTitle(correctTitleNoParens);
            // If it matches exactly without parens, or if the correct answer contains the user's input (length >= 2)
            if (normCorrectNoParens === normalizedUser ||
                (normalizedUser.length >= 2 && normalizedCorrect.includes(normalizedUser))) {
                isCorrect = true;
            }
        }
    }

    var feedbackEl = document.getElementById('subjective-feedback');
    feedbackEl.style.display = 'block';

    if (isCorrect) {
        // 줄임말·별명으로 맞힌 경우에는 정식 이름을 알려 준다
        var shortForm = matchKind === 'initials' || matchKind === 'subsequence' || matchKind === 'alias' || matchKind === 'substring' || matchKind === 'phonetic';
        feedbackEl.innerText = shortForm ? '✅ 정답입니다! (정식 이름: ' + correctTitle + ')' : '✅ 정답입니다!';
        feedbackEl.style.color = 'var(--accent)';
        correctCount++;
    } else {
        feedbackEl.innerText = '❌ 아쉽습니다! 정답: ' + correctTitle;
        feedbackEl.style.color = 'var(--secondary-color)';
        incorrectCount++;
    }

    if (typeof multiplayerSendAnswer === 'function') {
        multiplayerSendAnswer(isCorrect);
    }
    showAnswerResult(isCorrect);
};

// Show final score result & send stats to backend
function showResult() {
    document.getElementById('quiz-wrapper').style.display = 'none';
    var resultDiv = document.getElementById('quiz-result');
    resultDiv.style.display = 'block';
    revealOnScreen(resultDiv, true);
    document.getElementById('final-score').innerText = score;

    // Show correct/incorrect summary
    var totalAnswered = correctCount + incorrectCount;
    var rateText = totalAnswered > 0
        ? '정답률: ' + Math.round((correctCount / totalAnswered) * 100) + '% (' + correctCount + '/' + totalAnswered + ')'
        : '';
    var rateEl = document.getElementById('result-rate');
    if (rateEl) rateEl.innerText = rateText;
    // 오늘의 퀴즈(?daily=1)를 끝냈으면 연속 참여 일수를 올린다
    if (urlParams.get('daily') === '1' && typeof QRStreak !== 'undefined') {
        var st = QRStreak.complete();
        var dEl = document.getElementById('daily-streak');
        if (!dEl) { dEl = document.createElement('p'); dEl.id = 'daily-streak'; dEl.style.cssText = 'font-size:1.1rem;font-weight:800;margin:0.2rem 0 0.8rem;color:var(--accent);'; document.getElementById('final-score').parentNode.parentNode.insertBefore(dEl, document.getElementById('result-rate')); }
        dEl.textContent = '🔥 오늘의 퀴즈 ' + st.streak + '일 연속 참여 중! 내일 새 퀴즈가 열려요.';
    }
    if (challenge) {
        var vs = document.getElementById('challenge-result');
        if (!vs) { vs = document.createElement('p'); vs.id = 'challenge-result'; vs.style.cssText = 'font-size:1.05rem;font-weight:700;margin:0.2rem 0 0.8rem;'; document.getElementById('final-score').parentNode.parentNode.insertBefore(vs, document.getElementById('result-rate')); }
        vs.textContent = score > challenge.score ? '🎉 친구(' + challenge.score + '점)를 이겼어요!' : score === challenge.score ? '🤝 친구(' + challenge.score + '점)와 무승부예요!' : '😤 친구(' + challenge.score + '점)에게 졌어요. 다시 도전해 볼까요?';
    }
    // 정답률에 맞는 한마디
    if (rateEl && totalAnswered > 0) {
        var rate = correctCount / totalAnswered;
        var msg = rate >= 0.9 ? '🏆 거의 완벽해요! 이 분야 고수시네요.' : rate >= 0.7 ? '👏 훌륭해요! 조금만 더 하면 만점이에요.' : rate >= 0.4 ? '🙂 나쁘지 않아요. 다시 도전해서 기록을 올려 보세요.' : '💪 아직 몸풀기예요. 한 번 더 도전해 볼까요?';
        var msgEl = document.getElementById('result-msg');
        if (!msgEl) { msgEl = document.createElement('p'); msgEl.id = 'result-msg'; msgEl.style.cssText = 'font-size:1.05rem;margin:0.4rem 0 1.4rem;color:var(--text-color);'; rateEl.parentNode.insertBefore(msgEl, rateEl.nextSibling); }
        msgEl.textContent = msg;
    }

    // Send result to backend
    if (quizId && totalAnswered > 0) {
        fetch(API_BASE_URL + '/api/quiz-result', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ quizId: quizId, correctCount: correctCount, incorrectCount: incorrectCount })
        }).catch(function (e) { console.warn('결과 전송 실패:', e); });
    }
}

// 결과 공유: 점수와 문제 수를 주소에 담아 보내면, 친구가 열었을 때 "N점을 이겨 보세요" 도전장이 보인다.
function buildShareData() {
    var total = correctCount + incorrectCount;
    var rate = total > 0 ? Math.round((correctCount / total) * 100) : 0;
    var n = activeQuizData ? activeQuizData.length : total;
    var url = location.origin + '/quiz-play?id=' + encodeURIComponent(rawQuizId || '') + '&c=' + Math.max(0, parseInt(score, 10) || 0) + '&n=' + n;
    var text = '「' + quizTitle + '」 ' + n + '문제에서 ' + score + '점(정답률 ' + rate + '%)! 나를 이길 수 있을까요?';
    return { title: quizTitle, text: text, url: url };
}
function shareMsg(msg) { var f = document.getElementById('share-feedback'); if (f) f.textContent = msg; }
window.shareResult = function () { QRShare.nativeShare(buildShareData(), shareMsg); };
window.copyShareLink = function () { QRShare.copyLink(buildShareData(), shareMsg); };
window.shareToTwitter = function () { QRShare.twitter(buildShareData()); };

// 친구가 보낸 도전장(?c=점수&n=문제 수): 시작 화면에 보여 주고, 결과 화면에서 점수를 비교한다.
var challenge = (function () {
    var c = parseInt(urlParams.get('c'), 10), n = parseInt(urlParams.get('n'), 10);
    if (!isFinite(c) || c < 0 || c > 99999 || !isFinite(n) || n < 1 || n > 500) return null;
    return { score: c, count: n };
})();
function showChallengeBanner() {
    if (!challenge) return;
    var prompt = document.getElementById('round-prompt');
    if (!prompt || document.getElementById('challenge-banner')) return;
    var box = document.createElement('div');
    box.id = 'challenge-banner';
    box.textContent = '🔥 친구가 ' + challenge.count + '문제에서 ' + challenge.score + '점을 받았어요! 이길 수 있을까요?';
    prompt.parentNode.insertBefore(box, prompt);
    document.querySelectorAll('.round-btn').forEach(function (btn) {
        if (parseInt(btn.getAttribute('data-count'), 10) === challenge.count) btn.classList.add('challenge-pick');
    });
}

// Audio controller global functions
window.playAudio = function () {
    if (player && typeof player.playVideo === 'function') {
        player.playVideo();
    }
};

window.pauseAudio = function () {
    if (player && typeof player.pauseVideo === 'function') {
        player.pauseVideo();
    }
};

window.replayAudio = function () {
    if (player && typeof player.seekTo === 'function' && activeQuizData[currentQuestionIndex]) {
        player.seekTo(activeQuizData[currentQuestionIndex].startSeconds, true);
        player.playVideo();
    }
};


// 키보드: 1~4 보기 선택, Enter/스페이스/→ 다음 문제
document.addEventListener('keydown', function (e) {
    var tag = (e.target && e.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.ctrlKey || e.metaKey || e.altKey) return;
    var wrapper = document.getElementById('quiz-wrapper');
    if (!wrapper || wrapper.style.display === 'none') return;
    if (e.key >= '1' && e.key <= '4') {
        var btn = document.querySelector('.btn-option[data-key="' + e.key + '"]');
        if (btn && !btn.disabled) { e.preventDefault(); btn.click(); }
    } else if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowRight') {
        var next = document.getElementById('next-btn');
        if (next && next.style.display !== 'none' && next.style.display !== '') { e.preventDefault(); next.click(); }
    }
});
