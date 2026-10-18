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
