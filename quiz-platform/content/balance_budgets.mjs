// balance_budgets.mjs - '예산 조합' 밸런스 게임: 칸(행)마다 가격대(tiers)별 선택지가 하나씩 있고, 칸마다 하나씩 골라 합계를 예산에 맞춘다.
//   mode 'exact' = 합계가 예산과 정확히 같아야 확정("전부 소진할 것"), 'max' = 예산 이하면 확정.
//   사진: U(폴더, 이름, 라벨) = collected/<폴더>/uploaded.json 에 올려 둔 사진을 다시 쓴다 / C(폴더, 후보 라벨, 번호, 표시 이름) = collected/<폴더>/candidates.json 의 후보(새로 올림)
//   사진이 없는 칸은 글자 카드로 나온다.
// 빌드: node scripts/build_balance.mjs preview|submit --only=<slug>

const U = (dir, name, label) => ({ label: label || name, src: { up: [dir, name] } });
const C = (dir, cand, idx, label) => ({ label, src: [dir, cand, idx] });
const T = (label) => ({ label });   // 글자 카드
const IDS = 'abcdef';
// 한 행: 행 이름, 그 세트의 가격대(tiers), 가격대 순서대로 칸 내용
const row = (name, tiers, cells) => ({ prompt: name, options: cells.map((c, i) => ({ id: IDS[i], label: c.label, cost: tiers[i], ...(c.src ? { src: c.src } : {}) })) });

const TRAVEL = [50, 100, 150];
const FOOD = [5000, 10000, 20000];
const SPEC = [50, 70, 90];

export const BUDGET_SETS = [
    {
        slug: 'travel-budget',
        kind: 'budget',
        title: '여행 패키지 짜기 — 300만 원을 전부 쓸 것',
        description:
            '비행기는 어떤 좌석으로, 잠은 어디에서, 밥은 무엇을, 낮에는 무엇을 할까요? 항공·숙소·식사·액티비티 네 칸에서 50만·100만·150만 원짜리를 하나씩 골라 예산 300만 원을 정확히 다 써야 확정할 수 있어요. ' +
            '좌석을 올리면 다른 칸을 줄여야 하는 현실 감각 그대로입니다. 확정하면 칸마다 다른 사람들이 어떤 선택을 했는지 퍼센트가 나오고, 가장 많이 고른 조합 TOP 3와 나와 똑같이 고른 사람 수도 알려 드려요. ' +
            '사진은 모두 CC 라이선스로 공개된 이미지이며 출처는 페이지 아래에서 볼 수 있습니다.',
        rules: { budget: 300, mode: 'exact', unit: '만 원', tiers: TRAVEL },
        questions: [
            row('항공 좌석', TRAVEL, [C('bud_travel', '이코노미석', 2, '이코노미석'), C('bud_travel', '비즈니스석', 0, '비즈니스석'), C('bud_travel', '퍼스트클래스', 0, '퍼스트클래스')]),
            row('숙소', TRAVEL, [C('bud_travel', '호스텔', 0, '호스텔 도미토리'), C('bud_travel', '비즈니스호텔', 0, '비즈니스 호텔'), C('bud_travel', '리조트빌라', 0, '프라이빗 풀빌라')]),
            row('식사', TRAVEL, [C('bud_travel', '길거리음식', 0, '야시장 길거리 음식'), C('bud_travel', '레스토랑', 2, '분위기 좋은 레스토랑'), C('bud_travel', '파인다이닝', 6, '파인 다이닝 코스')]),
            row('액티비티', TRAVEL, [C('bud_travel', '시티투어', 5, '골목 산책 투어'), C('bud_travel', '놀이공원', 6, '테마파크 자유이용'), C('bud_travel', '열기구', 4, '열기구 투어')]),
        ],
    },
    {
        slug: 'food-budget',
        kind: 'budget',
        title: '한 끼 코스 짜기 — 5만 원을 전부 쓸 것',
        description:
            '메인, 사이드, 음료, 후식 네 칸에서 5천 원·1만 원·2만 원짜리를 하나씩 골라 오늘의 한 끼를 완성해 보세요. 합계가 정확히 5만 원이 되어야 확정할 수 있어서, 메인에 힘을 주면 후식을 포기해야 하고 음료를 아끼면 사이드가 푸짐해져요. ' +
            '확정하면 칸마다 다른 사람들이 무엇을 골랐는지 퍼센트로 바로 보여 주고, 가장 인기 있는 코스 조합 TOP 3도 알려 드립니다. 사진은 모두 CC 라이선스 또는 퍼블릭 도메인 이미지이며 출처는 페이지 아래에서 볼 수 있어요.',
        rules: { budget: 50000, mode: 'exact', unit: '원', tiers: FOOD },
        questions: [
            row('메인', FOOD, [C('balance_food', '김밥', 0, '김밥'), U('wc_food', '제육볶음'), U('img_worldfood2', '스테이크')]),
            row('사이드', FOOD, [U('wc_food', '어묵'), U('wc_food', '해물파전'), U('wc_food', '보쌈')]),
            row('음료', FOOD, [C('balance_life2', '콜라', 1, '콜라'), C('balance_life2', '맥주', 0, '생맥주'), C('bud_travel', '와인', 2, '와인 한 잔')]),
            row('후식', FOOD, [C('balance_debate', '붕어빵', 1, '붕어빵'), U('img_worldfood2', '치즈케이크'), U('wc_food', '팥빙수')]),
        ],
    },
    {
        slug: 'spec-budget',
        kind: 'budget',
        title: '내 몸 스펙 배분 — 총 210점으로 키·몸무게·체력 맞추기',
        description:
            '키도 크고, 몸도 날씬하고, 체력도 철인이면 좋겠지만 점수는 딱 210점뿐이에요. 키, 몸무게, 체력 세 칸에서 50점·70점·90점짜리를 하나씩 골라 합계를 정확히 210점으로 맞춰야 확정할 수 있습니다. ' +
            '어디에 몰아주고 어디를 포기할지가 취향을 그대로 드러내요. 확정하면 칸마다 다른 사람들이 어떤 점수를 줬는지 퍼센트로 나오고, 가장 많이 고른 스펙 조합 TOP 3와 나와 같은 조합을 고른 사람 수도 알려 드립니다. 재미로 즐기는 게임이며 특정 체형을 평가하려는 것이 아닙니다.',
        rules: { budget: 210, mode: 'exact', unit: '점', tiers: SPEC },
        questions: [
            row('키 (신장)', SPEC, [T('165cm'), T('175cm'), T('185cm')]),
            row('몸무게 (체형)', SPEC, [T('푸근한 체형'), T('표준 체형'), T('슬림 모델 체형')]),
            row('체력', SPEC, [T('계단 오르면 숨참'), T('러닝 5km 거뜬'), T('철인3종 완주')]),
        ],
    },
];
