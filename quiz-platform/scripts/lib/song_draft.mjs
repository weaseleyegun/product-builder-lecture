// song_draft.mjs - 해석이 끝난 곡 목록으로 노래 맞추기 퀴즈 초안을 조립하는 순수 함수.
// 캐시 조회와 약한 매칭 판단은 호출하는 쪽에서 하고, 여기서는 곡 목록만 받는다.
import { normalizeText, isBlocked } from '../../src/quality/constants.js';

export function buildSongDraft({ title, blurb, songs: resolved, max = 30 }) {
    const seenAns = new Set(), seenVid = new Set(), songs = [];
    for (const { answer, id, dur } of resolved) {
        if (seenVid.has(id)) continue;
        if (isBlocked(answer)) continue;   // 제외어가 곡명에 들어 있으면 빼 둔다(예: '구속')
        if (seenAns.has(normalizeText(answer))) continue;
        seenAns.add(normalizeText(answer)); seenVid.add(id);
        songs.push({ answer, id, dur });
    }
    songs.length = Math.min(songs.length, max);
    const questions = songs.map((s, i) => {
        // 오답 보기: 같은 퀴즈의 다른 곡 3개(서로 포함 관계가 없는 것으로)
        const cn = normalizeText(s.answer);
        const wrongs = [];
        for (let k = 1; k < songs.length && wrongs.length < 3; k++) {
            const w = songs[(i * 7 + k * 3 + k) % songs.length].answer;
            const wn = normalizeText(w);
            if (w === s.answer || cn.includes(wn) || wn.includes(cn)) continue;
            if (wrongs.some((x) => { const xn = normalizeText(x); return xn.includes(wn) || wn.includes(xn); })) continue;
            wrongs.push(w);
        }
        for (const o of songs) {   // 부족하면 순서대로 채운다
            if (wrongs.length >= 3) break;
            const on = normalizeText(o.answer);
            if (o.answer === s.answer || cn.includes(on) || on.includes(cn) || wrongs.includes(o.answer)) continue;
            if (wrongs.some((x) => { const xn = normalizeText(x); return xn.includes(on) || on.includes(xn); })) continue;
            wrongs.push(o.answer);
        }
        const opts = [s.answer, ...wrongs].sort((x, y) => normalizeText(x).localeCompare(normalizeText(y)) * (((i + x.length) % 2) ? 1 : -1));
        const start = Math.max(10, Math.min(Math.round(s.dur * 0.28), s.dur - 30));
        return {
            answer: s.answer,
            options: opts.map((text, n) => ({ id: 'ABCD'[n], text, isCorrect: text === s.answer })),
            videoId: s.id, startTime: start, endTime: start + 10,
        };
    });
    const artists = [...new Set(songs.map((s) => s.answer.split(' - ')[0]))].slice(0, 8).join(', ');
    const sample = songs.slice(0, 6).map((s) => s.answer.split(' - ').slice(1).join(' - ')).join(', ');
    const description = `${blurb} 이 퀴즈에는 ${songs.length}곡이 들어 있고 ${artists} 등의 곡이 나옵니다. 문제로 나오는 곡의 예로는 ${sample} 같은 곡이 있습니다. 문제마다 공식 영상의 약 10초 구간만 재생되며, 네 개의 보기 중 알맞은 곡을 고르면 됩니다. 라운드는 곡 수에 맞춰 골라서 도전할 수 있고, 틀린 문제는 결과 화면에서 정답을 확인할 수 있습니다. 노래는 YouTube 공식 플레이어로 재생되므로 영상 소유자의 설정에 따라 일부 곡은 재생되지 않을 수 있습니다. 친구와 같은 라운드를 풀고 점수를 비교해 보는 것도 좋습니다.`;
    return { title, description, questions };
}
