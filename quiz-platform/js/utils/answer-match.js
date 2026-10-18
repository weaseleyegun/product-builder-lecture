// answer-match.js - 주관식(직접 입력) 정답 판정. 브라우저에서는 window.AnswerMatch, Node 테스트에서는 module.exports 로 쓴다.
//
// 인정하는 입력 (정답 "나의 히어로 아카데미아" 기준):
//   exact       띄어쓰기·대소문자·기호가 달라도 같은 글자  ("나의히어로아카데미아", "나의 히어로, 아카데미아!")
//   substring   정답의 일부 2글자 이상 연속 ("히어로 아카데미아")  ← 기존 동작 유지
//   initials    첫 단어부터 차례로 단어마다 앞 글자를 따서 쓴 줄임말 ("나히아", "스키즈"=스트레이 키즈, "귀칼"=귀멸의 칼날, "소아온"=소드 아트 온라인)
//   subsequence 띄어쓰기 없이 붙어 있는 긴 제목을 앞 글자부터 줄인 것 ("블랙핑크는 4글자라 제외", "투바투"=투모로우바이투게더)
//   number      숫자 정답은 단위가 있든 없든 숫자가 같을 때만 ("4" = "4명"), 연도(1996)는 4자리 그대로
//   alias       널리 쓰는 별명·약칭 (아래 ALIASES, 또는 문제에 aliases 가 있으면 그것)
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
        return { ok: false, kind: null };
    }

    return {
        check: check,
        isCorrect: function (userInput, correct, extraAliases, pool) { return check(userInput, correct, extraAliases, pool).ok; },
        normalize: norm,
        ALIASES: ALIASES
    };
});
