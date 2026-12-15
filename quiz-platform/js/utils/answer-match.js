// answer-match.js - 주관식(직접 입력) 정답 판정. 브라우저에서는 window.AnswerMatch, Node 테스트에서는 module.exports 로 쓴다.
//
// 인정하는 입력 (정답 "나의 히어로 아카데미아" 기준):
//   exact       띄어쓰기·대소문자·기호가 달라도 같은 글자  ("나의히어로아카데미아", "나의 히어로, 아카데미아!")
//   substring   정답의 일부 2글자 이상 연속 ("히어로 아카데미아")  ← 기존 동작 유지
//   initials    첫 단어부터 차례로 단어마다 앞 글자를 따서 쓴 줄임말 ("나히아", "스키즈"=스트레이 키즈, "귀칼"=귀멸의 칼날, "소아온"=소드 아트 온라인)
//   subsequence 띄어쓰기 없이 붙어 있는 긴 제목을 앞 글자부터 줄인 것 ("블랙핑크는 4글자라 제외", "투바투"=투모로우바이투게더)
//   number      숫자 정답은 단위가 있든 없든 숫자가 같을 때만 ("4" = "4명"), 연도(1996)는 4자리 그대로
//   alias       널리 쓰는 별명·약칭 (아래 ALIASES, 또는 문제에 aliases 가 있으면 그것)
//   phonetic    영어 제목을 한글 발음으로 쓴 것 ("링딩동" = Ring Ding Dong, "다이너마이트" = Dynamite) — 발음 뼈대 비교(아래 '영어 제목을 한글 발음으로 쓴 입력')
// 줄임말 규칙은 오답을 정답으로 보지 않도록 보수적으로 둔다: 입력은 2글자 이상, 첫 단어(첫 글자)부터 차례로, 3글자 이하 제목에는 쓰지 않는다.
// 또 같은 퀴즈의 '다른 정답'과 똑같은 입력(예: 정답이 "Genie"인 문제에 "Gee", "나루토 질풍전"인 문제에 "나루토")은 줄임말·부분 일치로 봐주지 않는다 — pool 인자로 그 퀴즈의 모든 정답을 받는다.
(function (root, factory) {
    var api = factory();
    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.AnswerMatch = api;
})(typeof self !== 'undefined' ? self : this, function () {
    var NON_WORD = new RegExp('[^\\p{L}\\p{N}]', 'gu');
    var SPLIT = new RegExp('[^\\p{L}\\p{N}]+', 'u');

    // 정식 제목 → 널리 쓰는 약칭(규칙으로는 만들 수 없는 것). 키는 화면에 나오는 정답 그대로.
    var ALIASES = {
        'APT.': ['아파트'],   // 아파트(apartment)를 영어 APT 로 줄인 제목이라 발음 규칙으로는 이어지지 않는다
        '나의 히어로 아카데미아': ['히로아카', '나히아'],
        '귀멸의 칼날': ['귀멸', '귀칼'],
        '주술회전': ['주술', '주회'],
        '진격의 거인': ['진격', '진거'],
        '소드 아트 온라인': ['SAO', '소아온'],
        '신세기 에반게리온': ['에반게리온', '에바', '신에바'],
        'Re:제로부터 시작하는 이세계 생활': ['리제로', 'Re제로', '리:제로'],
        '나 혼자만 레벨업': ['나혼렙', '나혼레벨업', '혼자만레벨업'],
        '마법소녀 마도카☆마기카': ['마도마기', '마도카마기카'],
        '이 멋진 세계에 축복을!': ['코노스바', '이멋진세계에축복을'],
        '최애의 아이': ['오시노코', '최애의아이'],
        '하이큐!!': ['하이큐', '하큐'],
        '죠죠의 기묘한 모험': ['죠죠', 'JOJO'],
        '드래곤볼': ['드볼'],
        '드래곤볼 Z': ['드볼', '드볼Z'],
        '드래곤볼 GT': ['드볼', '드볼GT'],
        '미소녀 전사 세일러문': ['세일러문', '세라문'],
        '코드 기어스 반역의 를르슈': ['코드기어스', '코기'],
        '명탐정 코난': ['코난', '탐정코난'],
        '짱구는 못말려': ['짱구', '짱못'],
        '헌터×헌터': ['헌터헌터', '헌헌', 'HxH'],
        '슈타인즈 게이트': ['슈게', '슈타게'],
        '방탄소년단': ['BTS', '방탄'],
        '블랙핑크': ['블핑', 'BLACKPINK'],
        '투모로우바이투게더': ['투바투', 'TXT'],
        '스트레이 키즈': ['스키즈', 'SKZ'],
        '르세라핌': ['르세', 'LESSERAFIM'],
        '뉴진스': ['NewJeans'],
        '엔시티': ['NCT'],
        'SM엔터테인먼트': ['SM', '에스엠'],
        'YG엔터테인먼트': ['YG', '와이지'],
        'JYP엔터테인먼트': ['JYP', '제이와이피'],
        'FNC엔터테인먼트': ['FNC', '에프엔씨'],
        '하이브': ['HYBE', '빅히트']
    };

    function norm(s) {
        return String(s == null ? '' : s).normalize('NFKC').toLowerCase().replace(NON_WORD, '');
    }

    function stripParens(s) {
        return String(s).replace(/\([^)]*\)/g, ' ').replace(/\[[^\]]*\]/g, ' ');
    }

    // 정답의 표기 후보: 원문, 괄호 안 설명을 뺀 것, 괄호 안 내용만
    function variants(correct) {
        var list = [String(correct)];
        var plain = stripParens(correct).trim();
        if (plain && plain !== list[0]) list.push(plain);
        String(correct).replace(/\(([^)]*)\)/g, function (m, inner) { if (inner && inner.trim()) list.push(inner); return m; });
        return list;
    }

    function wordsOf(s) {
        return String(s).normalize('NFKC').toLowerCase().split(SPLIT).map(norm).filter(Boolean);
    }

    // 입력 u 가 words 의 '앞 글자들'로 만들어지는가: 첫 단어부터 차례로, 단어마다 앞부분 1글자 이상을 가져온다. 중간 단어를 건너뛰는 입력('나아')은 인정하지 않고, 뒤쪽 단어를 생략하는 것('나히')은 허용한다.
    function initialsMatch(u, words) {
        if (words.length < 2 || u.length < 2 || u.length > 16 || words.length > 14) return false;
        var minUsed = words.length >= 5 ? 3 : 2;
        function go(wi, pos) {
            if (pos === u.length) return wi >= minUsed;
            if (wi >= words.length) return false;
            var w = words[wi];
            var max = Math.min(w.length, u.length - pos);
            for (var len = 1; len <= max; len++) {
                if (w.slice(0, len) !== u.substr(pos, len)) break;
                if (go(wi + 1, pos + len)) return true;
            }
            return false;
        }
        return go(0, 0);
    }

    function isSubsequence(u, c) {
        var i = 0;
        for (var k = 0; k < c.length && i < u.length; k++) if (c.charAt(k) === u.charAt(i)) i++;
        return i === u.length;
    }

    var HANGUL = new RegExp('^[\\u3131-\\u318e\\uac00-\\ud7a3]');
    function subsequenceMatch(u, c) {
        // 띄어쓰기 없이 붙은 긴 한글 제목만(영어 제목은 'Gee'→'Genie' 같은 우연한 일치가 많아 제외), 입력은 3글자 이상
        if (c.length < 5 || u.length < 3 || u.length >= c.length || !HANGUL.test(c)) return false;
        if (u.charAt(0) !== c.charAt(0)) return false;
        if (u.length < Math.ceil(c.length * 0.3)) return false;
        return isSubsequence(u, c);
    }

    // "4명", "12개", "1996년" 처럼 숫자+단위인 정답: 숫자가 같을 때만 인정
    var NUMERIC = /^\s*(\d+)\s*(명|년|개|월|일|번|곡|위|살|점|회|팀|층|세)?\s*$/;
    function numericParts(s) {
        var m = NUMERIC.exec(String(s));
        return m ? { n: m[1], unit: m[2] || '' } : null;
    }

    function aliasesFor(correct, extra) {
        var out = [];
        var keys = variants(correct).map(norm);
        Object.keys(ALIASES).forEach(function (k) {
            if (keys.indexOf(norm(k)) >= 0) out = out.concat(ALIASES[k]);
        });
        if (Array.isArray(extra)) out = out.concat(extra);
        return out;
    }

    // ── 영어 제목을 한글 발음으로 쓴 입력("링딩동" = Ring Ding Dong) ─────────────────────────
    // 두 글을 '발음 뼈대'로 바꿔 비교한다. 자음은 한국어에서 구별되는 묶음의 대문자 하나(P T K J S H M N L Q),
    // 모음은 영어 쪽은 발음기호 하나당 소문자, 한글 쪽은 숫자 하나(아래 표). 영어 낱말은 js/data/phon-en.js(CMU 발음 사전에서 만든 뼈대)를 쓰고,
    // 사전에 없으면 철자 규칙(spellingSeq)으로 자음만 만든다. 영어 낱말 뼈대를 만드는 규칙은 scripts/build_phon_dict.mjs 와 같다.
    // 적용 범위: 입력이 한글뿐이고(2글자 이상), 정답 표기에 영어가 들어 있을 때만. 한글 정답끼리의 철자 비교에는 쓰지 않는다(되/돼 같은 오타를 봐주면 안 된다).
    var phonDict = null;
    function getPhonDict() {
        if (phonDict) return phonDict;
        return typeof self !== 'undefined' && self.AnswerMatchPhon ? self.AnswerMatchPhon : null;
    }

    var K_INIT = ['K', 'K', 'N', 'T', 'T', 'L', 'M', 'P', 'P', 'S', 'S', '', 'J', 'J', 'J', 'K', 'T', 'P', 'H'];
    var K_FIN = ['', 'K', 'K', 'K', 'N', 'N', 'N', 'T', 'L', 'L', 'M', 'L', 'L', 'L', 'L', 'L', 'M', 'P', 'P', 'T', 'T', 'Q', 'T', 'T', 'K', 'T', 'P', 'T'];
    // 모음(중성 21개) → 1 ㅏㅑㅘ / 2 ㅐㅔㅖㅒㅙㅞㅚ / 3 ㅓㅕㅝ / 4 ㅗㅛ / 5 ㅜㅠ / 6 ㅡ / 7 ㅣㅢㅟ
    var K_MED = ['1', '2', '1', '2', '3', '2', '3', '2', '4', '1', '2', '2', '4', '5', '3', '2', '7', '5', '6', '7', '7'];

    var LETTER_NAME = { a: '', b: 'P', c: 'S', d: 'T', e: '', f: 'P', g: 'J', h: 'J', i: '', j: 'J', k: 'K', l: 'L', m: 'M', n: 'N', o: '', p: 'P', q: 'K', r: 'L', s: 'S', t: 'T', u: '', v: 'P', w: 'TP', x: 'KS', y: '', z: 'JT' };

    function hangulSeq(text) {
        var out = '';
        for (var i = 0; i < text.length; i++) {
            var c = text.charCodeAt(i);
            if (c < 0xac00 || c > 0xd7a3) continue;
            var n = c - 0xac00;
            out += K_INIT[Math.floor(n / 588)] + K_MED[Math.floor((n % 588) / 28)] + K_FIN[n % 28];
        }
        return out;
    }

    // 사전에 없는 영어 낱말: 철자로 자음만 추정(모음은 알 수 없다)
    function spellingSeq(word) {
        var s = word.toLowerCase().replace(/tion\b/g, 'shn').replace(/sion\b/g, 'shn').replace(/ph/g, 'f').replace(/ck/g, 'k').replace(/gh/g, '')
            .replace(/^kn/, 'n').replace(/^wr/, 'r').replace(/qu/g, 'k').replace(/sh/g, 'S').replace(/ch/g, 'J').replace(/th/g, 'S').replace(/ng/g, 'Q');
        var out = '';
        for (var i = 0; i < s.length; i++) {
            var c = s.charAt(i), n = s.charAt(i + 1);
            if (/[aeiouyw]/.test(c)) { if (out && out.charAt(out.length - 1) !== '_') out += '_'; continue; }   // 모음 자리(어떤 모음인지는 모른다)
            if (c === 'S' || c === 'J' || c === 'Q') out += c;
            else if (c === 'c') out += /[eiy]/.test(n) ? 'S' : 'K';
            else if (c === 'g') out += /[eiy]/.test(n) ? 'J' : 'K';
            else if (c === 'r') { if (/[aeiouy]/.test(n)) out += 'L'; }
            else if (c === 'h') { if (i === 0 || !/[aeiou]/.test(s.charAt(i - 1)) || /[aeiou]/.test(n)) out += 'H'; }
            else if (c === 'x') out += 'KS';
            else if (c === 'z' || c === 'j') out += 'J';
            else if ('bfpv'.indexOf(c) >= 0) out += 'P';
            else if ('dt'.indexOf(c) >= 0) out += 'T';
            else if ('kq'.indexOf(c) >= 0) out += 'K';
            else if (c === 's') out += 'S';
            else if (c === 'm') out += 'M';
            else if (c === 'n') out += 'N';
            else if (c === 'l') out += 'L';
        }
        return out;
    }

    function latinWordSeq(token) {
        var lw = token.toLowerCase();
        var d = getPhonDict();
        if (d && d[lw] !== undefined) return d[lw];
        if (token.length >= 2 && token.length <= 3 && token === token.toUpperCase()) {   // OMG, BTS, TT: 알파벳 이름으로 읽는다
            var o = '';
            for (var i = 0; i < lw.length; i++) o += LETTER_NAME[lw.charAt(i)] || '';
            return o;
        }
        return spellingSeq(token);
    }

    // 글 전체의 뼈대: 한글 덩어리는 hangulSeq, 영어 낱말은 latinWordSeq. 모음 없이 맞닿은 같은 자음(헬로의 ㄹㄹ, hot dog 의 t d)은 하나로 합친다.
    function seqOf(text) {
        var t = String(text).replace(/[’‘]/g, "'");
        var re = /[A-Za-z]+(?:'[A-Za-z]+)*|[가-힣]+/g;
        var m, out = '';
        while ((m = re.exec(t))) out += /^[가-힣]/.test(m[0]) ? hangulSeq(m[0]) : latinWordSeq(m[0]);
        return out.replace(/([A-Z])6(?=\1)/g, '$1').replace(/([A-Z])\1+/g, '$1');
    }
    function consOf(seq) { return seq.replace(/[^A-Z]/g, ''); }

    function lev(a, b) {
        var prev = [], cur, i, j;
        for (j = 0; j <= b.length; j++) prev[j] = j;
        for (i = 1; i <= a.length; i++) {
            cur = [i];
            for (j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a.charAt(i - 1) === b.charAt(j - 1) ? 0 : 1));
            prev = cur;
        }
        return prev[b.length];
    }
    function allowedEdits(n) { return n >= 11 ? 2 : n >= 5 ? 1 : 0; }

    // 영어 모음 하나가 한글로 어떻게 적히는가(모음 번호열). 이중모음은 두 글자(예: AY=마이 → 17)
    var VOWEL_ALTS = { a: ['1', '4', '3'], b: ['2', '1'], c: ['3', '1', '6'], d: ['4', '3'], e: ['15', '1', '5'], f: ['17', '1'], g: ['2', '1'], h: ['3'], i: ['27'], j: ['7', '6', '2'], k: ['7'], l: ['4', '45'], m: ['47', '4'], n: ['5', '6'], o: ['5', '6'] };
    // 덜 흔한 표기(비용 1~2): 약모음(c)은 철자대로 아무 모음으로나 적히고(Hello=헬로), 이중모음 EY 를 ㅔ 하나로 적기도 한다(Game=게임). 비용은 한 모음 틀림(4)보다 작다.
    // 영어 사전은 모음 뒤 r 을 지우므로, r 이 붙은 모음을 '어'까지 적은 표기(More=모어, Fire=파이어)도 조금의 비용으로 받는다.
    var VOWEL_WEAK = { c: [['2', 1], ['4', 1], ['5', 1], ['7', 1]], i: [['2', 2]], d: [['43', 1]], f: [['173', 1]] };
    // 영어 모음열 E 와 한글 모음열 K 를 맞춰 보는 비용(작을수록 비슷). 한글 ㅡ(6)는 자음 뒤에 끼워 넣는 모음이라 공짜로 건너뛴다.
    function vowelCost(E, K) {
        var n = E.length, m = K.length, INF = 1e9, dp = [], i, j, s, cur;
        for (i = 0; i <= n; i++) { dp[i] = []; for (j = 0; j <= m; j++) dp[i][j] = INF; }
        dp[0][0] = 0;
        for (i = 0; i <= n; i++) for (j = 0; j <= m; j++) {
            cur = dp[i][j];
            if (cur >= INF) continue;
            if (j < m) dp[i][j + 1] = Math.min(dp[i][j + 1], cur + (K.charAt(j) === '6' ? 0 : 4));
            if (i < n) {
                dp[i + 1][j] = Math.min(dp[i + 1][j], cur + 4);
                if (j < m) dp[i + 1][j + 1] = Math.min(dp[i + 1][j + 1], cur + 4);
                if (E.charAt(i) === '_') {   // 사전에 없는 낱말의 모음 자리: 어떤 모음이든 0~2개를 공짜로 받는다
                    dp[i + 1][j] = Math.min(dp[i + 1][j], cur);
                    if (j < m) dp[i + 1][j + 1] = Math.min(dp[i + 1][j + 1], cur);
                    if (j + 1 < m) dp[i + 1][j + 2] = Math.min(dp[i + 1][j + 2], cur);
                    continue;
                }
                var alts = VOWEL_ALTS[E.charAt(i)] || [];
                for (s = 0; s < alts.length; s++) if (K.substr(j, alts[s].length) === alts[s]) dp[i + 1][j + alts[s].length] = Math.min(dp[i + 1][j + alts[s].length], cur);
                var weak = VOWEL_WEAK[E.charAt(i)] || [];
                for (s = 0; s < weak.length; s++) if (K.substr(j, weak[s][0].length) === weak[s][0]) dp[i + 1][j + weak[s][0].length] = Math.min(dp[i + 1][j + weak[s][0].length], cur + weak[s][1]);
            }
        }
        return dp[n][m];
    }

    // 한글 입력 쪽에서 흔히 덧붙는 소리를 뺀 변형: 끝의 ㅈ·ㅅ 뒤 '이'(오렌지, 푸시), 자음 앞 '르'(카르마), ㅅ받침+ㅈ(브릿지)
    function userVariants(u) {
        var out = [u];
        var v = u.replace(/([JS])7(?=[A-Z]|$)/g, '$16').replace(/L6(?=[A-Z])/g, '').replace(/TJ/g, 'J');
        if (v !== u) out.push(v);
        return out;
    }
    // 영어 정답 쪽 변형: ㅇ 받침 뒤 ㅋ 생략(Thanks=땡스), ts=츠(It's=잇츠), 끝의 z 소리=스(News=뉴스), 끝의 복수 s 생략(Waves=웨이브)
    function titleVariants(s0, latinEndsWithS, plural) {
        var out = [s0, s0.replace(/QK/g, 'Q'), s0.replace(/TS/g, 'J')];
        if (latinEndsWithS && /J[^A-Z]*$/.test(s0)) out.push(s0.replace(/J([^A-Z]*)$/, 'S$1'));
        if (plural && /[JS][^A-Z]*$/.test(s0)) out.push(s0.replace(/[JS]([^A-Z]*)$/, '$1'));
        return out;
    }
    // 마지막 낱말이 사전의 복수형(단수형 발음 + s/z 소리)인가: Waves·Animals·News 는 예, Christmas·Princess·Venus 는 아니오
    function endsWithPlural(text) {
        var d = getPhonDict(), m = /([A-Za-z]+)\W*$/.exec(String(text));
        if (!d || !m) return false;
        var w = m[1].toLowerCase();
        if (d[w] === undefined || !/s$/.test(w)) return false;
        return [w.slice(0, -1), w.slice(0, -2)].some(function (b) {
            return b && d[b] !== undefined && ['S', 'J', 'jJ', 'cJ'].some(function (t) { return d[w] === d[b] + t; });
        });
    }

    // 정답(여러 표기 후보 중 영어가 든 것)과 한글 입력의 발음 뼈대 차이: { d: 자음 편집거리, cost: 모음 비용|null(모음 정보 없음), v: 영어 모음 수, n: 자음 수 } 또는 null
    function phoneticFit(userSeq, title) {
        var best = null;
        userVariants(userSeq).forEach(function (us, ui) {
            var uC = consOf(us), uK = us.replace(/[^0-9]/g, '');
            variants(title).forEach(function (v) {
                if (!/[A-Za-z]/.test(v)) return;
                titleVariants(seqOf(v), /[A-Za-z]s\W*$/i.test(v), endsWithPlural(v)).forEach(function (s) {
                    var c = consOf(s);
                    if (c.length < 1 || uC.length < 1) return;
                    var d = lev(uC, c);
                    if (d > allowedEdits(Math.max(c.length, uC.length))) return;
                    var E = s.replace(/[^a-z_]/g, '');
                    var real = E.replace(/_/g, '').length;
                    var cost = real ? vowelCost(E, uK) + (ui > 0 ? 1 : 0) : null;   // 덧붙은 소리를 뺀 입력은 조금 덜 믿는다(아폴로지 ≠ Applause)
                    if (!best || d < best.d || (d === best.d && cost !== null && (best.cost === null || cost < best.cost))) best = { d: d, cost: cost, v: real, n: Math.max(c.length, uC.length) };
                });
            });
        });
        return best;
    }

    function phoneticMatch(raw, correct, pool) {
        if (/[A-Za-z]/.test(raw)) return false;
        var syl = raw.match(/[가-힣]/g);
        if (!syl || syl.length < 2) return false;
        var user = seqOf(raw);
        if (consOf(user).length < 1) return false;
        var me = phoneticFit(user, correct);
        if (!me) return false;
        // 자음이 하나뿐이면(Boy, Fire) 자음이 같고 모음도 모두 맞을 때만
        if (me.n < 2 && (me.d !== 0 || me.cost !== 0)) return false;
        // 모음이 너무 다르면 같은 자음 뼈대의 다른 낱말이다(Bad ↔ 비트)
        if (me.cost !== null && me.cost > (me.v === 1 ? 2 : Math.floor(me.v / 2) * 4)) return false;
        // 같은 퀴즈의 다른 정답과 뼈대가 겹치면(Hello ↔ Halo) 모음으로 가려내고, 가릴 수 없으면 인정하지 않는다
        var mine = plainKey(correct), seen = {};
        var list = pool || [];
        for (var i = 0; i < list.length; i++) {
            var p = list[i];
            if (p == null || plainKey(p) === mine || seen[plainKey(p)]) continue;
            seen[plainKey(p)] = true;
            var o = phoneticFit(user, p);
            if (!o) continue;
            if (me.d < o.d) continue;
            if (me.d === o.d && me.cost !== null && o.cost !== null && me.cost < o.cost) continue;
            return false;
        }
        return true;
    }

    // 공백·대소문자만 무시한 비교 키 (기호는 그대로 둔다: 'L.O.V.E' 와 'Love' 는 다른 곡)
    function looseKey(s) { return String(s == null ? '' : s).toLowerCase().replace(/\s+/g, ''); }

    // 같은 퀴즈의 '다른 정답'들의 표기(정규화)를 모은다. 괄호만 다른 같은 제목('Haru Haru'와 'Haru Haru (하루하루)', 'We Are! (원피스)'와 'We Are! (밀짚모자 버전)')은 같은 정답으로 보고 뺀다.
    function plainKey(s) { return looseKey(stripParens(s)); }
    function otherNorms(correct, pool) {
        var mine = plainKey(correct);
        var set = {};
        (pool || []).forEach(function (p) {
            if (p == null || plainKey(p) === mine) return;
            variants(p).forEach(function (v) { var n = norm(v); if (n) set[n] = true; });
        });
        return set;
    }

    // 판정하고 어떤 규칙으로 맞았는지 돌려준다: { ok, kind }
    //   pool: 같은 퀴즈의 모든 정답(선택). 입력이 다른 정답과 똑같으면, 정답과 글자 그대로(공백·대소문자만 무시) 같을 때만 인정한다.
    function check(userInput, correct, extraAliases, pool) {
        var raw = String(userInput == null ? '' : userInput).trim();
        var c = String(correct == null ? '' : correct).trim();
        if (!raw || !c) return { ok: false, kind: null };

        // 숫자 정답(연도·명수 등)
        var cn = numericParts(c);
        if (cn) {
            var un = numericParts(raw);
            if (un && un.n === cn.n && (!un.unit || !cn.unit || un.unit === cn.unit)) return { ok: true, kind: 'number' };
            return { ok: false, kind: null };
        }

        var u = norm(raw);
        if (!u) return { ok: false, kind: null };
        if (pool && pool.length && otherNorms(c, pool)[u] && looseKey(raw) !== looseKey(c)) return { ok: false, kind: null };
        var vs = variants(c);
        var normed = vs.map(norm).filter(Boolean);

        for (var i = 0; i < normed.length; i++) if (u === normed[i]) return { ok: true, kind: 'exact' };
        for (var j = 0; j < normed.length; j++) if (u.length >= 2 && normed[j].indexOf(u) >= 0) return { ok: true, kind: 'substring' };

        var al = aliasesFor(c, extraAliases);
        for (var a = 0; a < al.length; a++) if (norm(al[a]) === u) return { ok: true, kind: 'alias' };

        for (var k = 0; k < vs.length; k++) {
            if (initialsMatch(u, wordsOf(vs[k]))) return { ok: true, kind: 'initials' };
            if (subsequenceMatch(u, normed[k])) return { ok: true, kind: 'subsequence' };
        }
        if (phoneticMatch(raw, c, pool)) return { ok: true, kind: 'phonetic' };
        return { ok: false, kind: null };
    }

    return {
        check: check,
        isCorrect: function (userInput, correct, extraAliases, pool) { return check(userInput, correct, extraAliases, pool).ok; },
        normalize: norm,
        setPhoneticDict: function (d) { phonDict = d; },
        phoneticSeq: seqOf,
        ALIASES: ALIASES
    };
});
