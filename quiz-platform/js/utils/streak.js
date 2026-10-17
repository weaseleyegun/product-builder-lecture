// streak.js - 오늘의 퀴즈 연속 참여 기록 (이 기기의 localStorage에만 저장, 서버로 보내지 않는다).
// 날짜는 한국 시간(KST) 기준이다. 오늘의 퀴즈와 같은 기준이라 자정에 함께 바뀐다.
(function (root) {
    var KEY = 'qr_daily_streak';

    function kstDate(offsetDays) {
        var d = new Date(Date.now() + 9 * 3600000 + (offsetDays || 0) * 86400000);
        return d.toISOString().slice(0, 10);
    }
    function load() {
        try {
            var v = JSON.parse(localStorage.getItem(KEY) || 'null');
            if (v && typeof v.last === 'string' && Number.isInteger(v.streak) && v.streak > 0) return v;
        } catch (e) { /* 저장소를 못 쓰는 환경 */ }
        return { last: '', streak: 0 };
    }
    // 현재 상태: 오늘 했는지, 이어지고 있는 연속 일수(어제까지 이었다면 유지)
    function status() {
        var s = load(), today = kstDate(0), yesterday = kstDate(-1);
        var doneToday = s.last === today;
        var alive = doneToday || s.last === yesterday;
        return { doneToday: doneToday, streak: alive ? s.streak : 0, best: s.streak };
    }
    // 오늘의 퀴즈를 끝냈을 때 한 번 호출한다 (같은 날 여러 번 불러도 한 번만 센다)
    function complete() {
        var s = load(), today = kstDate(0), yesterday = kstDate(-1);
        if (s.last !== today) {
            s = { last: today, streak: s.last === yesterday ? s.streak + 1 : 1 };
            try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { /* 무시 */ }
        }
        return status();
    }

    var api = { status: status, complete: complete, _kstDate: kstDate };
    root.QRStreak = api;
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
