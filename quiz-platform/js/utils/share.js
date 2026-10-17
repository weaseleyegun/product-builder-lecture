// share.js - 결과 공유 도우미: 기기 공유 창(모바일: 카카오톡 등), 링크 복사, X(트위터) 공유.
// 주소에는 개인정보를 넣지 않는다. 점수·문제 수 같은 숫자만 쿼리로 붙인다.
(function (root) {
    function copyText(text) {
        if (root.navigator && navigator.clipboard && navigator.clipboard.writeText) {
            return navigator.clipboard.writeText(text);
        }
        return new Promise(function (resolve, reject) {
            try {
                var ta = document.createElement('textarea');
                ta.value = text; ta.style.cssText = 'position:fixed;opacity:0;';
                document.body.appendChild(ta); ta.select();
                var ok = document.execCommand('copy');
                document.body.removeChild(ta);
                ok ? resolve() : reject(new Error('copy failed'));
            } catch (e) { reject(e); }
        });
    }

    // 모바일은 공유 창(카카오톡·메시지 등), 데스크톱은 링크 복사로 대체
    function nativeShare(data, onMessage) {
        var say = onMessage || function () {};
        if (root.navigator && navigator.share) {
            return navigator.share(data).catch(function () { /* 사용자가 취소 */ });
        }
        return copyText(data.text + ' ' + data.url).then(function () { say('결과와 링크를 복사했어요! 붙여넣어 공유해 보세요.'); }, function () { say('복사에 실패했어요. 주소창의 링크를 공유해 주세요.'); });
    }

    function copyLink(data, onMessage) {
        var say = onMessage || function () {};
        return copyText(data.text + ' ' + data.url).then(function () { say('링크를 복사했어요!'); }, function () { say('복사에 실패했어요. 주소창의 링크를 공유해 주세요.'); });
    }

    function twitter(data) {
        var u = 'https://twitter.com/intent/tweet?text=' + encodeURIComponent(data.text) + '&url=' + encodeURIComponent(data.url);
        root.open(u, '_blank', 'noopener,noreferrer,width=600,height=500');
    }

    root.QRShare = { nativeShare: nativeShare, copyLink: copyLink, twitter: twitter };
})(typeof window !== 'undefined' ? window : globalThis);
