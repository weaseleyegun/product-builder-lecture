// 명화 일부 가리기 퀴즈를 10문제 → 60문제 안팎으로 늘린다. 이미지는 위키미디어 커먼즈의 퍼블릭 도메인(저작권 보호기간이 끝난 작품) 사진이다(uploaded.json).
// 가림 상자 좌표는 collected/paint_work/masks.json — scripts/mask_sheets.mjs 로 그림 위에 격자를 겹쳐 보며 정했고 상자를 겹쳐 검증했다.
// 노골적인 누드화(올랭피아·풀밭 위의 점심 식사·우르비노의 비너스·쾌락의 정원 등)와 폭력적인 장면은 일부러 뺐다.
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { imageRows } from './_image_rows.mjs';

const dir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected');
const load = (f) => (existsSync(join(dir, f)) ? JSON.parse(readFileSync(join(dir, f), 'utf8')) : []);
const masks = load('paint_work/masks.json');
// 시신이 그려진 작품은 가벼운 퀴즈에 어울리지 않아 뺀다.
const SKIP = new Set(['니콜라스 튈프 박사의 해부학 강의', '민중을 이끄는 자유의 여신']);
const items = load('paint_work/uploaded.json').filter((u) => !SKIP.has(u.name)).map((u) => ({ answer: u.name, image_url: u.image_url, credit: u.credit }));

export const EXTENSIONS = [
    {
        kind: 'quiz',
        title: '명화 일부 가리기 퀴즈 — 검은 상자 뒤에 숨은 작품은?',
        newDescription:
            '모나리자, 별이 빛나는 밤, 진주 귀걸이를 한 소녀처럼 누구나 한 번쯤 본 명화 60점 안팎의 가장 눈에 띄는 부분을 검은 상자로 가린 채 보여 주고, 어떤 작품인지 맞히는 퀴즈입니다. 시간이 지날수록 가림 상자가 저절로 줄어들고, 빨리 맞힐수록 높은 점수(최대 100점, 시간이 다 지나면 20점)를 받습니다. ' +
            '인물의 얼굴이나 중심 장면이 가려져 있으니 구도와 색, 배경의 분위기만으로 작품을 떠올려야 합니다. 르네상스의 걸작부터 인상파, 네덜란드 황금기의 풍속화, 낭만주의와 신고전주의의 대작, 단원 김홍도와 혜원 신윤복 같은 조선 시대 그림까지 폭넓게 담았습니다. ' +
            '시작할 때 5문제, 10문제, 20문제, 50문제 중에서 길이를 고를 수 있고, 정답을 고르면 그림 전체가 공개되며 해설에서 이미지의 출처와 라이선스를 알려 줍니다. 모든 작품은 저작권 보호기간이 끝난 작품이며 이미지는 위키미디어 커먼즈에 공개된 자료입니다. 미술관에 가기 전 가볍게 풀어 보기에도 좋습니다.',
        add: imageRows(items, { prompt: '이 작품의 제목은 무엇일까요?', reveal: (it) => masks[it.answer] || { x: 50, y: 45, w: 45, h: 50 } }),
    },
];
