// scripts/lib/yt_resolve.mjs - YouTube 검색으로 곡의 공식 영상을 찾아 검증하는 공용 함수 (build_song_quizzes.mjs 와 같은 로직).
//  - 제목에 곡명이 있고, 가수명(또는 영문 별칭)이 제목/채널에 있는 영상만 '채택'. 라이브·커버·노래방 등은 제외. 임베드 가능 여부는 oEmbed 로 확인.
import { readFileSync, writeFileSync, existsSync, mkdirSync, renameSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { normalizeText } from '../../src/quality/constants.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
export const CACHE = join(root, 'docs', 'private', 'yt-cache.json');
export const cache = existsSync(CACHE) ? JSON.parse(readFileSync(CACHE, 'utf8')) : {};
// 여러 프로세스가 동시에 검색해도 서로의 결과를 덮어쓰지 않도록, 저장할 때 파일의 최신 내용과 합친다.
export const saveCache = () => {
    mkdirSync(dirname(CACHE), { recursive: true });
    let disk = {};
    try { disk = JSON.parse(readFileSync(CACHE, 'utf8')); } catch { /* 파일이 없거나 쓰는 중이면 현재 메모리만 저장 */ }
    for (const k of Object.keys(disk)) if (!cache[k]) cache[k] = disk[k];
    const tmp = CACHE + '.' + process.pid + '.tmp';
    writeFileSync(tmp, JSON.stringify(cache, null, 1));
    renameSync(tmp, CACHE);
};
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const keyOf = (artist, title) => `${artist} | ${title}`;

// ── YouTube 검색 ───────────────────────────────────────────
export const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';
function walk(node, out) {
    if (!node || typeof node !== 'object') return;
    if (node.videoRenderer && node.videoRenderer.videoId) out.push(node.videoRenderer);
    for (const k of Object.keys(node)) walk(node[k], out);
}
export async function searchYouTube(query) {
    const res = await fetch('https://www.youtube.com/results?search_query=' + encodeURIComponent(query) + '&hl=ko&gl=KR', { headers: { 'user-agent': UA, 'accept-language': 'ko-KR,ko;q=0.9' }, signal: AbortSignal.timeout(20000) });
    if (!res.ok) throw new Error('search ' + res.status);
    const html = await res.text();
    const m = html.match(/var ytInitialData = (\{.*?\});<\/script>/s);
    if (!m) throw new Error('no ytInitialData');
    const vr = []; walk(JSON.parse(m[1]), vr);
    return vr.slice(0, 10).map((v) => {
        const len = (v.lengthText && v.lengthText.simpleText) || '';
        const parts = len.split(':').map(Number);
        const dur = parts.some(Number.isNaN) || !parts.length ? 0 : parts.reduce((a, b) => a * 60 + b, 0);
        return {
            id: v.videoId,
            title: (v.title && v.title.runs ? v.title.runs.map((r) => r.text).join('') : '') || '',
            channel: (v.ownerText && v.ownerText.runs && v.ownerText.runs[0].text) || '',
            dur,
        };
    });
}

// ── 후보 채점 ──────────────────────────────────────────────
const BAD = /\b(live|cover|reaction|karaoke|instrumental|8d|slowed|sped|speed up|remix|mashup|shorts|nightcore|tutorial|dance practice|fancam|1 hour|10 hours|reverb|piano|guitar|acoustic|ost compilation|playlist|medley|full album)\b|라이브|커버|리액션|노래방|반주|inst\.|슬로우|안무|직캠|연습|플레이리스트|메들리|모음|1시간|\bmr\b|앨범 전곡|무대|콘서트|fancam|stage|performance|직관|reaction/i;
function score(c, artist, title, alias) {
    const t = normalizeText(c.title), ch = normalizeText(c.channel);
    const nt = normalizeText(title), na = normalizeText(artist);
    const titleOk = nt.length >= 2 && t.includes(nt);
    const nal = alias ? normalizeText(alias) : '';
    const artistOk = na.length < 2 ? true : (t.includes(na) || ch.includes(na) || (nal.length >= 2 && (t.includes(nal) || ch.includes(nal))));
    let s = 0;
    if (titleOk) s += 3;
    if (artistOk) s += 2;
    if (/official|m\/v|\bmv\b|뮤직비디오|audio|topic|vevo/i.test(c.title + ' ' + c.channel)) s += 1;
    if (BAD.test(c.title)) s -= 6;
    if (c.dur < 100 || c.dur > 420) s -= 6;
    return { s, titleOk, artistOk };
}
export function pick(cands, artist, title, alias) {
    let best = null;
    for (const c of cands) {
        const r = score(c, artist, title, alias);
        if (!r.titleOk || r.s < 3) continue;
        if (!best || r.s > best.s) best = { ...c, ...r };
    }
    return best;
}

export async function oembedOk(id) {
    try {
        const r = await fetch('https://www.youtube.com/oembed?format=json&url=' + encodeURIComponent('https://www.youtube.com/watch?v=' + id), { headers: { 'user-agent': UA }, signal: AbortSignal.timeout(15000) });
        return r.status === 200;
    } catch { return false; }
}


// 한 곡을 찾아 캐시에 저장한다. alias(영문 가수명)가 있으면 검색어와 가수명 확인에 함께 쓴다.
// matchTitle: 문제에는 title(예: 로마자 표기)을 쓰지만 영상 제목에는 다른 표기(예: 일본어 원제)로 올라와 있을 때 검색·확인에 쓰는 제목.
export async function resolveSong(artist, title, alias, matchTitle) {
    const k = keyOf(artist, title);
    if (cache[k]) return cache[k];
    const a = alias || artist;
    const mt = matchTitle || title;
    let cands = await searchYouTube(`${a} ${mt} official MV`);
    let best = pick(cands, artist, mt, alias);
    if (!best || !best.artistOk) {
        await sleep(250);
        const more = await searchYouTube(`${a} ${mt}`);
        cands = cands.concat(more.filter((m) => !cands.find((c) => c.id === m.id)));
        best = pick(cands, artist, mt, alias);
    }
    if (best && !(await oembedOk(best.id))) best = null;
    cache[k] = best ? { id: best.id, title: best.title, channel: best.channel, dur: best.dur, weak: !best.artistOk } : { id: null };
    return cache[k];
}

export { videoQuality } from './video_quality.mjs';
