import test from 'node:test';
import assert from 'node:assert';
import AnswerMatch from '../js/utils/answer-match.js';
import phon from '../js/data/phon-en.js';

// 브라우저에서는 js/data/phon-en.js 가 window.AnswerMatchPhon 으로 올라온다. 여기서는 같은 사전을 직접 넣는다.
AnswerMatch.setPhoneticDict(phon);

const ok = (input, correct, pool) => assert.strictEqual(AnswerMatch.isCorrect(input, correct, undefined, pool), true, `"${input}" should match "${correct}"`);
const no = (input, correct, pool) => assert.strictEqual(AnswerMatch.isCorrect(input, correct, undefined, pool), false, `"${input}" should NOT match "${correct}"`);

test('screenshot case: 링딩동 = Ring Ding Dong', () => {
    ok('링딩동', 'Ring Ding Dong');
    ok('링 딩 동', 'Ring Ding Dong');
    assert.strictEqual(AnswerMatch.check('링딩동', 'Ring Ding Dong').kind, 'phonetic');
});

test('common English titles written in Hangul', () => {
    ok('다이너마이트', 'Dynamite');
    ok('버터', 'Butter');
    ok('하입보이', 'Hype Boy');
    ok('하이프 보이', 'Hype Boy');
    ok('라일락', 'Lilac');
    ok('러브 다이브', 'Love Dive');
    ok('킬 디스 러브', 'Kill This Love');
    ok('넥스트 레벨', 'Next Level');
    ok('슈퍼샤이', 'Super Shy');
    ok('쓰루 더 나이트', 'Through the Night');
    ok('오엠지', 'OMG');
    ok('게임', 'Game');
    ok('쌩스', 'Thanks');          // ㅇ 받침 뒤 ㅋ 생략
    ok('라이프 고즈 온', 'Life Goes On');
    ok('베이비', 'Baby');
    ok('나루토', 'Naruto');
});

test('a Korean title that is an English abbreviation can still need an alias', () => {
    ok('아파트', 'APT.');   // 발음 규칙이 아니라 별명 표로 인정
});

test('the Hangul reading is also accepted for the full song-title form with a parenthetical', () => {
    ok('링딩동', 'Ring Ding Dong (링딩동)');
    ok('링딩동', 'Ring Ding Dong (SHINee)');
});

test('wrong answers are still wrong', () => {
    no('링딩동', 'Dynamite');
    no('버터', 'Dynamite');
    no('다이너마이츠', '다이너마이트');       // 한글 정답끼리는 철자 오타를 봐주지 않는다
    no('돼', '되');
    no('되', '돼');
    no('아이유', 'IU 아님');
    no('비트', 'Bad');                        // 자음 뼈대는 같아도 모음이 다르면 다른 낱말
    no('배드', 'Beat');
    no('링', 'Ring Ding Dong');               // 한 글자
    no('링딩', 'Ring Ding Dong');             // 낱말 하나만 쓴 입력은 줄임말 규칙의 몫이지 발음 규칙이 아니다
    no('오이', 'Ring Ding Dong');
});

test('input containing Latin letters is not judged phonetically', () => {
    no('링ding동', 'Ring Ding Dong');
});

test('titles that share a consonant skeleton are told apart by vowels, or rejected when they cannot be', () => {
    const pool = ['Hello', 'Halo', 'Beat', 'Bad'];
    ok('헬로', 'Hello', pool);
    no('헬로', 'Halo', pool);
    ok('헤일로', 'Halo', pool);
    no('헤일로', 'Hello', pool);
    ok('비트', 'Beat', pool);
    ok('배드', 'Bad', pool);
    no('비트', 'Bad', pool);
});

test('Hangul-only answers are never judged phonetically', () => {
    no('스파이시', '스파이씨');
    no('블랙핑크', '블랙핑그');
});

// 2026-12-15 영어 제목 2,029개의 한글 표기 실패 분석에서 나온, 실제로 흔한 표기들
test('titles with a single consonant are matched when every vowel fits', () => {
    ok('보이', 'Boy');
    ok('파이어', 'Fire');
    ok('이지', 'Easy');
    ok('고 어웨이', 'Go Away');
    no('바이', 'Boy');                        // 모음이 하나라도 다르면 아니다
    no('파이', 'Fire', ['Fire', 'Pie']);
});

test('a final z/s sound and a dropped plural s', () => {
    ok('히트 웨이브', 'Heat Waves');           // 사용자 요청 사례
    ok('히트 웨이브스', 'Heat Waves');
    ok('배드 뉴스', 'Bad News');
    ok('애니멀스', 'Animals');
    ok('더 힐스', 'The Hills');
    no('히트 웨이브', 'Heat Waves', ['Heat Waves', 'Heat Wave']);   // 같은 퀴즈에 단수형 곡이 있으면 가릴 수 없다
});

test('ts written as 츠', () => {
    ok('잇츠 오버', "It's Over");
    ok('러브 바이츠', 'Love Bites');
    ok('배드 해비츠', 'Bad Habits');
});

test('an added 이 after a final j/sh sound, and 르 before a consonant', () => {
    ok('오렌지', 'Orange');
    ok('푸시 푸시', 'Push Push');
    ok('대시', 'DASH');
    ok('런던 브릿지', 'London Bridge');
    ok('카르마', 'Karma');
    ok('오르비트', 'Orbit');
});

test('titles mixing dictionary words with unknown words keep matching', () => {
    ok('러브 킬라', 'Love Killa');
    ok('홀라백 걸', 'Hollaback Girl');
    ok('프린세스 모노노케', 'Princess Mononoke');
});

test('ow as 오우, and r-colored vowels as 오어 / 아이어', () => {
    ok('스노우', 'Snow');
    ok('백 포 모어', 'Back for More');
    ok('본 파이어', 'Born Fire');
});

test('the new rules do not accept other words', () => {
    no('보이', 'Bye');
    no('오렌지', 'Orbit');
    no('카르마', 'Karaoke');
    no('아폴로지', 'Applause');
    no('비너', 'Venus');                      // 끝의 s 는 사전의 복수형일 때만 생략할 수 있다
    no('보너', 'Bonus');
    no('러브 바이츠', 'Love Bites', ['Love Bites', 'Love Bits']);
    no('머라이어 캐리', 'All I Want for Christmas Is You');  // 가수 이름은 정답이 아니다
});
