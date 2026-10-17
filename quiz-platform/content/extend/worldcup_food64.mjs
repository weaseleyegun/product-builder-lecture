// 한국 음식 월드컵을 8가지 → 64가지로 늘린다. 사진은 위키미디어 커먼즈 등의 CC0/퍼블릭 도메인/CC BY/CC BY-SA 이미지이고,
// 출처(작성자·라이선스·원본 링크)는 worldcups.credits 에 담겨 플레이 페이지 하단에 표시된다. (scripts/upload_picks.mjs 가 만든 uploaded.json 사용)
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const uploaded = JSON.parse(readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'collected', 'wc_food', 'uploaded.json'), 'utf8'));

export const EXTENSIONS = [
    {
        kind: 'worldcup',
        title: '한국 음식 월드컵 — 8가지 중 오늘의 메뉴는?',
        newTitle: '한국 음식 월드컵 — 64가지 중 오늘의 메뉴는?',
        newDescription:
            '비빔밥, 김치찌개, 불고기, 떡볶이처럼 누구나 좋아하는 메뉴부터 갈비탕, 감자탕, 간장게장, 막국수, 육회까지 한국 음식 64가지를 사진으로 보여 주고 두 가지씩 맞붙여 오늘 가장 먹고 싶은 메뉴를 가려내는 월드컵입니다. ' +
            '찌개와 국, 면 요리, 고기 요리, 해산물, 분식과 길거리 간식, 전과 반찬까지 종류를 골고루 담았습니다. 시작할 때 64강, 32강, 16강, 8강, 4강 중에서 원하는 강수를 고를 수 있어서 ' +
            '점심 메뉴가 고민될 때는 8강으로 1분 만에, 시간이 넉넉할 때는 64강으로 끝까지 가 볼 수 있습니다. 같은 사진이라도 그날 기분과 날씨에 따라 우승이 달라지니 친구나 가족과 각자 해 본 뒤 결과를 비교해 보세요. ' +
            '사진은 모두 CC0, 퍼블릭 도메인 또는 CC BY·CC BY-SA 라이선스로 공개된 자료이며, 작성자와 출처는 페이지 아래의 이미지 출처에서 볼 수 있습니다. 순위는 재미를 위한 것으로 음식의 맛이나 가치를 평가하지 않습니다.',
        add: uploaded.map((u) => ({ name: u.name, image_url: u.image_url })),
        credits: uploaded.map((u) => u.credit),
    },
];
