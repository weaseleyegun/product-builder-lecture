// 이미지 퀴즈 문제 행 만들기(공용). items: [{ answer, image_url, credit: { creator, license, source, label } }]
// - 보기 3개는 같은 묶음의 다른 정답에서 고른다(서로 포함 관계가 없는 것). 정답 위치는 질문마다 결정적으로 섞는다.
// - 해설: "정답은 X입니다. 이미지: 작성자, 라이선스, 출처" — 기존 이미지 퀴즈와 같은 형식(CC BY 계열의 표시 의무).
import { normalizeText } from '../../src/quality/constants.js';

const hash = (str) => [...String(str)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
const rng = (seed) => { let s = seed >>> 0; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; }; };
const shuffle = (arr, r) => { const a = [...arr]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
function setOk(opts) {
    const n = opts.map(normalizeText);
    if (n.some((x) => !x) || new Set(n).size !== n.length) return false;
    for (let i = 0; i < n.length; i++) for (let j = i + 1; j < n.length; j++) if (n[i].includes(n[j]) || n[j].includes(n[i])) return false;
    return true;
}
const SRC = { commons: 'Wikimedia Commons', openverse: 'Openverse', pixabay: 'Pixabay', pexels: 'Pexels', unsplash: 'Unsplash' };

export function imageRows(items, { prompt, reveal = null, extraPool = [] }) {
    const pool = [...new Set([...items.map((i) => i.answer), ...extraPool])];
    const out = [];
    for (const it of items) {
        const r = rng(hash('img' + it.answer));
        let wrongs = null;
        for (let t = 0; t < 60 && !wrongs; t++) {
            const pick = shuffle(pool.filter((x) => x !== it.answer), r).slice(0, 3);
            if (pick.length === 3 && setOk([it.answer, ...pick])) wrongs = pick;
        }
        if (!wrongs) continue;
        const opts = shuffle([it.answer, ...wrongs], r);
        const c = it.credit || {};
        const who = String(c.creator || '작성자 미상').slice(0, 60);
        const explanation = `정답은 ${it.answer}입니다. 이미지: ${who}, ${c.license || ''}, ${SRC[c.source] || c.source || 'Wikimedia Commons'}`.slice(0, 300);
        out.push({
            raw: {
                video_id: it.image_url, start_time: 0, end_time: 15, answer: it.answer,
                options: opts.map((text, k) => ({ id: 'ABCD'[k], text, isCorrect: text === it.answer })),
                question_text: prompt, explanation,
                ...(reveal ? { reveal: typeof reveal === 'function' ? reveal(it) : reveal } : {}),
            },
        });
    }
    return out;
}
