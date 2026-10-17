// K-POP 사실 퀴즈 6종(소속사·데뷔 연도·멤버 수·팬덤·데뷔곡·멤버 이름)을 10문제 → 100문제 이상으로 늘린다.
// 사실은 kpop_data.mjs 한 곳에만 적고, 문제는 거기서 만든다(정방향·역방향·비교 문제). 값이 null 인 항목은 문제를 만들지 않는다.
import { G, label } from './kpop_data.mjs';
import { normalizeText } from '../../src/quality/constants.js';

const hash = (str) => [...String(str)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
const rng = (seed) => { let s = seed >>> 0; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; }; };
const shuffle = (arr, r) => { const a = [...arr]; for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };
const uniq = (arr) => [...new Set(arr)];
const nlen = (s) => [...normalizeText(s)].length;

// 보기 4개가 서로 달라야 하고(정규화 후), 서로 포함하지 않아야 한다
function setOk(opts) {
    const n = opts.map(normalizeText);
    if (n.some((x) => !x) || new Set(n).size !== n.length) return false;
    for (let i = 0; i < n.length; i++) for (let j = i + 1; j < n.length; j++) if (n[i].includes(n[j]) || n[j].includes(n[i])) return false;
    return true;
}
// pool 에서 k개를 골라 정답과 함께 쓸 수 있는 오답 세트를 만든다
function wrongsFrom(pool, answer, k, r, tries = 40) {
    const cands = uniq(pool.filter((x) => x !== answer));
    if (cands.length < k) return null;
    for (let t = 0; t < tries; t++) {
        const pick = shuffle(cands, r).slice(0, k);
        if (setOk([answer, ...pick])) return pick;
    }
    return null;
}
const push = (out, qt, answer, wrongs, expl) => { if (wrongs && wrongs.length === 3 && nlen(answer) >= 1) out.push([qt, answer, wrongs, expl]); };
const sample = (arr, k, r) => shuffle(arr, r).slice(0, k);

const kindWord = (g) => (g.kind === 'solo' ? '가수' : '그룹');
const kq = (g) => (g.kind === 'solo' ? '가수는' : '그룹은');   // '~인 그룹은?' / '~인 가수는?'
const hasAny = (f) => G.filter((g) => g[f] !== null && g[f] !== undefined);

// ── 1) 멤버 수 ───────────────────────────────────────────
function countQuestions() {
    const out = [];
    const gs = hasAny('c');
    for (const g of gs) {
        const r = rng(hash('c1' + g.n));
        const near = [g.c - 1, g.c + 1, g.c - 2, g.c + 2, g.c + 3].filter((x) => x >= 1 && x !== g.c);
        const wrongs = near.slice(0, 3).map((x) => `${x}명`);
        push(out, `${label(g)}의 멤버는 몇 명일까요?`, `${g.c}명`, wrongs, `'${g.n}'의 공식 멤버는 ${g.c}명입니다.${g.note ? ' ' + g.note : ''}`);
    }
    for (const g of gs) {
        const r = rng(hash('c2' + g.n));
        const w = wrongsFrom(gs.filter((x) => x.c !== g.c).map((x) => label(x)), label(g), 3, r);
        push(out, `다음 중 멤버가 ${g.c}명인 ${kq(g)}?`, label(g), w, `'${g.n}'은 ${g.c}명으로 구성되어 있습니다.${g.note ? ' ' + g.note : ''}`);
    }
    // 비교: 가장 많은 / 가장 적은
    for (let i = 0; i < 28; i++) {
        const r = rng(hash('c3' + i));
        const four = [];
        for (const g of shuffle(gs, r)) if (!four.some((x) => x.c === g.c)) four.push(g);
        const set = four.slice(0, 4);
        if (set.length < 4 || !setOk(set.map(label))) continue;
        const most = i % 2 === 0;
        const ans = set.reduce((a, b) => (most ? (b.c > a.c ? b : a) : (b.c < a.c ? b : a)));
        const lines = set.map((x) => `${x.n} ${x.c}명`).join(', ');
        push(out, `다음 중 멤버 수가 가장 ${most ? '많은' : '적은'} 그룹은?`, label(ans), set.filter((x) => x !== ans).map(label), `${lines}이므로 '${ans.n}'이 멤버 수가 가장 ${most ? '많습니다' : '적습니다'}.`);
    }
    return out;
}

// ── 2) 데뷔 연도 ─────────────────────────────────────────
function yearQuestions() {
    const out = [];
    const gs = hasAny('y');
    for (const g of gs) {
        const ys = [g.y - 1, g.y + 1, g.y - 2, g.y + 2, g.y - 3, g.y + 3].filter((x) => x >= 1992 && x <= 2025 && x !== g.y);
        push(out, `${label(g)}의 데뷔 연도는?`, `${g.y}년`, ys.slice(0, 3).map((x) => `${x}년`), `'${g.n}'은 ${g.y}년에 데뷔했습니다.`);
    }
    for (const g of gs) {
        const r = rng(hash('y2' + g.n));
        const w = wrongsFrom(gs.filter((x) => Math.abs(x.y - g.y) >= 2).map((x) => label(x)), label(g), 3, r);
        push(out, `${g.y}년에 데뷔한 ${kq(g)}?`, label(g), w, `'${g.n}'은 ${g.y}년에 데뷔했습니다.`);
    }
    for (let i = 0; i < 34; i++) {
        const r = rng(hash('y3' + i));
        const set = [];
        for (const g of shuffle(gs, r)) if (!set.some((x) => Math.abs(x.y - g.y) < 2)) set.push(g);
        const four = set.slice(0, 4);
        if (four.length < 4 || !setOk(four.map(label))) continue;
        const first = i % 2 === 0;
        const ans = four.reduce((a, b) => (first ? (b.y < a.y ? b : a) : (b.y > a.y ? b : a)));
        push(out, `다음 중 가장 ${first ? '먼저' : '나중에'} 데뷔한 ${four.some((x) => x.kind === 'solo') ? '가수는' : '그룹은'}?`, label(ans), four.filter((x) => x !== ans).map(label), `${four.map((x) => `${x.n} ${x.y}년`).join(', ')} 데뷔이므로 '${ans.n}'이 가장 ${first ? '먼저' : '나중에'} 데뷔했습니다.`);
    }
    return out;
}

// ── 3) 소속사 ────────────────────────────────────────────
function agencyQuestions() {
    const out = [];
    const gs = hasAny('ag').filter((g) => g.ag);
    const agencies = uniq(gs.map((g) => g.ag));
    for (const g of gs) {
        const r = rng(hash('a1' + g.n));
        const w = wrongsFrom(agencies, g.ag, 3, r);
        push(out, `${label(g)}의 소속사는 어디일까요?`, g.ag, w, `'${g.n}'은 ${g.ag} 소속으로 알려져 있습니다. 소속사는 시기에 따라 바뀔 수 있어 공식 기준을 따릅니다.`);
    }
    // 소속이 아닌 그룹 / 소속 그룹 찾기
    for (const ag of agencies) {
        const mine = gs.filter((g) => g.ag === ag);
        const others = gs.filter((g) => g.ag !== ag);
        if (mine.length < 3) continue;
        const cap = Math.min(10, mine.length >= 6 ? 10 : mine.length);
        for (let i = 0; i < cap; i++) {
            const r = rng(hash('a2' + ag + i));
            const three = sample(mine, 3, r);
            const odd = shuffle(others, r).find((o) => setOk([...three, o].map(label)));
            if (!odd) continue;
            push(out, `다음 중 ${ag} 소속이 아닌 그룹은?`, label(odd), three.map(label), `${three.map((x) => x.n).join(', ')}은 ${ag} 소속이고, '${odd.n}'은 다른 회사 소속입니다.`);
        }
        for (let i = 0; i < Math.min(4, mine.length); i++) {
            const r = rng(hash('a3' + ag + i));
            const one = mine[(i * 2 + 1) % mine.length];
            const w = wrongsFrom(others.map(label), label(one), 3, r);
            push(out, `다음 중 ${ag} 소속 ${kq(one)}?`, label(one), w, `'${one.n}'은 ${ag} 소속으로 알려져 있습니다.`);
        }
    }
    return out;
}

// ── 4) 팬덤 ──────────────────────────────────────────────
function fandomQuestions() {
    const out = [];
    const gs = hasAny('f').filter((g) => g.f);
    const names = uniq(gs.map((g) => g.f));
    for (const g of gs) {
        const r = rng(hash('f1' + g.n));
        const w = wrongsFrom(names, g.f, 3, r);
        push(out, `${label(g)}의 공식 팬덤 이름은?`, g.f, w, `'${g.f}'은 '${g.n}'의 공식 팬덤 이름입니다.${g.y ? ` ${g.n}은 ${g.y}년에 데뷔했습니다.` : ''}`);
    }
    // 역방향: 팬덤 이름 → 그룹. 같은 팬덤을 쓰는 그룹(NCT 계열)은 건너뛴다.
    for (const g of gs) {
        if (gs.filter((x) => x.f === g.f).length > 1) continue;
        const r = rng(hash('f2' + g.n));
        const w = wrongsFrom(gs.filter((x) => x.f !== g.f).map(label), label(g), 3, r);
        push(out, `팬덤 이름이 '${g.f}'인 ${kq(g)}?`, label(g), w, `'${g.f}'은 '${g.n}'의 공식 팬덤 이름입니다.`);
    }
    // 짝짓기: 바르게 짝지어진 것
    for (let i = 0; i < gs.length; i++) {
        const g = gs[i];
        if (gs.filter((x) => x.f === g.f).length > 1) continue;
        const r = rng(hash('f3' + g.n));
        const correct = `${g.n} - ${g.f}`;
        const others = shuffle(gs.filter((x) => x.f !== g.f), r).slice(0, 12);
        // 오답 짝: 그룹은 같고 팬덤이 다른 이름으로 바꾼다
        const wrongPairs = others.slice(0, 3).map((o) => `${g.n} - ${o.f}`);
        if (!setOk([correct, ...wrongPairs])) continue;
        push(out, `다음 중 가수와 공식 팬덤 이름이 바르게 짝지어진 것은?`, correct, wrongPairs, `'${g.n}'의 공식 팬덤 이름은 '${g.f}'입니다.`);
        if (out.length > 150) break;
    }
    return out;
}

// ── 5) 데뷔곡 ────────────────────────────────────────────
function songQuestions() {
    const out = [];
    const gs = hasAny('s').filter((g) => g.s);
    const songs = uniq(gs.map((g) => g.s));
    for (const g of gs) {
        const r = rng(hash('s1' + g.n));
        const sameEra = songs.filter((s) => { const o = gs.find((x) => x.s === s); return o && Math.abs(o.y - g.y) <= 6; });
        const pool = sameEra.length >= 6 ? sameEra : songs;
        const w = wrongsFrom(pool, g.s, 3, r);
        push(out, `${label(g)}의 데뷔곡은?`, g.s, w, `'${g.n}'의 데뷔곡은 '${g.s}'입니다. ${g.n}은 ${g.y}년에 데뷔했습니다.`);
    }
    for (const g of gs) {
        const r = rng(hash('s2' + g.n));
        const w = wrongsFrom(gs.filter((x) => x.s !== g.s && Math.abs(x.y - g.y) <= 8).map(label), label(g), 3, r) || wrongsFrom(gs.filter((x) => x.s !== g.s).map(label), label(g), 3, r);
        push(out, `데뷔곡이 「${g.s}」인 ${kq(g)}?`, label(g), w, `'${g.s}'은 '${g.n}'의 데뷔곡입니다.`);
    }
    for (const g of gs) {
        const r = rng(hash('s3' + g.n));
        const correct = `${g.n} - ${g.s}`;
        const others = shuffle(gs.filter((x) => x.s !== g.s), r);
        const wrongPairs = others.slice(0, 3).map((o) => `${g.n} - ${o.s}`);
        if (!setOk([correct, ...wrongPairs])) continue;
        push(out, `다음 중 그룹과 데뷔곡이 바르게 짝지어진 것은?`, correct, wrongPairs, `'${g.n}'의 데뷔곡은 '${g.s}'입니다.`);
    }
    return out;
}

// ── 6) 멤버 이름 ─────────────────────────────────────────
function memberQuestions() {
    const out = [];
    const gs = G.filter((g) => Array.isArray(g.m) && g.m.length >= 2);
    const owners = new Map();   // 이름 → 그룹 목록
    gs.forEach((g) => g.m.forEach((m) => owners.set(m, [...(owners.get(m) || []), g])));
    const nonMembers = (g) => uniq(gs.filter((x) => x !== g && x.kind === g.kind).flatMap((x) => x.m)).filter((m) => !g.m.includes(m));
    // 가. 멤버가 아닌 사람
    for (const g of gs.filter((x) => x.m.length >= 3)) {
        for (let v = 0; v < (g.m.length >= 5 ? 2 : 1); v++) {
            const r = rng(hash('m1' + g.n + v));
            const cands = nonMembers(g).filter((m) => nlen(m) >= 2);
            for (let t = 0; t < 30; t++) {
                const ans = shuffle(cands, r)[0];
                const three = shuffle(g.m, r).slice(0, 3);
                if (ans && setOk([ans, ...three])) {
                    push(out, v === 0 ? `다음 중 ${g.n}의 멤버가 아닌 사람은?` : `다음 중 ${g.n} 멤버가 아닌 이름을 고르세요.`, ans, three, `정답은 '${ans}'입니다. ${g.n}의 멤버는 ${g.m.join(', ')}입니다.`);
                    break;
                }
            }
        }
    }
    // 나. 멤버인 사람
    for (const g of gs.filter((x) => x.m.length >= 3)) {
        const r = rng(hash('m2' + g.n));
        const cands = g.m.filter((m) => nlen(m) >= 2);
        const wrongPool = nonMembers(g);
        for (let t = 0; t < 30; t++) {
            const ans = shuffle(cands, r)[0];
            if (!ans) break;
            const three = shuffle(wrongPool, r).slice(0, 3);
            if (three.length === 3 && setOk([ans, ...three])) {
                push(out, `다음 중 ${g.n}의 멤버는?`, ans, three, `'${ans}'은 ${g.n}의 멤버입니다. ${g.n}의 멤버는 ${g.m.join(', ')}입니다.`);
                break;
            }
        }
    }
    // 다. 이 멤버가 속한 그룹은?
    for (const g of gs) {
        const r = rng(hash('m3' + g.n));
        const unique = g.m.filter((m) => owners.get(m).length === 1);
        for (const m of sample(unique, 3, r)) {
            const w = wrongsFrom(gs.filter((x) => x !== g && x.kind === g.kind && !x.m.includes(m)).map(label), label(g), 3, r);
            push(out, `다음 멤버가 속한 그룹은? — ${m}`, label(g), w, `'${m}'은 ${g.n}의 멤버입니다. ${g.n}의 멤버는 ${g.m.join(', ')}입니다.`);
        }
    }
    return out;
}

const desc = {
    agency:
        '좋아하는 그룹이 어느 회사 소속인지 아는 것은 팬이 되는 첫걸음입니다. 이 퀴즈는 블랙핑크, 트와이스, 방탄소년단, 세븐틴, 에스파, 아이브부터 선배 그룹까지 소속사 문제 100여 개를 담았고, ' +
        '그룹의 소속사를 맞히는 문제와 "다음 중 이 회사 소속이 아닌 그룹은?" 같은 문제가 섞여 있습니다. 시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 중에서 길이를 고를 수 있습니다. ' +
        '소속사는 활동하는 동안 바뀔 수 있어서, 문제와 해설은 널리 알려진 공식 기준으로 적었고 공식 채널의 최신 정보와 다를 수 있습니다. 문제를 풀고 나면 같은 회사 선후배 그룹을 함께 떠올리게 되어 ' +
        'K-POP 지도를 머릿속에 그리기 좋습니다. 틀린 문제는 해설을 읽고 다시 도전해 보세요.',
    year:
        '데뷔 연도는 그룹의 세대와 역사를 한눈에 알려 주는 정보입니다. 이 퀴즈에는 2세대부터 4세대까지, 그리고 1990년대 1세대 그룹까지 데뷔 연도 문제 100여 개가 들어 있고, ' +
        '그룹의 데뷔 연도를 맞히는 문제, "이 해에 데뷔한 그룹은?" 문제, 여러 그룹 중 가장 먼저 또는 가장 나중에 데뷔한 그룹을 고르는 비교 문제가 섞여 있습니다. 시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 ' +
        '중에서 길이를 고를 수 있어서 가볍게도, 끝까지 도전해서도 풀 수 있습니다. 해설에는 데뷔 연도를 함께 적어 두어 풀면서 K-POP의 흐름을 자연스럽게 익힐 수 있습니다. ' +
        '덕질이 깊은 사람은 실력 확인용으로, 막 입문한 사람은 공부용으로 풀어 보세요.',
    count:
        '그룹 이름은 알아도 멤버가 정확히 몇 명인지는 헷갈릴 때가 많습니다. 이 퀴즈에는 블랙핑크, 트와이스, 세븐틴, 방탄소년단, 에스파, 아이브처럼 인기 있는 그룹과 선배 그룹까지 멤버 수 문제 100여 개가 들어 있고, ' +
        '그룹의 멤버 수를 맞히는 문제, "멤버가 N명인 그룹은?" 문제, 여러 그룹 중 멤버 수가 가장 많거나 적은 그룹을 고르는 비교 문제가 섞여 있습니다. 시작할 때 5문제부터 100문제까지 길이를 고를 수 있습니다. ' +
        '멤버 수는 활동 중에 바뀌는 그룹도 있어서, 문제와 해설은 널리 알려진 공식 구성 기준으로 적었고 데뷔 때와 달라진 그룹은 해설에 그 사실을 덧붙였습니다. 풀고 난 뒤에는 공식 채널에서 최신 정보를 확인해 보세요.',
    fandom:
        '좋아하는 가수가 생기면 가장 먼저 외우게 되는 것이 바로 공식 팬덤 이름입니다. 이 퀴즈에는 방탄소년단의 아미, 블랙핑크의 블링크, 트와이스의 원스를 비롯해 선배 그룹과 신인 그룹의 팬덤 이름 문제 100여 개가 담겨 있고, ' +
        '그룹의 팬덤을 맞히는 문제, 팬덤 이름을 보고 어느 그룹인지 맞히는 문제, 가수와 팬덤이 바르게 짝지어진 것을 고르는 문제가 섞여 있습니다. 시작할 때 5문제부터 100문제까지 길이를 고를 수 있습니다. ' +
        '정답을 고르면 그룹의 데뷔 연도 같은 짧은 설명이 함께 나옵니다. 덕질을 오래 한 사람에게는 가볍게 실력을 확인하는 시간이, 이제 막 입문한 사람에게는 팬덤 문화를 익히는 시간이 됩니다. 친구와 점수를 비교해 보세요.',
    song:
        '그룹의 첫인상은 데뷔곡에서 시작됩니다. 이 퀴즈에는 방탄소년단의 No More Dream, 블랙핑크의 BOOMBAYAH, 트와이스의 Like OOH-AHH를 비롯해 1990년대부터 최근까지 데뷔곡 문제 100여 개가 들어 있고, ' +
        '그룹의 데뷔곡을 맞히는 문제, 데뷔곡을 보고 그룹을 맞히는 문제, 그룹과 데뷔곡이 바르게 짝지어진 것을 고르는 문제가 섞여 있습니다. 시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 중에서 길이를 고를 수 있습니다. ' +
        '정답을 고르면 그룹이 데뷔한 해도 함께 알려 주므로, 풀면서 K-POP의 흐름을 자연스럽게 익힐 수 있습니다. 데뷔 앨범의 타이틀곡을 기준으로 했고, 데뷔 전 싱글이나 프로젝트 곡은 포함하지 않았습니다.',
    member:
        '그룹의 멤버 이름을 정확히 아는 것은 팬의 기본 소양입니다. 이 퀴즈에는 블랙핑크, 트와이스, 방탄소년단, 세븐틴, 에스파, 아이브부터 선배 그룹까지 멤버 이름 문제 100여 개가 들어 있고, ' +
        '"이 그룹의 멤버가 아닌 사람은?", "이 그룹의 멤버는?", "이 멤버가 속한 그룹은?"처럼 세 가지 방식의 문제가 섞여 있습니다. 시작할 때 5문제부터 100문제까지 길이를 고를 수 있습니다. ' +
        '정답을 고르면 그룹의 전체 멤버가 해설에 함께 나오니 풀면서 이름을 자연스럽게 외울 수 있습니다. 멤버 구성은 활동 중에 바뀔 수 있어서 널리 알려진 공식 구성을 기준으로 적었고, 활동명이 같거나 비슷한 멤버는 헷갈리지 않도록 문제에서 제외했습니다.',
};

const cap = (arr, n = 120) => arr.slice(0, n);

export const EXTENSIONS = [
    { kind: 'quiz', title: 'K-POP 소속사 퀴즈 — 블랙핑크는 어느 회사 소속일까?', newDescription: desc.agency, add: cap(agencyQuestions()) },
    { kind: 'quiz', title: 'K-POP 데뷔 연도 퀴즈 — 빅뱅부터 IVE까지 몇 년도 데뷔?', newDescription: desc.year, add: cap(yearQuestions()) },
    { kind: 'quiz', title: 'K-POP 그룹 멤버 수 퀴즈 — 블랙핑크는 몇 명일까?', newDescription: desc.count, add: cap(countQuestions()) },
    { kind: 'quiz', title: '아이돌 팬덤 이름 퀴즈 — 아미, 블링크, 원스의 주인은?', newDescription: desc.fandom, add: cap(fandomQuestions()) },
    { kind: 'quiz', title: 'K-POP 데뷔곡 퀴즈 — 이 그룹의 데뷔곡은 무엇일까?', newDescription: desc.song, add: cap(songQuestions()) },
    { kind: 'quiz', title: 'K-POP 멤버 이름 퀴즈 — 이 그룹의 멤버가 아닌 사람은?', newDescription: desc.member, add: cap(memberQuestions()) },
];
