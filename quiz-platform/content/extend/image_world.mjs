// 세계 명소 줌 아웃 퀴즈를 10문제 → 100문제 안팎으로 늘린다. 사진은 위키미디어 커먼즈의 CC 사진이며, 출처는 문제 해설에 적는다(uploaded.json).
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { imageRows } from './_image_rows.mjs';

const dir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected');
const load = (f) => (existsSync(join(dir, f)) ? JSON.parse(readFileSync(join(dir, f), 'utf8')) : []);
// 기존 문제와 같은 표기로 맞춰 중복을 막는다.
// '국회'가 들어간 이름은 제외어라 쓸 수 없어 다른 이름으로 바꾼다.
const RENAME = { '기자 피라미드': '기자의 피라미드', '런던 국회의사당': '웨스트민스터 궁전', '부다페스트 국회의사당': '부다페스트 의사당' };
const POINT = { 킬리만자로: { x: 50, y: 35 }, 도쿄타워: { x: 45, y: 40 }, 마터호른: { x: 50, y: 40 }, 후지산: { x: 50, y: 55 }, 'CN타워': { x: 50, y: 40 } };
const items = load('img_world/uploaded.json').map((u) => ({ answer: RENAME[u.name] || u.name, image_url: u.image_url, credit: u.credit }));

export const EXTENSIONS = [
    {
        kind: 'quiz',
        title: '세계 명소 줌 아웃 퀴즈 — 확대된 한 장면으로 어디인지 맞혀 보세요',
        newDescription:
            '에펠탑이나 콜로세움 같은 세계적인 명소도 사진을 아주 크게 확대한 한 장면만 보면 어디인지 바로 떠오르지 않습니다. 이 퀴즈는 세계 여러 나라의 명소 사진 100장 안팎을 처음에는 크게 확대한 모습으로 보여 주고, 시간이 지날수록 사진이 점점 넓게 보이는 타임어택 방식입니다. ' +
            '빨리 맞힐수록 점수를 더 받고, 네 개의 보기 가운데 장소 이름을 고르면 됩니다. 유럽의 성당과 궁전, 아시아의 사원과 탑, 아메리카의 고대 유적과 폭포, 중동과 아프리카의 명소, 대도시의 상징적인 건축물까지 다양하게 담았습니다. ' +
            '시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 중에서 길이를 고를 수 있습니다. 정답을 고르면 장소 이름과 함께 사진을 찍은 사람과 라이선스(CC0, 퍼블릭 도메인, CC BY, CC BY-SA)가 해설로 나옵니다. ' +
            '사진은 위키미디어 커먼즈 등에 공개된 자료이고, 사진마다 출처를 밝혔습니다. 여행 계획을 세우기 전에 가 보고 싶은 곳을 찾아보거나, 친구와 누가 더 많은 명소를 알아보는지 겨뤄 보세요.',
        add: imageRows(items, { prompt: '이곳은 어디일까요?', reveal: (it) => POINT[it.answer] || { x: 50, y: 50 } }),
    },
];
