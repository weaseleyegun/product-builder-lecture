// app.js - Main page logic (fetch quiz/worldcup data and render cards)

document.addEventListener('DOMContentLoaded', function () {

    let allQuizzes = [];
    let allWorldcups = [];
    let allTiers = [];

    // Fetch quiz list from API and render cards
    async function fetchDailyQuizzes(sort) {
        var grid = document.getElementById('daily-quiz-grid');
        if (!grid) return;
        var sortParam = sort || 'rank';
        try {
            var response = await fetch(API_BASE_URL + '/api/daily-quiz?sort=' + sortParam);
            if (response.ok) {
                allQuizzes = await response.json();

                // If it's the home page (index.html), show only the first 5 quizzes (already sorted by rank/play_count)
                var isHomePage = window.location.pathname.endsWith('index.html') || window.location.pathname === '/';
                var displayQuizzes = isHomePage ? allQuizzes.slice(0, 4) : allQuizzes;

                renderQuizzes(grid, displayQuizzes, isHomePage);
            } else {
                grid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center;">퀴즈 데이터를 불러오는데 실패했습니다.</p>';
            }
        } catch (error) {
            console.error('Error fetching data from API:', error);
            grid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center;">서버와 연결할 수 없습니다.</p>';
        }
    }

    // 홈 전용: 가장 최근에 공개된 퀴즈 5개 ("새로 나온 퀴즈" 영역) — 플레이 수가 적은 새 콘텐츠도 첫 화면에서 보이게 한다
    async function fetchNewQuizzes() {
        var grid = document.getElementById('new-quiz-grid');
        if (!grid) return;
        try {
            var response = await fetch(API_BASE_URL + '/api/daily-quiz?sort=latest&limit=5');
            if (!response.ok) { grid.innerHTML = ''; return; }
            var latest = (await response.json()).slice(0, 4);
            renderQuizzes(grid, latest, true);
        } catch (error) {
            console.error('Error fetching new quizzes:', error);
            grid.innerHTML = '';
        }
    }

    // Fetch worldcup list from API and render cards
    async function fetchWorldcups(sort) {
        var wcGrid = document.getElementById('worldcup-grid');
        var tierGrid = document.getElementById('tier-grid');
        if (!wcGrid && !tierGrid) return;
        var sortParam = sort || 'rank';
        try {
            var response = await fetch(API_BASE_URL + '/api/worldcups?sort=' + sortParam);
            if (response.ok) {
                let data = await response.json();

                allTiers = data.filter(function (item) {
                    var title = item.title.toLowerCase();
                    return title.includes('티어') || title.includes('등급') || title.includes('랭킹') || title.includes('리스트');
                });

                allWorldcups = data.filter(function (item) {
                    return !allTiers.includes(item);
                });

                var isHomePage = window.location.pathname.endsWith('index.html') || window.location.pathname === '/';

                if (wcGrid) {
                    var displayWorldcups = isHomePage ? allWorldcups.slice(0, 4) : allWorldcups;
                    renderWorldcups(wcGrid, displayWorldcups);
                }

                if (tierGrid) {
                    var displayTiers = isHomePage ? allTiers.slice(0, 4) : allTiers;
                    renderTiers(tierGrid, displayTiers);
                    var tierSection = document.getElementById('tier');
                    if (tierSection && allTiers.length === 0) tierSection.style.display = 'none';   // 티어 리스트가 없으면 빈 섹션을 숨긴다
                }
            } else {
                if (wcGrid) wcGrid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center;">데이터를 불러오는데 실패했습니다.</p>';
                if (tierGrid) tierGrid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center;">데이터를 불러오는데 실패했습니다.</p>';
            }
        } catch (error) {
            console.error('Error fetching worldcup data:', error);
            if (wcGrid) wcGrid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center;">서버와 연결할 수 없습니다.</p>';
        }
    }

    // 밸런스 게임 목록 (홈은 4개, 목록 페이지는 전부). 공개된 세트가 없으면 홈에서는 섹션을 숨긴다.
    async function fetchBalance() {
        var grid = document.getElementById('balance-grid');
        if (!grid) return;
        var section = document.getElementById('balance');
        var isHomePage = window.location.pathname.endsWith('index.html') || window.location.pathname === '/';
        try {
            var response = await fetch(API_BASE_URL + '/api/balance-games');
            if (!response.ok) throw new Error('balance ' + response.status);
            var games = await response.json();
            if (!games.length) {
                if (isHomePage) { if (section) section.style.display = 'none'; }
                else grid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center; color: var(--text-muted);">곧 첫 밸런스 게임이 열려요!</p>';
                return;
            }
            renderBalance(grid, isHomePage ? games.slice(0, 4) : games);
            if (section) section.style.display = '';
        } catch (error) {
            console.error('Error fetching balance games:', error);
            if (isHomePage) { if (section) section.style.display = 'none'; }
            else grid.innerHTML = '<p style="grid-column: 1 / -1; text-align: center;">서버와 연결할 수 없습니다.</p>';
        }
    }

    // Helper functions for metadata and extraction
    function getQuizMeta(title) {
        for (var i = 0; i < QUIZ_META.length; i++) {
            if (title.toUpperCase().includes(QUIZ_META[i].keyword)) return QUIZ_META[i];
        }
        return QUIZ_META[0]; // Default
    }

    function getWorldcupMeta(title) {
        for (var i = 0; i < WORLDCUP_META.length; i++) {
            if (title.includes(WORLDCUP_META[i].keyword)) return WORLDCUP_META[i];
        }
        return null;
    }

    function extractThumbnail(item) {
        if (item.thumbnail_url) return item.thumbnail_url;
        if (item.description && item.description.includes('[THUMB:')) {
            return item.description.match(/\[THUMB:(.*?)\]/)[1];
        }
        return null;
    }

    function esc(v) {
        return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    // 퀴즈 종류 라벨 (제목 키워드로 추정): 노래 / 사진 / 일반
    function quizKind(title) {
        if (/노래|곡|OST|BGM|브금|오프닝|TOP 100|팝송|캐럴|음악|애니 주제가/i.test(title)) return '🎧 노래';
        if (/사진|블러|모자이크|줌|가리기|포스터|캐릭터|얼굴/.test(title)) return '🖼 사진';
        return '📝 퀴즈';
    }

    function isRecent(item) {
        if (item.is_new) return true;
        var t = Date.parse(item.published_at || item.created_at || '');
        return !isNaN(t) && (Date.now() - t) < 7 * 24 * 3600 * 1000;
    }

    // 플레이 수가 적을 때는 숫자를 보여 주지 않는다(0회가 눈에 띄면 오히려 인상이 나쁘다)
    function playsLabel(n) {
        n = n || 0;
        return n >= 10 ? '▶ ' + n.toLocaleString() + '회' : '';
    }

    function cleanDescription(desc) {
        if (!desc) return '';
        return desc.replace(/\[THUMB:.*?\]/g, '').replace(/\[HASHTAGS:.*?\]/g, '').trim();
    }

    // 카드에 보여 줄 한두 줄 소개 (공백 정리 + 110자)
    function cardDesc(desc) {
        var t = cleanDescription(desc).replace(/\s+/g, ' ');
        if (!t) return '';
        var chars = Array.from(t);
        return '<p>' + esc(chars.length > 110 ? chars.slice(0, 110).join('').trimEnd() + '…' : t) + '</p>';
    }

    function extractHashtags(item) {
        if (item.description && item.description.includes('[HASHTAGS:')) {
            return item.description.match(/\[HASHTAGS:(.*?)\]/)[1].split(',');
        }
        const meta = getWorldcupMeta(item.title);
        return meta ? meta.hashtags : [];
    }

    // Render quiz cards into the grid
    function renderQuizzes(grid, items, isHomePage) {
        grid.innerHTML = '';
        items.forEach(function (item) {
            var card = document.createElement('div');
            card.className = 'card quiz-card' + (isHomePage ? ' home-card' : '');
            if (item.is_new) card.classList.add('new');

            // Use slug if available for SEO
            var identifier = item.slug || item.id;
            var playUrl = 'quiz-play.html?id=' + identifier;

            var meta = getQuizMeta(item.title);
            var hashtags = extractHashtags(item);
            var thumb = item.thumbnail_url || extractThumbnail(item) || meta.thumbnail;
            var cleanDesc = cleanDescription(item.description);

            var plays = playsLabel(item.play_count);
            card.innerHTML = `
                <div class="card-image" style="background: url('${esc(thumb)}') center/cover no-repeat;">
                    ${(item.rank && item.rank <= 3) ? '<div class="ranking-badge">' + item.rank + '</div>' : ''}
                    ${item.is_hot ? '<div class="hot-badge">HOT</div>' : (isRecent(item) ? '<div class="new-badge">NEW</div>' : '')}
                    <span class="card-type">${quizKind(item.title)}</span>
                </div>
                <div class="card-content">
                    <h3 class="card-title">${esc(item.title)}</h3>
                    ${cardDesc(item.description)}
                    <div class="card-stats">
                        <span>${plays}</span>
                        ${item.play_count >= 10 ? '<span class="success-rate">정답률 ' + (item.correct_rate || 0).toFixed(0) + '%</span>' : ''}
                    </div>
                </div>
            `;
            card.onclick = function () { location.href = playUrl; };
            grid.appendChild(card);
        });
    }

    // Render worldcup cards into the grid
    function renderWorldcups(grid, worldcups) {
        grid.innerHTML = '';
        worldcups.forEach(function (item, i) {
            var card = document.createElement('div');
            card.className = 'card worldcup-card';

            var identifier = item.slug || item.id;
            var playUrl = 'worldcup-play.html?id=' + identifier;

            var meta = getWorldcupMeta(item.title);
            var thumb = item.thumbnail_url || extractThumbnail(item) || (meta ? meta.thumbnail : null);
            var tags = extractHashtags(item);
            var cleanDesc = cleanDescription(item.description) || '최고의 1위를 선택하세요!';

            var gradient = meta ? meta.gradient : WORLDCUP_COLORS[i % WORLDCUP_COLORS.length];
            var imageStyle = thumb
                ? `background: url('${thumb}') center/cover no-repeat, ${gradient};`
                : `background: ${gradient};`;

            var tagsHtml = '<div class="card-tags">' +
                tags.slice(0, 2).map(tag => '<span class="tag">#' + tag.trim() + '</span>').join('') +
                '</div>';

            card.innerHTML = `
                <div class="card-image" style="${imageStyle}">
                    ${isRecent(item) ? '<div class="new-badge">NEW</div>' : ''}
                    <span class="card-type">🏆 월드컵</span>
                </div>
                <div class="card-content">
                    <h3>${esc(item.title)}</h3>
                    ${cardDesc(item.description)}
                    <div class="card-stats"><span>${playsLabel(item.play_count)}</span></div>
                </div>
            `;
            card.onclick = function () { location.href = playUrl; };
            grid.appendChild(card);
        });
    }

    // 밸런스 게임 카드
    function renderBalance(grid, games) {
        grid.innerHTML = '';
        games.forEach(function (item) {
            var card = document.createElement('div');
            card.className = 'card balance-card';
            var playUrl = 'balance-play.html?id=' + encodeURIComponent(item.slug || item.id);
            var gradient = 'linear-gradient(135deg, #db2777, #7c3aed)';
            var thumb = item.thumbnail_url;
            var imageStyle = thumb
                ? `background: url('${thumb}') center/cover no-repeat, ${gradient};`
                : `background: ${gradient};`;
            card.innerHTML = `
                <div class="card-image" style="${imageStyle}">
                    ${isRecent(item) ? '<div class="new-badge">NEW</div>' : ''}
                    <span class="card-type">⚖️ 밸런스</span>
                </div>
                <div class="card-content">
                    <h3>${esc(item.title)}</h3>
                    ${cardDesc(item.description)}
                    <div class="card-stats"><span>${item.kind === 'budget' ? '예산 조합 · ' + (item.question_count || 0) + '칸' : (item.question_count || 0) + '개 질문'}</span><span>${playsLabel(item.play_count)}</span></div>
                </div>
            `;
            card.onclick = function () { location.href = playUrl; };
            grid.appendChild(card);
        });
    }

    // Render tier lists into the grid
    function renderTiers(grid, tiers) {
        if (!grid) return;
        grid.innerHTML = '';
        tiers.forEach(function (item, i) {
            var card = document.createElement('div');
            card.className = 'card tier-card';

            var identifier = item.slug || item.id;
            var playUrl = 'tier-view.html?id=' + identifier;

            var meta = getWorldcupMeta(item.title);
            var thumb = item.thumbnail_url || extractThumbnail(item) || (meta ? meta.thumbnail : null);

            var gradient = 'linear-gradient(135deg, #7950F2, #AE3EC9)';
            var imageStyle = thumb
                ? `background: url('${thumb}') center/cover no-repeat, ${gradient};`
                : `background: ${gradient};`;

            card.innerHTML = `
                <div class="card-image" style="${imageStyle}"><span class="card-type">🏅 티어</span></div>
                <div class="card-content">
                    <h3>${esc(item.title)}</h3>
                    ${cardDesc(item.description)}
                    <div class="card-stats"><span>${playsLabel(item.play_count)}</span></div>
                </div>
            `;
            card.onclick = function () { location.href = playUrl; };
            grid.appendChild(card);
        });
    }

    // Expose functions for sorting from list pages
    window.sortQuizzes = function (sort) {
        fetchDailyQuizzes(sort);
    };

    window.sortWorldcups = function (sort) {
        fetchWorldcups(sort);
    };

    // Initialize
    // 홈은 인기순 5개 + 새로 나온 퀴즈 5개 + 최신 월드컵. 목록 페이지는 새 콘텐츠가 묻히지 않도록 기본이 최신순이다.
    var path = window.location.pathname;
    var isHome = path.endsWith('index.html') || path === '/';
    var isQuizList = path.indexOf('quiz-list') !== -1;
    var isWorldcupList = path.indexOf('worldcup-list') !== -1;
    if (isQuizList && typeof applySortQuiz === 'function') applySortQuiz('latest'); else fetchDailyQuizzes('rank');
    if (isWorldcupList && typeof applySortWorldcup === 'function') applySortWorldcup('latest'); else fetchWorldcups(isHome ? 'latest' : 'rank');
    fetchNewQuizzes();
    fetchBalance();

    // 홈: 오늘의 퀴즈 카드 (제목, 연속 참여, 완료 표시)
    (async function initDailyCard() {
        var card = document.getElementById('daily-card');
        if (!card) return;
        try {
            var r = await fetch(API_BASE_URL + '/api/daily-pick');
            if (!r.ok) { card.style.display = 'none'; return; }
            var d = await r.json();
            document.getElementById('daily-title').textContent = d.title || '오늘의 퀴즈';
            var st = (typeof QRStreak !== 'undefined') ? QRStreak.status() : { doneToday: false, streak: 0 };
            var chip = document.getElementById('daily-streak-chip');
            if (st.streak > 0) { chip.textContent = '🔥 ' + st.streak + '일 연속'; chip.style.display = ''; }
            if (st.doneToday) {
                document.getElementById('daily-sub').textContent = '오늘 퀴즈를 완료했어요! 내일 새 퀴즈가 열려요.';
                document.getElementById('daily-cta').textContent = '다시 풀기 →';
                card.classList.add('done');
            } else if (st.streak > 0) {
                document.getElementById('daily-sub').textContent = '오늘 참여하면 ' + (st.streak + 1) + '일 연속이 돼요!';
            }
            card.style.display = '';
        } catch (e) { card.style.display = 'none'; }
    })();

    // 글로벌 검색 기능 구현
    var globalSearchInput = document.getElementById('global-search');
    if (globalSearchInput) {
        globalSearchInput.addEventListener('input', function (e) {
            var searchTerm = e.target.value.toLowerCase().trim();
            var isHomePage = window.location.pathname.endsWith('index.html') || window.location.pathname === '/';

            // 1. 퀴즈 필터링
            var quizGrid = document.getElementById('daily-quiz-grid');
            if (quizGrid) {
                var filteredQuizzes = allQuizzes.filter(function (q) {
                    var title = q.title.toLowerCase();
                    var desc = (q.description || "").toLowerCase();
                    return title.includes(searchTerm) || desc.includes(searchTerm);
                });
                // 검색 중일 때는 slice 하지 않고 전체 검색 결과를 보여줌 (홈페이지 포함)
                renderQuizzes(quizGrid, searchTerm ? filteredQuizzes : (isHomePage ? allQuizzes.slice(0, 4) : allQuizzes), isHomePage);
            }

            // 2. 월드컵 필터링
            var wcGrid = document.getElementById('worldcup-grid');
            if (wcGrid) {
                var filteredWcs = allWorldcups.filter(function (w) {
                    var title = w.title.toLowerCase();
                    var desc = (w.description || "").toLowerCase();
                    return title.includes(searchTerm) || desc.includes(searchTerm);
                });
                renderWorldcups(wcGrid, searchTerm ? filteredWcs : (isHomePage ? allWorldcups.slice(0, 4) : allWorldcups));
            }

            // 3. 티어 리스트 필터링
            var tierGrid = document.getElementById('tier-grid');
            if (tierGrid) {
                var filteredTiers = allTiers.filter(function (t) {
                    var title = t.title.toLowerCase();
                    var desc = (t.description || "").toLowerCase();
                    return title.includes(searchTerm) || desc.includes(searchTerm);
                });
                renderTiers(tierGrid, searchTerm ? filteredTiers : (isHomePage ? allTiers.slice(0, 4) : allTiers));
            }
        });
    }

    // Sorting listeners for static elements if any
    var sortLinks = document.querySelectorAll('.filter-links a');
    sortLinks.forEach(function (link) {
        link.addEventListener('click', function (e) {
            e.preventDefault();
            sortLinks.forEach(l => l.classList.remove('active'));
            this.classList.add('active');
            var sort = this.innerText.includes('인기') ? 'rank' : 'latest';
            fetchDailyQuizzes(sort);
            fetchWorldcups(sort);
        });
    });
});
