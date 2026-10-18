// js/admin.js - Frontend logic for Admin Dashboard and Editor

document.addEventListener('DOMContentLoaded', function () {
    // 0. Security Check: Verify JWT in sessionStorage (real auth)
    const token = sessionStorage.getItem('sb_access_token');
    const userEmail = sessionStorage.getItem('sb_user_email');
    const isEditing = window.location.pathname.includes('admin-edit.html') || document.getElementById('admin-edit-form');
    const isDashboard = window.location.pathname.includes('admin-dashboard.html') || document.getElementById('admin-quiz-list');

    if ((isEditing || isDashboard) && !token) {
        alert('로그인이 필요합니다. 로그인 페이지로 이동합니다.');
        window.location.href = 'admin-login.html';
        return;
    }

    const quizList = document.getElementById('admin-quiz-list');
    const worldcupList = document.getElementById('admin-worldcup-list');
    const tierList = document.getElementById('admin-tier-list');
    const editForm = document.getElementById('admin-edit-form');
    const thumbnailInput = document.getElementById('edit-thumbnail');
    const thumbnailPreview = document.getElementById('thumbnail-preview');

    // 1. Dashboard Logic: Fetch all items
    if (quizList || worldcupList || tierList) {
        fetchAllContent();
    }

    // 1-1. 검수 대기 초안 (관리자 전용)
    if (document.getElementById('draft-list') && userEmail === 'agent@quizrank.com') {
        initDrafts();
    }

    // 1-2. 밸런스 게임 (관리자 전용): 문항·사진을 보고 공개/숨김
    if (document.getElementById('balance-list') && userEmail === 'agent@quizrank.com') {
        initBalance();
    }

    function escHtml(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    // 이미지 문제 미리보기: 카드를 클릭하면 플레이어와 같은 순서(힌트 0 → 1 → 2 → 전체)로 공개 단계가 넘어간다
    function initRevealCards(root) {
        root.querySelectorAll('.reveal-card').forEach(function (card) {
            if (card.dataset.ready) return;
            card.dataset.ready = '1';
            const url = card.dataset.url;
            if (url.indexOf('https://') !== 0) return;
            const hasReveal = typeof Reveal !== 'undefined';
            const cfg = hasReveal ? Reveal.normalize(card.dataset.mode || null, {
                mode: card.dataset.mode || undefined,
                x: card.dataset.x === '' ? undefined : card.dataset.x, y: card.dataset.y === '' ? undefined : card.dataset.y,
                w: card.dataset.w === '' ? undefined : card.dataset.w, h: card.dataset.h === '' ? undefined : card.dataset.h
            }) : null;
            let stage = cfg ? 0 : (hasReveal ? Reveal.FULL : 0);

            card.style.cssText = 'display: inline-block; width: 150px; margin: 4px; vertical-align: top; cursor: pointer; text-align: center;';
            const frame = document.createElement('div');
            frame.style.cssText = 'position: relative; width: 150px; height: 110px; overflow: hidden; border-radius: 8px; background: #222;';
            const img = document.createElement('img');
            img.referrerPolicy = 'no-referrer';
            img.loading = 'lazy';
            img.alt = card.dataset.answer;
            img.style.cssText = 'width: 100%; height: 100%; object-fit: cover; transition: transform 0.3s, filter 0.3s;';
            const canvas = document.createElement('canvas');
            canvas.style.cssText = 'display: none; position: absolute; top: 0; left: 0; width: 100%; height: 100%; object-fit: cover;';
            const mask = document.createElement('div');
            mask.style.cssText = 'position: absolute; background: #000; display: none; pointer-events: none;';
            const cap = document.createElement('div');
            cap.style.cssText = 'font-size: 0.75rem; margin-top: 2px;';
            frame.appendChild(img); frame.appendChild(canvas); frame.appendChild(mask);
            card.appendChild(frame); card.appendChild(cap);

            function apply() {
                const st = hasReveal ? Reveal.styleFor(cfg, stage) : { transform: 'none', transformOrigin: '50% 50%', filter: 'none', mosaicCells: 0, mask: null };
                img.style.transformOrigin = st.transformOrigin; img.style.transform = st.transform; img.style.filter = st.filter;
                if (st.mask) {
                    mask.style.display = 'block';
                    mask.style.left = (st.mask.x - st.mask.w / 2) + '%'; mask.style.top = (st.mask.y - st.mask.h / 2) + '%';
                    mask.style.width = st.mask.w + '%'; mask.style.height = st.mask.h + '%';
                } else { mask.style.display = 'none'; }
                let mosaic = false;
                if (st.mosaicCells > 0 && img.naturalWidth) {
                    const small = document.createElement('canvas');
                    small.width = st.mosaicCells; small.height = Math.max(1, Math.round(st.mosaicCells * img.naturalHeight / img.naturalWidth));
                    small.getContext('2d').drawImage(img, 0, 0, small.width, small.height);
                    canvas.width = 300; canvas.height = Math.max(1, Math.round(300 * img.naturalHeight / img.naturalWidth));
                    const ctx = canvas.getContext('2d'); ctx.imageSmoothingEnabled = false;
                    ctx.drawImage(small, 0, 0, small.width, small.height, 0, 0, canvas.width, canvas.height);
                    mosaic = true;
                }
                canvas.style.display = mosaic ? 'block' : 'none';
                img.style.visibility = mosaic ? 'hidden' : 'visible';
                const label = !cfg ? '일반 이미지' : (stage >= Reveal.FULL ? '전체 공개' : '힌트 ' + stage + '단계');
                cap.textContent = card.dataset.answer + ' · ' + (cfg ? cfg.mode : '') + ' · ' + label;
            }
            img.addEventListener('load', apply);
            img.src = url;
            card.addEventListener('click', function () {
                if (!cfg) { window.open(url, '_blank', 'noopener'); return; }
                stage = stage >= Reveal.FULL ? 0 : stage + 1;
                apply();
            });
            apply();
        });
    }

    // 검수자가 실제로 승인하는 대상을 볼 수 있게 한다: 퀴즈는 YouTube 클립 링크, 월드컵은 후보 이미지(모두 이스케이프)
    function renderSamples(d) {
        const samples = Array.isArray(d.samples) ? d.samples : [];
        if (d.kind === 'quiz') {
            return samples.map(function (smp) {
                const label = escHtml(smp.answer);
                if (!smp.videoId && smp.questionText) {
                    // 텍스트 문제: 질문과 정답을 그대로 보여 준다
                    return '<div style="margin: 0.2rem 0;">❓ ' + escHtml(smp.questionText) + ' → <b>' + label + '</b></div>';
                }
                if (/^[\w-]{11}$/.test(String(smp.videoId || ''))) {
                    const t = parseInt(smp.startTime, 10) || 0;
                    return '<a href="https://www.youtube.com/watch?v=' + escHtml(smp.videoId) + '&t=' + t + 's" target="_blank" rel="noopener noreferrer" style="margin-right: 0.8rem;">▶ ' + label + '</a>';
                }
                if (String(smp.videoId || '').indexOf('https://') === 0) {
                    const rv = smp.reveal && typeof smp.reveal === 'object' ? smp.reveal : {};
                    return '<div class="reveal-card" data-url="' + escHtml(smp.videoId) + '" data-answer="' + label + '" data-mode="' + escHtml(rv.mode || d.revealMode || '') + '" data-x="' + escHtml(rv.x) + '" data-y="' + escHtml(rv.y) + '" data-w="' + escHtml(rv.w) + '" data-h="' + escHtml(rv.h) + '"></div>';
                }
                return '<span style="margin-right: 0.8rem;">' + label + '</span>';
            }).join('');
        }
        var textChips = samples.filter(function (smp) { return !smp.image_url && smp.name; }).map(function (smp) {
            return '<span style="display: inline-block; padding: 4px 10px; margin: 2px; border-radius: 12px; background: rgba(255,255,255,0.1); font-size: 0.85rem;">' + escHtml(smp.name) + '</span>';
        }).join('');
        return textChips + samples.filter(function (smp) { return String(smp.image_url || '').indexOf('https://') === 0; }).map(function (smp) {
            return '<img src="' + escHtml(smp.image_url) + '" title="' + escHtml(smp.name) + '" alt="' + escHtml(smp.name) + '" loading="lazy" referrerpolicy="no-referrer" style="width: 56px; height: 56px; object-fit: cover; border-radius: 8px; margin: 2px;">';
        }).join('');
    }

    async function initDrafts() {
        const section = document.getElementById('draft-section');
        const listEl = document.getElementById('draft-list');
        const countEl = document.getElementById('draft-count');
        section.style.display = 'block';

        async function load() {
            listEl.innerHTML = '<p style="color: var(--text-muted);">초안을 불러오는 중...</p>';
            try {
                const res = await fetch(API_BASE_URL + '/api/admin/drafts', { headers: { Authorization: 'Bearer ' + token } });
                if (res.status === 401) {
                    // 로그인 세션(토큰)은 약 1시간 뒤 만료된다 — 오류 코드 대신 다시 로그인하라고 안내한다
                    sessionStorage.removeItem('sb_access_token');
                    listEl.innerHTML = '<p style="color: #ff6b6b;">로그인 세션이 만료되었습니다. 다시 로그인해 주세요.</p><a href="admin-login.html" class="btn-primary" style="display: inline-block; padding: 0.5rem 1.2rem; margin-top: 0.5rem; text-decoration: none;">다시 로그인</a>';
                    return;
                }
                if (!res.ok) throw new Error('HTTP ' + res.status);
                const drafts = (await res.json()).drafts || [];
                countEl.textContent = '(' + drafts.length + '개)';
                if (drafts.length === 0) {
                    listEl.innerHTML = '<p style="color: var(--text-muted);">검수 대기 중인 초안이 없습니다. 👍</p>';
                    return;
                }
                listEl.innerHTML = drafts.map(function (d) {
                    const kindLabel = d.kind === 'quiz' ? '퀴즈 · ' + d.count + '문제' : '월드컵 · 후보 ' + d.count + '개';
                    const preview = (d.preview || []).map(escHtml).join(' · ');
                    return '<div class="draft-card">' +
                        '<div class="dc-meta">' + escHtml(kindLabel) + ' · ' + escHtml(d.source) + ' · ' + escHtml((d.created_at || '').slice(0, 16).replace('T', ' ')) + '</div>' +
                        '<div class="dc-title">' + escHtml(d.title) + '</div>' +
                        '<div class="dc-desc">' + escHtml((d.description || '').slice(0, 300)) + '</div>' +
                        '<div class="dc-preview"><b>' + (d.kind === 'quiz' ? '정답 미리보기' : '후보 미리보기') + ':</b> ' + preview + '</div>' +
                        '<div class="dc-samples">' + renderSamples(d) + '</div>' +
                        '<div class="dc-actions">' +
                        '<button class="admin-btn" data-act="publish" data-kind="' + escHtml(d.kind) + '" data-id="' + escHtml(d.id) + '">공개</button>' +
                        '<button class="admin-btn ghost" data-act="reject" data-kind="' + escHtml(d.kind) + '" data-id="' + escHtml(d.id) + '">반려</button>' +
                        '</div>' +
                        '</div>';
                }).join('');
                initRevealCards(listEl);
            } catch (e) {
                listEl.innerHTML = '<p style="color: #ff6b6b;">초안을 불러오지 못했습니다: ' + escHtml(e.message) + '</p>';
            }
        }

        listEl.addEventListener('click', async function (ev) {
            const btn = ev.target.closest('button[data-act]');
            if (!btn) return;
            const act = btn.dataset.act, kind = btn.dataset.kind, id = btn.dataset.id;
            let body;
            if (act === 'reject') {
                const reason = prompt('반려 사유를 입력하세요 (200자 이내)');
                if (!reason || !reason.trim()) return;
                body = JSON.stringify({ reason: reason.trim() });
            } else if (!confirm('이 초안을 사이트에 공개할까요?')) {
                return;
            }
            btn.disabled = true;
            try {
                const res = await fetch(API_BASE_URL + '/api/admin/drafts/' + kind + '/' + id + '/' + act, {
                    method: 'POST',
                    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
                    body: body
                });
                if (res.status === 401) { alert('로그인 세션이 만료되었습니다. 다시 로그인해 주세요.'); sessionStorage.removeItem('sb_access_token'); location.href = 'admin-login.html'; return; }
                if (!res.ok) throw new Error((await res.json().catch(function () { return {}; })).error || ('HTTP ' + res.status));
                await load();
            } catch (e) {
                alert('처리 실패: ' + e.message);
                btn.disabled = false;
            }
        });

        load();
    }

    async function initBalance() {
        const section = document.getElementById('balance-section');
        const listEl = document.getElementById('balance-list');
        const countEl = document.getElementById('balance-count');
        section.style.display = 'block';
        const STATUS = { draft: '초안', published: '공개 중', hidden: '숨김' };

        function questionHtml(q, i) {
            const opts = (q.options || []).map(function (o) {
                const img = String(o.image_url || '').indexOf('https://') === 0 ? '<img src="' + escHtml(o.image_url) + '" alt="" loading="lazy">' : '';
                return '<span class="bal-admin-opt">' + img + '<em>' + escHtml(o.label) + (o.cost != null ? ' · ' + escHtml(String(o.cost)) : '') + '</em></span>';
            }).join('');
            return '<div class="bal-admin-q"><div class="bal-admin-prompt">Q' + (i + 1) + '. ' + escHtml(q.prompt) + (q.pick_count > 1 ? ' <small>(' + q.pick_count + '개 선택)</small>' : '') + '</div><div class="bal-admin-opts">' + opts + '</div></div>';
        }

        async function load() {
            listEl.innerHTML = '<p class="admin-muted">불러오는 중...</p>';
            try {
                const res = await fetch(API_BASE_URL + '/api/admin/balance', { headers: { Authorization: 'Bearer ' + token } });
                if (res.status === 401) {
                    sessionStorage.removeItem('sb_access_token');
                    listEl.innerHTML = '<p style="color: #ff6b6b;">로그인 세션이 만료되었습니다. 다시 로그인해 주세요.</p>';
                    return;
                }
                if (!res.ok) throw new Error('HTTP ' + res.status);
                const games = await res.json();
                const pending = games.filter(function (g) { return g.status === 'draft'; }).length;
                countEl.textContent = '(초안 ' + pending + '개 · 전체 ' + games.length + '개)';
                if (!games.length) { listEl.innerHTML = '<p class="admin-muted">아직 밸런스 게임이 없습니다.</p>'; return; }
                listEl.innerHTML = games.map(function (g) {
                    const plays = Number(g.play_count || 0);
                    const actions = (g.status === 'published'
                        ? '<a class="admin-btn ghost" href="balance-play.html?id=' + encodeURIComponent(g.slug || g.id) + '" target="_blank" rel="noopener">보기</a><button class="admin-btn danger" data-act="hide" data-id="' + escHtml(g.id) + '">숨김</button>'
                        : '<button class="admin-btn" data-act="publish" data-id="' + escHtml(g.id) + '">공개</button>');
                    return '<div class="draft-card">' +
                        '<div class="dc-meta"><span class="bal-status ' + escHtml(g.status) + '">' + escHtml(STATUS[g.status] || g.status) + '</span> · ' + (g.kind === 'budget' ? '예산 조합 ' + escHtml(String((g.rules || {}).budget)) + escHtml(String((g.rules || {}).unit || '')) + ' (' + escHtml(String((g.rules || {}).mode === 'max' ? '이하' : '정확히')) + ') · 행 ' : '문항 ') + g.question_count + '개 · ' + (plays ? '▶ ' + plays.toLocaleString() + '회 · ' : '') + escHtml((g.created_at || '').slice(0, 16).replace('T', ' ')) + '</div>' +
                        '<div class="dc-title">' + escHtml(g.title) + '</div>' +
                        '<div class="dc-desc">' + escHtml((g.description || '').slice(0, 300)) + '</div>' +
                        '<details class="bal-admin-details"><summary>문항·사진 ' + g.question_count + '개 보기</summary>' + (g.questions || []).map(questionHtml).join('') + '</details>' +
                        '<div class="dc-actions">' + actions + '</div>' +
                        '</div>';
                }).join('');
            } catch (e) {
                listEl.innerHTML = '<p style="color: #ff6b6b;">불러오지 못했습니다: ' + escHtml(e.message) + '</p>';
            }
        }

        listEl.addEventListener('click', async function (ev) {
            const btn = ev.target.closest('button[data-act]');
            if (!btn) return;
            const act = btn.dataset.act, id = btn.dataset.id;
            let body;
            if (act === 'hide') {
                const reason = prompt('숨김 사유를 입력하세요 (선택, 200자 이내)');
                if (reason === null) return;
                body = JSON.stringify({ reason: reason.trim() });
            } else if (!confirm('이 밸런스 게임을 사이트에 공개할까요?')) {
                return;
            }
            btn.disabled = true;
            try {
                const res = await fetch(API_BASE_URL + '/api/admin/balance/' + id + '/' + act, {
                    method: 'POST',
                    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
                    body: body
                });
                if (res.status === 401) { alert('로그인 세션이 만료되었습니다. 다시 로그인해 주세요.'); sessionStorage.removeItem('sb_access_token'); location.href = 'admin-login.html'; return; }
                if (!res.ok) throw new Error((await res.json().catch(function () { return {}; })).error || ('HTTP ' + res.status));
                await load();
            } catch (e) {
                alert('처리 실패: ' + e.message);
                btn.disabled = false;
            }
        });

        load();
    }

    function parseJwt(token) {
        try {
            var base64Url = token.split('.')[1];
            var base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
            var jsonPayload = decodeURIComponent(window.atob(base64).split('').map(function (c) {
                return '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2);
            }).join(''));
            return JSON.parse(jsonPayload);
        } catch (e) { return null; }
    }

    // ── 탭 · 검색 · 요약 ──
    const counts = { quiz: 0, worldcup: 0, tier: 0 };
    function setCount(kind, n) {
        counts[kind] = n;
        const el = document.getElementById('cnt-' + kind);
        if (el) el.textContent = n;
    }
    function updateStats() {
        const box = document.getElementById('admin-stats');
        if (!box) return;
        box.innerHTML = '<span class="admin-chip"><b>' + counts.quiz + '</b> 공개 퀴즈</span><span class="admin-chip"><b>' + counts.worldcup + '</b> 월드컵</span>';
    }
    (function initTabs() {
        const tabs = document.querySelectorAll('.admin-tabs button');
        const search = document.getElementById('admin-search');
        if (!tabs.length) return;
        function applyFilter() {
            const q = (search && search.value || '').trim().toLowerCase();
            document.querySelectorAll('.admin-list:not([hidden]) .admin-card').forEach(function (c) {
                c.style.display = !q || (c.dataset.title || '').indexOf(q) !== -1 ? '' : 'none';
            });
        }
        tabs.forEach(function (t) {
            t.addEventListener('click', function () {
                tabs.forEach(function (x) { x.classList.toggle('active', x === t); });
                document.querySelectorAll('.admin-list').forEach(function (l) { l.hidden = l.dataset.panel !== t.dataset.tab; });
                applyFilter();
            });
        });
        if (search) search.addEventListener('input', applyFilter);
    })();

    async function fetchAllContent() {
        try {
            const jwtData = parseJwt(token);
            const userId = jwtData ? jwtData.sub : null;
            const isAdmin = userEmail === 'agent@quizrank.com'; // Admin whitelisted email

            if (!isAdmin) {
                // If not admin, change the title
                const header = document.getElementById('admin-title');
                if (header) header.textContent = '🛠️ 나의 콘텐츠 관리';
                const desc = document.getElementById('admin-desc');
                if (desc) desc.textContent = '직접 생성한 퀴즈, 월드컵, 티어 리스트만 수정 및 삭제할 수 있습니다.';
                const navLink = document.querySelector('a.active');
                if (navLink && navLink.textContent.includes('관리 대시보드')) navLink.textContent = '🛠️ 나의 콘텐츠 관리';
            }

            const quizRes = await fetch(API_BASE_URL + '/api/daily-quiz?sort=latest');
            const worldcupRes = await fetch(API_BASE_URL + '/api/worldcups');

            if (quizRes.ok) {
                let quizzes = await quizRes.json();
                if (!isAdmin && userId) quizzes = quizzes.filter(q => q.creator_id === userId);
                renderAdminList(quizList, quizzes, 'quiz');
                setCount('quiz', quizzes.length);
            }

            if (worldcupRes.ok) {
                let allWorldcups = await worldcupRes.json();
                if (!isAdmin && userId) allWorldcups = allWorldcups.filter(w => w.creator_id === userId);

                // Split worldcups vs tier lists by keyword (same logic as app.js)
                const TIER_KEYWORDS = ['티어', '등급', '랜킹', '리스트'];
                const tiers = allWorldcups.filter(function (item) {
                    var t = item.title.toLowerCase();
                    return TIER_KEYWORDS.some(function (kw) { return t.includes(kw); });
                });
                const worldcups = allWorldcups.filter(function (item) {
                    return !tiers.includes(item);
                });

                renderAdminList(worldcupList, worldcups, 'worldcup');
                renderAdminList(tierList, tiers, 'tier');
                setCount('worldcup', worldcups.length);
                setCount('tier', tiers.length);
                const tierTab = document.getElementById('tab-tier');
                if (tierTab && tiers.length > 0) tierTab.hidden = false;
            }
            updateStats();
        } catch (err) {
            console.error('Admin Fetch Error:', err);
        }
    }

    function renderAdminList(container, items, type) {
        if (!container) return;

        // Helper functions for thumbnail logic
        function getQuizMeta(title) {
            if (typeof QUIZ_META === 'undefined') return { thumbnail: '' };
            const match = QUIZ_META.find(m => title && title.includes(m.keyword));
            return match || { thumbnail: '' };
        }

        function getWorldcupMeta(title) {
            if (typeof WORLDCUP_META === 'undefined') return null;
            const match = WORLDCUP_META.find(m => title && title.includes(m.keyword));
            return match || null;
        }

        function extractThumbnail(item) {
            if (item.description && item.description.includes('[THUMBNAIL_URL:')) {
                const match = item.description.match(/\[THUMBNAIL_URL:(.*?)\]/);
                if (match) return match[1].trim();
            }
            return null;
        }

        function cleanDescription(desc) {
            if (!desc) return '';
            return desc.replace(/\[THUMBNAIL_URL:.*?\]/g, '').replace(/\[HASHTAGS:.*?\]/g, '').trim();
        }

        container.innerHTML = items.length === 0 ? '<p class="admin-muted">표시할 항목이 없습니다.</p>' : items.map(item => {
            // Tier type maps to worldcup backend routes (same DB table)
            const apiType = type === 'tier' ? 'worldcup' : type;

            let thumb = item.thumbnail_url || extractThumbnail(item);
            if (!thumb) {
                if (type === 'quiz') {
                    const meta = getQuizMeta(item.title);
                    thumb = meta ? meta.thumbnail : '';
                } else {
                    const meta = getWorldcupMeta(item.title);
                    thumb = meta ? meta.thumbnail : '';
                }
            }
            const thumbHtml = thumb
                ? '<div class="admin-thumb" style="background-image: url(&quot;' + escHtml(thumb) + '&quot;)"></div>'
                : '<div class="admin-thumb admin-thumb-empty">' + (type === 'quiz' ? '🎵' : '🏆') + '</div>';
            const plays = Number(item.play_count || 0);
            const desc = cleanDescription(item.description).replace(/\s+/g, ' ');

            return '<div class="admin-card" data-title="' + escHtml((item.title || '').toLowerCase()) + '">' +
                thumbHtml +
                '<div class="admin-card-body">' +
                    '<div class="admin-card-title">' + escHtml(item.title) + '</div>' +
                    '<div class="admin-card-meta">' + (plays >= 1 ? '▶ ' + plays.toLocaleString() + '회 · ' : '') + escHtml(desc.substring(0, 70)) + (desc.length > 70 ? '…' : '') + '</div>' +
                '</div>' +
                '<div class="admin-card-actions">' +
                    '<a class="admin-btn" href="admin-edit.html?type=' + apiType + '&id=' + encodeURIComponent(item.id) + '">관리</a>' +
                    '<a class="admin-btn ghost" href="' + (apiType === 'quiz' ? 'quiz-play.html' : 'worldcup-play.html') + '?id=' + encodeURIComponent(item.id) + '" target="_blank" rel="noopener">보기</a>' +
                    '<button type="button" class="admin-btn danger" data-del-type="' + apiType + '" data-del-id="' + escHtml(item.id) + '">삭제</button>' +
                '</div>' +
            '</div>';
        }).join('');
        container.querySelectorAll('button[data-del-id]').forEach(function (b) {
            b.addEventListener('click', function () { window.deleteContent(b.dataset.delType, b.dataset.delId, b); });
        });
    }

    // Delete functionality
    window.deleteContent = async function (type, id, btn) {
        if (!confirm('정말로 이 콘텐츠를 삭제하시겠습니까? 관련 데이터가 모두 영구 삭제됩니다.')) return;

        const card = btn.closest('.admin-card');
        btn.disabled = true;
        btn.textContent = '...';

        const token = sessionStorage.getItem('sb_access_token');
        if (!token) {
            alert('세션이 만료되었습니다. 다시 로그인해주세요.');
            location.href = 'admin-login.html';
            return;
        }

        try {
            const res = await fetch(`${API_BASE_URL}/api/admin/${type}/${id}`, {
                method: 'DELETE',
                headers: { 'Authorization': 'Bearer ' + token }
            });

            if (res.ok) {
                card.style.opacity = '0.5';
                card.style.pointerEvents = 'none';
                setTimeout(() => card.remove(), 500);
                const kind = type === 'quiz' ? 'quiz' : (card.closest('[data-panel="tier"]') ? 'tier' : 'worldcup');
                setCount(kind, Math.max(0, counts[kind] - 1));
                updateStats();
            } else {
                const err = await res.json();
                alert('삭제 실패: ' + (err.error || '접권한이 없거나 오류가 발생했습니다.'));
                btn.disabled = false;
                btn.textContent = '삭제';
            }
        } catch (err) {
            alert('서버 오류: ' + err.message);
            btn.disabled = false;
            btn.textContent = '삭제';
        }
    };

    // 2. Editor Logic: Handle edit form
    let hashtags = [];

    if (editForm) {
        const urlParams = new URLSearchParams(window.location.search);
        const type = urlParams.get('type');
        const id = urlParams.get('id');
        const hashtagInput = document.getElementById('hashtag-input');
        const hashtagList = document.getElementById('hashtag-list');
        const dropZone = document.getElementById('thumb-drop-zone');
        const fileInput = document.getElementById('thumb-file-input');

        if (!type || !id) {
            alert("잘못된 접근입니다.");
            location.href = 'admin-dashboard.html';
            return;
        }

        fetchItemDetails(type, id);

        // Hashtag management
        if (hashtagInput) {
            hashtagInput.addEventListener('keydown', function (e) {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    let val = this.value.trim().replace(/#/g, '');
                    if (val && !hashtags.includes(val)) {
                        if (hashtags.length >= 5) {
                            alert('해시태그는 최대 5개까지 등록 가능합니다.');
                            return;
                        }
                        hashtags.push(val);
                        renderHashtags();
                    }
                    this.value = '';
                }
            });
        }

        function renderHashtags() {
            hashtagList.innerHTML = hashtags.map(tag => `
                <span class="hashtag-badge">#${tag} <span class="remove" onclick="removeHashtag('${tag}')">&times;</span></span>
            `).join('');

            const counter = document.getElementById('hashtag-count');
            if (counter) {
                counter.textContent = `${hashtags.length} / 5`;
                counter.style.color = hashtags.length >= 5 ? '#ff4757' : 'var(--text-muted)';
            }
        }

        window.removeHashtag = function (tag) {
            hashtags = hashtags.filter(t => t !== tag);
            renderHashtags();
        };

        // Drag & Drop for Thumbnail
        if (dropZone) {
            dropZone.addEventListener('click', () => fileInput.click());

            fileInput.addEventListener('change', (e) => {
                if (fileInput.files.length) {
                    updateThumbnailPreview(fileInput.files[0]);
                }
            });

            dropZone.addEventListener('dragover', (e) => {
                e.preventDefault();
                dropZone.classList.add('drop-zone--over');
            });

            ['dragleave', 'dragend'].forEach(type => {
                dropZone.addEventListener(type, () => {
                    dropZone.classList.remove('drop-zone--over');
                });
            });

            dropZone.addEventListener('drop', (e) => {
                e.preventDefault();
                if (e.dataTransfer.files.length) {
                    fileInput.files = e.dataTransfer.files;
                    updateThumbnailPreview(e.dataTransfer.files[0]);
                }
                dropZone.classList.remove('drop-zone--over');
            });
        }

        function updateThumbnailPreview(file) {
            const reader = new FileReader();
            reader.readAsDataURL(file);
            reader.onload = () => {
                let thumbElement = dropZone.querySelector('.drop-zone__thumb');
                if (!thumbElement) {
                    thumbElement = document.createElement('div');
                    thumbElement.className = 'drop-zone__thumb';
                    dropZone.appendChild(thumbElement);
                }
                thumbElement.style.backgroundImage = `url('${reader.result}')`;

                // CRITICAL FIX: Update the actual input value so it gets saved to the database
                const thumbInput = document.getElementById('edit-thumbnail');
                if (thumbInput) {
                    thumbInput.value = reader.result;
                    // Trigger input event to ensure any listener knows it changed
                    thumbInput.dispatchEvent(new Event('input'));
                }
            };
        }

        editForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const btn = editForm.querySelector('button[type="submit"]');
            btn.disabled = true;
            btn.textContent = '저장 중...';

            const token = sessionStorage.getItem('sb_access_token');
            if (!token) {
                alert('세션이 만료되었습니다. 다시 로그인해주세요.');
                location.href = 'admin-login.html';
                return;
            }

            let desc = document.getElementById('edit-description').value;
            desc = desc.replace(/\[THUMBNAIL_URL:.*?\]/g, '').replace(/\[HASHTAGS:.*?\]/g, '').trim();

            if (hashtags.length > 0) {
                desc += '\n[HASHTAGS:' + hashtags.join(',') + ']';
            }

            const payload = {
                title: document.getElementById('edit-title').value,
                description: desc,
                thumbnail_url: document.getElementById('edit-thumbnail').value
            };

            try {
                const res = await fetch(`${API_BASE_URL}/api/admin/${type}/${id}`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': 'Bearer ' + token
                    },
                    body: JSON.stringify(payload)
                });

                if (res.ok) {
                    alert('성공적으로 수정되었습니다!');
                    location.href = 'admin-dashboard.html';
                } else {
                    const err = await res.json();
                    alert('수정 실패: ' + (err.error || 'Unknown error'));
                }
            } catch (err) {
                alert('서버 오류: ' + err.message);
            } finally {
                btn.disabled = false;
                btn.textContent = '저장하기';
            }
        });

        // Real-time preview for URL input
        thumbnailInput.addEventListener('input', (e) => {
            const url = e.target.value;
            let thumbElement = dropZone.querySelector('.drop-zone__thumb');
            if (url) {
                if (!thumbElement) {
                    thumbElement = document.createElement('div');
                    thumbElement.className = 'drop-zone__thumb';
                    dropZone.appendChild(thumbElement);
                }
                thumbElement.style.backgroundImage = `url('${url}')`;
            } else if (thumbElement) {
                thumbElement.remove();
            }
        });
    }

    async function fetchItemDetails(type, id) {
        try {
            const endpoint = type === 'quiz' ? `${API_BASE_URL}/api/quiz-play?id=${id}&limit=1` : `${API_BASE_URL}/api/worldcup-play?id=${id}`;
            const res = await fetch(endpoint);
            if (res.ok) {
                const data = await res.json();
                const item = type === 'quiz' ? data.quiz : data.worldcup;

                document.getElementById('edit-title').value = item.title;

                // Extract description and hashtags
                let desc = item.description || '';
                const tagMatch = desc.match(/\[HASHTAGS:(.*?)\]/);
                if (tagMatch) {
                    hashtags = tagMatch[1].split(',').filter(t => t.trim() !== '');
                    desc = desc.replace(tagMatch[0], '').trim();
                    renderHashtags();
                }
                document.getElementById('edit-description').value = desc;

                document.getElementById('edit-thumbnail').value = item.thumbnail_url || '';
                if (item.thumbnail_url) {
                    const dropZone = document.getElementById('thumb-drop-zone');
                    let thumbElement = dropZone.querySelector('.drop-zone__thumb');
                    if (!thumbElement) {
                        thumbElement = document.createElement('div');
                        thumbElement.className = 'drop-zone__thumb';
                        dropZone.appendChild(thumbElement);
                    }
                    thumbElement.style.backgroundImage = `url('${item.thumbnail_url}')`;
                }
            }
        } catch (err) {
            console.error("Fetch detail error:", err);
        }
    }
});
