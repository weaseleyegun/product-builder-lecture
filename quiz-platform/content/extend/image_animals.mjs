// 동물 사진 모자이크 퀴즈를 10문제 → 100문제 안팎으로 늘린다. 사진은 위키미디어 커먼즈·Openverse 의 CC 사진이며, 출처는 문제 해설에 적는다(uploaded.json).
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { imageRows } from './_image_rows.mjs';

const dir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected');
const load = (f) => (existsSync(join(dir, f)) ? JSON.parse(readFileSync(join(dir, f), 'utf8')) : []);
// 한 글자 이름(소·말·양·게)은 정답으로 쓸 수 없고 '고양이'는 일반 단어로 막혀 있어, 이름을 바꾸거나 제외한다.
const RENAME = { 닭: '수탉', 고양이: '집고양이' };
const items = [...load('img_animals/uploaded.json'), ...load('img_animals2/uploaded.json')]
    .map((u) => ({ answer: RENAME[u.name] || u.name, image_url: u.image_url, credit: u.credit }))
    .filter((i) => i.answer.length >= 2);

export const EXTENSIONS = [
    {
        kind: 'quiz',
        title: '동물 사진 모자이크 퀴즈 — 흐릿한 사진 속 동물의 이름은?',
        newDescription:
            '코끼리와 기린처럼 누구나 아는 동물도 사진이 네모 조각으로 흐릿하게 가려져 있으면 의외로 헷갈립니다. 이 퀴즈는 동물 사진 100장 안팎을 처음에는 큼직한 모자이크로 보여 주고, 시간이 지날수록 사진이 저절로 점점 선명해지는 타임어택 방식입니다. ' +
            '빨리 맞힐수록 점수를 더 받고, 네 개의 보기 가운데 동물 이름을 고르면 됩니다. 초원의 대형 동물, 숲과 산의 동물, 바다와 강의 동물, 새와 곤충, 반려동물과 농장 동물까지 폭넓게 담았습니다. ' +
            '시작할 때 5문제, 10문제, 20문제, 50문제, 100문제 중에서 길이를 고를 수 있습니다. 정답을 고르면 동물 이름과 함께 사진을 찍은 사람과 라이선스(CC0, 퍼블릭 도메인, CC BY, CC BY-SA)가 해설로 나옵니다. ' +
            '사진은 위키미디어 커먼즈 등에 공개된 자료이고, 사진마다 출처를 밝혔습니다. 동물원에 가기 전 아이와 함께 복습하거나, 친구와 누가 더 빨리 알아보는지 겨뤄 보세요.',
        add: imageRows(items, { prompt: '이 동물의 이름은 무엇일까요?' }),
    },
];
