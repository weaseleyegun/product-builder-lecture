// config.js - Central configuration for API URLs and constants

const PROD_API_URL = 'https://quiz-platform-worker.rlaehrjs03.workers.dev';
const LOCAL_API_URL = 'http://localhost:8787';

// Automatically switch between production and local API
const API_BASE_URL = window.location.hostname === 'localhost' ? LOCAL_API_URL : PROD_API_URL;

// Quiz card metadata: keyword matching, gradient color, tag, and thumbnail image
const QUIZ_META = [
    { keyword: 'J-POP', gradient: 'linear-gradient(135deg, #FF6B6B, #FF8E53)', tag: 'J-POP', thumbnail: 'images/thumbnails/jpop.png', hashtags: ['일본', '일본노래', '노래', 'j-pop', '제이팝'] },
    { keyword: 'K-POP', gradient: 'linear-gradient(135deg, #AE3EC9, #7048E8)', tag: 'K-POP', thumbnail: 'images/thumbnails/kpop.png', hashtags: ['한국', '한국노래', '노래', '케이팝', 'k-pop'] },
    { keyword: '빌보드', gradient: 'linear-gradient(135deg, #F59F00, #FCC419)', tag: '팝송', thumbnail: 'images/thumbnails/billboard.png', hashtags: ['팝송', '외국노래', '미국노래', '노래', '빌보드'] },
    { keyword: '팝송', gradient: 'linear-gradient(135deg, #F59F00, #FCC419)', tag: '팝송', thumbnail: 'images/thumbnails/billboard.png', hashtags: ['팝송', '외국노래', '노래', '빌보드'] },
    { keyword: '애니', gradient: 'linear-gradient(135deg, #0CA678, #38D9A9)', tag: '애니', thumbnail: 'images/thumbnails/anime.png', hashtags: ['애니', '애니메이션', '만화', '노래', 'ost'] },
    { keyword: 'OST', gradient: 'linear-gradient(135deg, #0CA678, #38D9A9)', tag: '애니', thumbnail: 'images/thumbnails/anime.png', hashtags: ['애니', '애니메이션', '만화', '노래', 'ost'] },
    { keyword: '브금', gradient: 'linear-gradient(135deg, #5C7CFA, #748FFC)', tag: '게임', thumbnail: 'images/thumbnails/game.png', hashtags: ['게임', '브금', 'bgm', '배경음악'] },
    { keyword: 'BGM', gradient: 'linear-gradient(135deg, #5C7CFA, #748FFC)', tag: '게임', thumbnail: 'images/thumbnails/game.png', hashtags: ['게임', '브금', 'bgm', '배경음악'] },
    { keyword: '게임', gradient: 'linear-gradient(135deg, #5C7CFA, #748FFC)', tag: '게임', thumbnail: 'images/thumbnails/game.png', hashtags: ['게임', '브금', 'bgm', '배경음악'] },
    { keyword: '우타이테', gradient: 'linear-gradient(135deg, #FF007F, #7000FF)', tag: '우타이테', thumbnail: 'images/thumbnails/utaite.png', hashtags: ['얼굴없는가수', '우타이테', '유튜브가수', '일본가수', '일본노래', 'j-pop'] }
];

// Worldcup card metadata: keyword matching with thumbnails
var WORLDCUP_META = [
    { keyword: '음식', gradient: 'linear-gradient(135deg, #F59F00, #FCC419)', thumbnail: 'images/thumbnails/wc_food.png', hashtags: ['음식', '먹방', '푸드'] },
    { keyword: '카페', gradient: 'linear-gradient(135deg, #F59F00, #FCC419)', thumbnail: 'images/thumbnails/wc_cafe.png', hashtags: ['카페', '디저트', '음료'] },
    { keyword: '음료', gradient: 'linear-gradient(135deg, #F59F00, #FCC419)', thumbnail: 'images/thumbnails/wc_cafe.png', hashtags: ['카페', '디저트', '음료'] },
    { keyword: '강아지', gradient: 'linear-gradient(135deg, #20C997, #69DB7C)', thumbnail: 'images/thumbnails/wc_dog.png', hashtags: ['강아지', '동물', '반려견', '개'] },
    { keyword: '게임', gradient: 'linear-gradient(135deg, #5C7CFA, #748FFC)', thumbnail: 'images/thumbnails/wc_game.png', hashtags: ['게임', '비디오게임', 'pc게임'] },
    { keyword: '애니', gradient: 'linear-gradient(135deg, #AE3EC9, #F06595)', thumbnail: 'images/thumbnails/wc_anime.png', hashtags: ['애니', '애니메이션', '캐릭터', '만화'] },
    { keyword: '캐릭터', gradient: 'linear-gradient(135deg, #AE3EC9, #F06595)', thumbnail: 'images/thumbnails/wc_anime.png', hashtags: ['애니', '애니메이션', '캐릭터', '만화'] },
];

// Worldcup card gradient colors (fallback)
var WORLDCUP_COLORS = [
    'linear-gradient(135deg, #F59F00, #FCC419)',
    'linear-gradient(135deg, #20C997, #69DB7C)',
    'linear-gradient(135deg, #AE3EC9, #F06595)',
    'linear-gradient(135deg, #5C7CFA, #748FFC)'
];


// ── 플레이 집계 ────────────────────────────────────────────
// 같은 브라우저 세션이 같은 콘텐츠를 하루에 여러 번 열어도 서버가 1회만 집계한다 (POST /api/play-start)
function getPlaySession() {
    try {
        var key = 'qr_session';
        var s = localStorage.getItem(key);
        if (!s) {
            s = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : (Date.now().toString(36) + Math.random().toString(36).slice(2));
            localStorage.setItem(key, s);
        }
        return s;
    } catch (e) {
        // localStorage 사용 불가(시크릿 모드 등): 페이지 로드마다 새 세션으로 취급
        return 'anon-' + Date.now().toString(36) + Math.random().toString(36).slice(2);
    }
}

// 유입 경로 표시: 처음 들어온 URL 의 ?ref= 를 이 브라우저 세션 동안 기억한다 (서버 규칙과 같은 형식만)
var PLAY_REF_RE = /^[a-z0-9_]{2,20}$/;

function getPlayRef() {
    var fromUrl = null;
    try {
        var v = new URLSearchParams(window.location.search).get('ref');
        if (v && PLAY_REF_RE.test(v)) fromUrl = v;
    } catch (e) { /* ignore */ }
    try {
        var saved = sessionStorage.getItem('qr_ref');
        if (saved && PLAY_REF_RE.test(saved)) return saved;
        if (fromUrl) sessionStorage.setItem('qr_ref', fromUrl);
    } catch (e) { /* 저장소 사용 불가: 이번 URL 의 값만 쓴다 */ }
    return fromUrl;
}

// 어느 페이지로 들어오든 처음 들어온 순간에 기억해 둔다 (플레이 시작 전에 다른 페이지로 옮겨 가도 유지)
getPlayRef();

function registerPlay(type, id) {
    if (!id) return;
    try {
        var payload = { type: type, id: id, session: getPlaySession() };
        var ref = getPlayRef();
        if (ref) payload.ref = ref;
        fetch(API_BASE_URL + '/api/play-start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
            keepalive: true
        }).catch(function () { /* 집계 실패는 게임에 영향 없음 */ });
    } catch (e) { /* ignore */ }
}
