// scripts/lib/video_quality.mjs - 검색으로 찾은 영상이 '문제에 쓸 만한 영상'인지 판정한다.
// 팬이 만든 영상·가사/번역 해설 영상·방송 무대 영상·다른 버전은 곡이 맞아도 쓰지 않는다(삭제·비공개 위험, 영상 제목이 정답을 알려 줌).
// 정규식은 모두 String.raw 로 쓴다 — 일반 문자열이나 heredoc 을 거치면 \b 가 백스페이스 문자로 바뀌어 조용히 안 맞는다.
import { normalizeText } from '../../src/quality/constants.js';

const FAN = new RegExp([
    String.raw`fan[\s-]?(made|mv|edit|video)`, String.raw`\bamv\b`, String.raw`\bfmv\b`, '가사', '해석', '발음', '번역', '한글', '자막', '歌詞', '歌词', '中英', '翻譯', '翻译', '韓繁中字', '自製',
    String.raw`\bcover\b`, '리액션', '반응', String.raw`\bsubtitles?\b`, String.raw`\bkaraoke\b`, String.raw`\bnightcore\b`, String.raw`\b8d\b`, String.raw`\bbass boosted\b`,
    String.raw`\blive (at|from|on)\b`, String.raw`\bconcert\b`, 'color coded', 'unofficial', 'vietsub', 'kpopsubs', String.raw`\beng ?sub`, 'sub indo', 'terjemahan', 'lirik',
    'making of', String.raw`sing[\s-]?off`, 'zoom in', 'yg on air', 'on air', '더 시즌즈', '방송', '엠카', '퍼포먼스', '직캠', '무대',
    String.raw`\bremix\b`, String.raw`\bmashup\b`, String.raw`\bslowed\b`, String.raw`\bsped up\b`, String.raw`\breverb\b`,
].join('|'), 'i');
const FAN_CHANNEL = /fan|archive|translat|lyrics?$|번역|가사|해석|翻譯/i;
const OFFICIAL_CH = new RegExp(String.raw`- topic$|vevo|official|records|entertainment|labels?$|smtown|1thek|jyp|\byg\b|hybe|sony|warner|universal|interscope|atlantic|columbia|\brca\b|capitol|republic|island|def jam|\bepic\b|mnet|\bkbs\b|\bmbc\b|\bsbs\b|cj enm|stone music|dingo|킬링보이스|bangtan`, 'i');
const LYRICS = new RegExp(String.raw`\blyrics?\b|싱크가사|lyric video`, 'i');

function isOfficialChannel(entry, artist, alias) {
    const nch = normalizeText(entry.channel || '');
    const na = normalizeText(artist || ''), nal = normalizeText(alias || '');
    return (na.length >= 2 && nch.includes(na)) || (nal.length >= 2 && nch.includes(nal)) || OFFICIAL_CH.test(entry.channel || '');
}

// 반환: -1 거부(팬 영상 등) / 0 사용 가능 / 1 공식 채널로 보임
export function videoQuality(entry, artist, alias) {
    const title = entry.title || '', ch = entry.channel || '';
    if (FAN.test(title) || FAN_CHANNEL.test(ch)) return -1;
    const official = isOfficialChannel(entry, artist, alias);
    // 가사 영상은 아티스트 공식 채널이 올린 것(Official Lyric Video)만 허용
    if (LYRICS.test(title) && !(official && /official/i.test(title + ' ' + ch))) return -1;
    return official ? 1 : 0;
}

// ── 엄격 검사: 부분 문자열로만 맞은 영상(예: 곡명 'Feel Good' ↔ 'Feel Good Music', 다른 버전)을 거른다 ──
const tokens = (s) => ' ' + String(s || '').toLowerCase().normalize('NFKC').replace(/[^\p{L}\p{N}]+/gu, ' ').trim() + ' ';
const CJK = new RegExp(String.raw`[ㄱ-ㆎ가-힣぀-ヿ㐀-鿿]`);
const LATIN_ONLY = (s) => !CJK.test(s);
const VERSION = new RegExp(String.raw`\b(japanese|jap|english|eng|chinese|ballad|acoustic|piano|orchestra|rock|band)[\s.]*(ver|version|edit)\b|일본어|영어|발라드 ?버전|\(jp\)|\(jap`, 'i');

export function strictMatch(entry, artist, title, alias) {
    const vt = tokens(entry.title);
    const st = tokens(title);
    // 곡명: 라틴 문자만이면 낱말 경계로 맞아야 한다(한글·일본어는 조사가 붙으므로 부분 일치 허용)
    if (LATIN_ONLY(title) && !vt.includes(st)) return { ok: false, why: '곡명 경계 불일치' };
    // 다른 버전(일본어 버전·발라드 버전 등)인데 문제의 곡명에는 그런 표시가 없으면 거부
    if (VERSION.test(entry.title || '') && !VERSION.test(title)) return { ok: false, why: '다른 버전' };
    // 가수: 공식 채널(채널명에 가수·소속사)이면 통과, 아니면 영상 제목이나 채널에 가수명이 낱말로 있어야 한다
    if (!isOfficialChannel(entry, artist, alias) && normalizeText(artist).length >= 2) {
        const hit = [artist, alias].filter(Boolean).some((n) => {
            const tn = tokens(n);
            return vt.includes(tn) || tokens(entry.channel).includes(tn) || (!LATIN_ONLY(n) && (vt.includes(tn.trim()) || tokens(entry.channel).includes(tn.trim())));
        });
        if (!hit) return { ok: false, why: '가수 불일치' };
    }
    return { ok: true };
}
