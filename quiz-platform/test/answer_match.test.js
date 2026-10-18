import test from 'node:test';
import assert from 'node:assert';
import AnswerMatch from '../js/utils/answer-match.js';

const ok = (input, correct, extra, pool) => assert.strictEqual(AnswerMatch.isCorrect(input, correct, extra, pool), true, `"${input}" should match "${correct}"`);
const no = (input, correct, extra, pool) => assert.strictEqual(AnswerMatch.isCorrect(input, correct, extra, pool), false, `"${input}" should NOT match "${correct}"`);
const kind = (input, correct) => AnswerMatch.check(input, correct).kind;

test('abbreviation from the screenshot: 나히아 = 나의 히어로 아카데미아', () => {
    ok('나히아', '나의 히어로 아카데미아');
    assert.strictEqual(kind('나히아', '나의 히어로 아카데미아'), 'alias');   // 별명 표에도 있어 alias 로 먼저 잡힌다
    ok('히로아카', '나의 히어로 아카데미아');
});

test('word-initial abbreviations are derived without a table', () => {
    ok('소아온', '소드 아트 온라인');
    ok('귀칼', '귀멸의 칼날');
    ok('진거', '진격의 거인');
    ok('스키즈', '스트레이 키즈');
    ok('체맨', '체인소 맨');
    ok('빈사', '빈란드 사가');
    ok('센치', '센과 치히로의 행방불명');
    ok('너이름은', '너의 이름은');
    ok('하움성', '하울의 움직이는 성');
    ok('약네', '약속의 네버랜드');
    ok('블클', '블랙 클로버');
    ok('ld', 'Love Dive');
    ok('re제로', 'Re:제로부터 시작하는 이세계 생활');
    assert.strictEqual(kind('귀칼', '귀멸의 칼날'), 'alias');
    assert.strictEqual(kind('소아온', '소드 아트 온라인'), 'alias');
    assert.strictEqual(kind('체맨', '체인소 맨'), 'initials');
    assert.strictEqual(kind('귀멸칼날', '귀멸의 칼날'), 'initials');   // 단어마다 앞부분을 길게 가져와도 된다
});

test('long single-word titles can be shortened from the front', () => {
    ok('투바투', '투모로우바이투게더');
    ok('나혼렙', '나 혼자만 레벨업');
    ok('스파패', '스파이패밀리');
    no('스패', '스파이패밀리');   // 띄어쓰기 없이 붙은 제목은 3글자 이상만 (스파이 패밀리처럼 띄어 쓰면 '스패'도 인정)
    ok('스패', '스파이 패밀리');
});

test('existing behaviour is kept: spacing, case, punctuation, parentheses, 2+ char substrings', () => {
    ok('나의히어로아카데미아', '나의 히어로 아카데미아');
    ok('NARUTO', 'naruto');
    ok('하이큐', '하이큐!!');
    ok('너의 이름은', '너의 이름은.');
    ok('갓세븐', '갓세븐(GOT7)');
    ok('GOT7', '갓세븐(GOT7)');
    ok('아이들', '(여자)아이들((G)I-DLE)');
    ok('히어로', '나의 히어로 아카데미아');
    ok('블랙 핑크', '블랙핑크');
    ok('jyp', 'JYP엔터테인먼트');
    ok('SM', 'SM엔터테인먼트');
});

test('numbers and years need the same number, with or without a unit', () => {
    ok('4', '4명');
    ok('4명', '4명');
    ok('2012', '2012');
    ok('2012년', '2012');
    ok('1996', '1996년');
    ok('119', '119');
    no('1', '11명');
    no('20', '2012');
    no('12', '2012');
    no('5', '4명');
    no('4개', '4명');
    no('1944', '1945년');
});

test('wrong answers stay wrong', () => {
    no('나루토', '나의 히어로 아카데미아');
    no('나아', '나의 히어로 아카데미아');         // 가운데 단어를 건너뛴 입력은 인정하지 않는다
    no('히아', '나의 히어로 아카데미아');         // 첫 단어를 건너뛴 입력도 마찬가지
    ok('나히', '나의 히어로 아카데미아');         // 뒤 단어를 생략하는 것은 허용
    no('원피스', '나루토');
    no('나', '나의 히어로 아카데미아');           // 1글자
    no('', '나의 히어로 아카데미아');
    no('   ', '나의 히어로 아카데미아');
    no('뉴스', '뉴진스');                         // 3글자 이하 제목에는 줄임말 규칙을 쓰지 않는다
    no('아유', '아이유');
    no('스키', '스파이 패밀리');
    no('블리치', '블랙 클로버');
    no('귀멸의 칼', '주술회전');
    no('주회전', '주술회전');                     // 4글자 제목은 별명 표에 있는 것만(주회)
    ok('주회', '주술회전');
});

test('sentences and long answers are not matched by sparse initials', () => {
    no('감빨', '감기가 빨리 나으면 좋겠다 오늘도 정말 많이');   // 5단어 이상은 단어 3개 이상 써야 한다
    no('감기', '고양이가 새끼를 낳았다');
});

test('per-question aliases are honoured', () => {
    ok('오시노코', '최애의 아이');
    ok('우리끼리', '아무 제목', ['우리끼리']);
    no('우리끼리', '아무 제목');
});

test('normalize ignores width, case and symbols', () => {
    assert.strictEqual(AnswerMatch.normalize('Ｈｕｎｔｅｒ×Ｈｕｎｔｅｒ!!'), 'hunterhunter');
    ok('헌터헌터', '헌터×헌터');
    ok('헌헌', '헌터×헌터');
});

test('an input that equals ANOTHER answer of the same quiz is never forgiven as an abbreviation or partial match', () => {
    const pool = ['Genie', 'Gee', 'Starboy', 'Stay', '나루토', '나루토 질풍전', '드래곤볼', '드래곤볼 Z', 'Love', 'L.O.V.E'];
    no('Gee', 'Genie', undefined, pool);
    no('Stay', 'Starboy', undefined, pool);
    ok('Gee', 'Gee', undefined, pool);
    no('나루토', '나루토 질풍전', undefined, pool);
    ok('나루토 질풍전', '나루토 질풍전', undefined, pool);
    ok('나루토', '나루토', undefined, pool);
    no('드래곤볼', '드래곤볼 Z', undefined, pool);
    ok('드래곤볼 z', '드래곤볼 Z', undefined, pool);
    ok('드래곤볼', '드래곤볼', undefined, pool);
    no('Love', 'L.O.V.E', undefined, pool);
    no('L.O.V.E', 'Love', undefined, pool);
    ok('love', 'Love', undefined, pool);
    ok('l.o.v.e', 'L.O.V.E', undefined, pool);
    // 풀이 없으면 예전처럼 부분 일치를 허용한다
    ok('나루토', '나루토 질풍전');
    // 같은 정답이 여러 문제에 있어도(풀에 중복) 자기 자신과 충돌하지 않는다
    ok('귀칼', '귀멸의 칼날', undefined, ['귀멸의 칼날', '귀멸의 칼날', '주술회전']);
    ok('나히아', '나의 히어로 아카데미아', undefined, ['나의 히어로 아카데미아', '나루토', '원피스']);
});

test('answers that differ only by a parenthetical are the same answer (typing the plain title still works)', () => {
    const pool = ['We Are! (원피스)', 'We Are! (밀짚모자 버전)', 'Haru Haru', 'Haru Haru (하루하루)', 'KICK BACK (체인소 맨)', 'Bang Bang Bang'];
    ok('We Are!', 'We Are! (원피스)', undefined, pool);
    ok('We Are!', 'We Are! (밀짚모자 버전)', undefined, pool);
    ok('Haru Haru', 'Haru Haru (하루하루)', undefined, pool);
    ok('Haru Haru', 'Haru Haru', undefined, pool);
    ok('KICK BACK', 'KICK BACK (체인소 맨)', undefined, pool);
});
