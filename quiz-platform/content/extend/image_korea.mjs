// 한국 명소 모자이크 퀴즈를 10문제 → 80문제 안팎으로 늘린다. 사진은 위키미디어 커먼즈의 CC 사진이며, 출처는 문제 해설에 적는다(uploaded.json).
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { imageRows } from './_image_rows.mjs';

const dir = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected');
const load = (f) => (existsSync(join(dir, f)) ? JSON.parse(readFileSync(join(dir, f), 'utf8')) : []);
const items = load('img_korea/uploaded.json').map((u) => ({ answer: u.name, image_url: u.image_url, credit: u.credit }));

export const EXTENSIONS = [
    {
        kind: 'quiz',
        title: '한국 명소 모자이크 퀴즈 — 네모 조각 속 이곳은 어디?',
        newDescription:
            '경복궁, 광화문, 수원화성, 불국사, 첨성대, 성산일출봉, 해운대, 광안대교, 롯데월드타워, 북촌한옥마을처럼 국내 여행에서 자주 만나는 명소를 사진으로 알아보는 퀴즈입니다. 이 퀴즈는 한국의 명소 사진 80장 안팎을 처음에는 큼직한 네모 조각으로 가려서 보여 주고, 시간이 지날수록 사진이 저절로 점점 선명해지는 타임어택 방식입니다. ' +
            '빨리 맞힐수록 점수를 더 받고, 네 개의 보기 가운데 장소 이름을 고르면 됩니다. 서울의 궁궐과 도심, 경주와 안동의 유적, 부산과 제주의 바다, 설악산과 한라산 같은 산, 남도의 정원과 차밭, 전통 사찰과 서원까지 지역별로 골고루 담았습니다. ' +
            '시작할 때 5문제, 10문제, 20문제, 50문제 중에서 길이를 고를 수 있습니다. 정답을 고르면 장소 이름과 함께 사진을 찍은 사람과 라이선스(CC0, 퍼블릭 도메인, CC BY, CC BY-SA)가 해설로 나옵니다. ' +
            '사진은 위키미디어 커먼즈 등에 공개된 자료이고, 사진마다 출처를 밝혔습니다. 다음 주말 국내 여행지를 고르기 전에 가 보고 싶은 곳을 찾아보거나, 친구와 누가 더 많은 명소를 알아보는지 겨뤄 보세요.',
        add: imageRows(items, { prompt: '이곳은 어디일까요?' }),
    },
];
