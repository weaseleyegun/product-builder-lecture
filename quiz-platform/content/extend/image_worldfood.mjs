// 세계 음식 사진 줌 인 퀴즈를 10문제 → 100문제 안팎으로 늘린다. 사진은 위키미디어 커먼즈·Openverse 의 CC 사진이며, 출처는 문제 해설에 적는다(uploaded.json).
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { imageRows } from './_image_rows.mjs';

const dir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected');
const load = (f) => (existsSync(join(dir, f)) ? JSON.parse(readFileSync(join(dir, f), 'utf8')) : []);
// 기존 문제(피자·스시·파스타·타코·햄버거·라멘·팟타이·크루아상·딤섬·파에야)와 겹치는 요리는 뺀다.
const SKIP = new Set(['초밥', '빠에야', '감자튀김', '소바']);   // 소바 사진은 도시락 속 면이라 정답이 모호해 뺀다
const RENAME = { 또르띠아: '스페인 오믈렛' };
const items = load('img_worldfood2/uploaded.json')
    .filter((u) => !SKIP.has(u.name))
    .map((u) => ({ answer: RENAME[u.name] || u.name, image_url: u.image_url, credit: u.credit }));

export const EXTENSIONS = [
    {
        kind: 'quiz',
        title: '세계 음식 사진 줌 인 퀴즈 — 확대된 한 장면으로 무슨 요리?',
        newDescription:
            '피자와 스시, 타코와 딤섬처럼 익숙한 요리도 사진의 한 부분만 크게 확대해서 보면 의외로 헷갈립니다. 이 퀴즈는 세계 여러 나라의 요리 사진 100장 안팎을 처음에는 아주 가까이 확대한 모습으로 보여 주고, 시간이 지날수록 점점 넓게 보여 주는 타임어택 방식입니다. ' +
            '빨리 맞힐수록 점수를 더 받고, 네 개의 보기 가운데 요리 이름을 고르면 됩니다. 이탈리아와 프랑스 같은 유럽 요리, 일본·중국·태국·베트남의 아시아 요리, 인도와 중동의 요리, 멕시코와 스페인의 요리, 미국식 간식과 디저트까지 폭넓게 담았습니다. ' +
            '시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 중에서 길이를 고를 수 있습니다. 정답을 고르면 요리 이름과 함께 사진을 찍은 사람과 라이선스(CC0, 퍼블릭 도메인, CC BY, CC BY-SA)가 해설로 나옵니다. ' +
            '사진은 위키미디어 커먼즈 등에 공개된 자료이고, 사진마다 출처를 밝혔습니다. 여행 가기 전에 먹어 볼 음식을 미리 눈에 익히거나, 친구와 누가 더 많은 요리를 알아보는지 겨뤄 보세요.',
        add: imageRows(items, { prompt: '이 음식의 이름은 무엇일까요?', reveal: { x: 50, y: 50 } }),
    },
];
