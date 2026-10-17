// balance_sets.mjs - 밸런스 게임 세트 정의.
// 선택지의 사진은 collect_images.mjs 로 모은 후보 중 눈으로 고른 것: src = [폴더, 후보 라벨, 후보 번호]  (collected/<폴더>/candidates.json)
// 빌드: node scripts/build_balance.mjs preview|submit [--only=slug]

const o = (id, label, src) => ({ id, label, src });

export const SETS = [
    {
        slug: 'food-balance',
        title: '음식 밸런스 게임 — 치킨 vs 피자, 짜장면 vs 짬뽕',
        description:
            '후라이드냐 양념이냐, 짜장면이냐 짬뽕이냐. 한 번쯤 친구와 끝장 토론을 해 본 메뉴 대결을 사진 두 장으로 골라 보세요. ' +
            '고른 뒤에는 다른 사람들이 어느 쪽을 더 많이 선택했는지 퍼센트로 바로 확인할 수 있고, 마지막에는 내 입맛이 다수와 얼마나 비슷한지 알려 드려요. ' +
            '마지막 문제에서는 무인도에 가져갈 음식 세 가지를 골라 보세요. 사진은 모두 CC 라이선스로 공개된 이미지이며 출처는 페이지 아래에서 볼 수 있습니다.',
        questions: [
            { prompt: '치킨은 역시 이 쪽이죠?', options: [o('a', '후라이드', ['balance_food', '치킨', 0]), o('b', '양념', ['balance_food', '치킨', 1])] },
            { prompt: '평생 하나만 먹어야 한다면?', options: [o('a', '치킨', ['balance_food', '치킨', 9]), o('b', '피자', ['balance_food', '피자', 8])] },
            { prompt: '중국집에서 딱 하나만 고른다면?', options: [o('a', '짜장면', ['balance_food', '짜장면', 0]), o('b', '짬뽕', ['balance_food', '짬뽕', 2])] },
            { prompt: '출출한 밤, 야식으로 땡기는 건?', options: [o('a', '라면', ['balance_food', '라면', 0]), o('b', '떡볶이', ['balance_food', '떡볶이', 6])] },
            { prompt: '고기 파티에서 먼저 굽고 싶은 건?', options: [o('a', '삼겹살', ['balance_food', '삼겹살', 0]), o('b', '소고기구이', ['balance_food', '소고기구이', 3])] },
            { prompt: '더운 날 먹는 냉면은?', options: [o('a', '물냉면', ['balance_food', '냉면', 8]), o('b', '비빔냉면', ['balance_food', '냉면', 0])] },
            { prompt: '간단하게 한 끼, 하나만 고른다면?', options: [o('a', '김밥', ['balance_food', '김밥', 0]), o('b', '초밥', ['balance_food', '초밥', 1])] },
            { prompt: '계절 상관없이 마시는 커피는?', options: [o('a', '얼죽아 (차가운 커피)', ['balance_food', '아이스커피', 6]), o('b', '뜨아 (따뜻한 커피)', ['balance_food', '따뜻한커피', 8])] },
            {
                prompt: '무인도에 가져갈 음식 세 가지만 고르세요',
                pickCount: 3,
                options: [
                    o('a', '치킨', ['balance_food', '치킨', 0]), o('b', '피자', ['balance_food', '피자', 8]), o('c', '라면', ['balance_food', '라면', 0]),
                    o('d', '떡볶이', ['balance_food', '떡볶이', 6]), o('e', '초밥', ['balance_food', '초밥', 1]), o('f', '햄버거', ['balance_food', '햄버거', 1]),
                ],
            },
        ],
    },
    {
        slug: 'taste-balance',
        title: '취향 밸런스 게임 — 바다 vs 산, 고양이 vs 강아지',
        description:
            '바다와 산, 여름과 겨울, 고양이와 강아지처럼 취향이 갈리는 질문 열 가지를 사진으로 골라 보세요. 정답은 없고 선택만 있어요. ' +
            '답을 고르면 다른 사람들은 무엇을 골랐는지 비율이 바로 나오고, 끝나면 내 취향이 다수에 가까운지 개성파인지 알려 드립니다. ' +
            '사진은 모두 CC 라이선스로 공개된 이미지이며 출처는 페이지 아래에서 확인할 수 있습니다.',
        questions: [
            { prompt: '여행을 떠난다면 어디로?', options: [o('a', '바다', ['balance_life', '바다', 0]), o('b', '산', ['balance_life', '산', 7])] },
            { prompt: '더 좋아하는 계절은?', options: [o('a', '여름', ['balance_life', '여름', 5]), o('b', '겨울', ['balance_life', '겨울', 2])] },
            { prompt: '같이 살고 싶은 반려동물은?', options: [o('a', '고양이', ['balance_life', '고양이', 3]), o('b', '강아지', ['balance_life', '강아지', 5])] },
            { prompt: '나는 어느 쪽 사람?', options: [o('a', '아침형 인간', ['balance_life', '해돋이', 3]), o('b', '올빼미형 인간', ['balance_life', '야경', 5])] },
            { prompt: '평생 한 곳에서 산다면?', options: [o('a', '도시', ['balance_life', '도시', 0]), o('b', '시골', ['balance_rural', '시골', 3])] },
            { prompt: '휴가를 보낸다면?', options: [o('a', '캠핑', ['balance_life', '캠핑', 8]), o('b', '호캉스', ['balance_life', '호캉스', 2])] },
            { prompt: '하루 종일 보내고 싶은 날씨는?', options: [o('a', '비 오는 날', ['balance_life', '비', 4]), o('b', '맑은 날', ['balance_life', '맑음', 1])] },
            { prompt: '쉬는 날 집에서는?', options: [o('a', '책 읽기', ['balance_life', '독서', 4]), o('b', '영화 보기', ['balance_life', '영화관', 2])] },
            { prompt: '하루를 시작하는 음료는?', options: [o('a', '커피', ['balance_food', '따뜻한커피', 5]), o('b', '차', ['balance_life', '차', 6])] },
            {
                prompt: '여행 가서 꼭 하고 싶은 것 두 가지는?',
                pickCount: 2,
                options: [
                    o('a', '맛집 탐방', ['balance_life', '시장음식', 6]), o('b', '풍경 감상', ['balance_rural', '풍경', 9]),
                    o('c', '쇼핑', ['balance_life', '쇼핑', 0]), o('d', '푹 쉬기', ['balance_life', '휴식', 0]),
                ],
            },
        ],
    },
];
