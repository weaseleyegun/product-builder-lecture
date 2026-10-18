// 한국 음식 사진 줌 인 퀴즈를 10문제 → 100문제 안팎으로 늘린다. 사진은 한국 음식 월드컵용으로 모아 둔 CC 사진을 재사용한다(uploaded.json).
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { imageRows } from './_image_rows.mjs';

const dir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected');
const load = (f) => (existsSync(join(dir, f)) ? JSON.parse(readFileSync(join(dir, f), 'utf8')) : []);
const items = [...load('wc_food/uploaded.json'), ...load('img_koreafood2/uploaded.json')].map((u) => ({ answer: u.name, image_url: u.image_url, credit: u.credit }));

export const EXTENSIONS = [
    {
        kind: 'quiz',
        title: '한국 음식 사진 줌 인 퀴즈 — 확대된 한 장면으로 무슨 음식?',
        newDescription:
            '비빔밥, 김치찌개처럼 매일 먹는 음식도 사진의 한 부분만 크게 확대해서 보면 의외로 헷갈립니다. 이 퀴즈는 한국 음식 사진 100장 안팎을 처음에는 아주 가까이 확대한 모습으로 보여 주고, 시간이 지날수록 점점 넓게 보여 주는 타임어택 방식입니다. ' +
            '빨리 맞힐수록 점수를 더 받고, 네 개의 보기 가운데 음식 이름을 고르면 됩니다. 찌개와 국, 면, 고기 요리, 해산물, 분식과 길거리 간식, 전과 반찬, 전통 간식까지 폭넓게 담았습니다. ' +
            '시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 중에서 길이를 고를 수 있습니다. 정답을 고르면 음식 이름과 함께 사진을 찍은 사람과 라이선스(CC0, 퍼블릭 도메인, CC BY, CC BY-SA)가 해설로 나옵니다. ' +
            '사진은 위키미디어 커먼즈 등에 공개된 자료이고, 사진마다 출처를 밝혔습니다. 한식을 좋아하는 사람은 물론 외국인 친구에게 한국 음식을 소개할 때도 쓸 수 있습니다.',
        add: imageRows(items, { prompt: '이 음식의 이름은 무엇일까요?', reveal: { x: 50, y: 50 } }),
    },
];
