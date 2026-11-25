import test from 'node:test';
import assert from 'node:assert';
import AnswerMatch from '../js/utils/answer-match.js';
import {
    ALIAS_LIMITS, answerTitle, poolTitles, cleanAlias, validateAliasText, aliasIsRedundant, aliasConflicts, mergeAliases, applyDisplaySuffix,
} from '../src/quality/alias.js';

const opt = (id, text, isCorrect, extra = {}) => ({ id, text, isCorrect, ...extra });
const q = (id, answer, aliases) => ({
    id, answer,
    options: [opt('A', answer, true, aliases ? { aliases } : {}), opt('B', 'x - y', false), opt('C', 'x - z', false), opt('D', 'x - w', false)],
});

test('limits are the values the spec fixes', () => {
    assert.deepStrictEqual(ALIAS_LIMITS, { min: 2, max: 30, perQuestion: 8, perBatch: 200 });
});

test('answerTitle mirrors the client extractTitle (everything after the first " - ")', () => {
    assert.strictEqual(answerTitle('와다 코지 - Butter-Fly'), 'Butter-Fly');
    assert.strictEqual(answerTitle('EXO - Love Me - Remix'), 'Love Me - Remix');
    assert.strictEqual(answerTitle('2015'), '2015');
});

test('cleanAlias trims, collapses spaces and rejects unsafe or out-of-range text', () => {
    assert.strictEqual(cleanAlias(' 안녕  디지몬 '), '안녕 디지몬');
    for (const bad of ['<b>x</b>', 'a', 'x'.repeat(31), '줄\n바꿈', '탭\t문자', 42, null]) assert.strictEqual(cleanAlias(bad), null, JSON.stringify(bad));
    assert.strictEqual(cleanAlias('x'.repeat(30)), 'x'.repeat(30));
});

test('validateAliasText rejects generic and blocked words', () => {
    assert.strictEqual(validateAliasText('축구').ok, false);
    assert.strictEqual(validateAliasText('사망').ok, false);
    assert.strictEqual(validateAliasText('안녕 디지몬').ok, true);
});

test('mergeAliases adds only to the correct option, keeps other keys, dedupes by normalization and is idempotent', () => {
    const opts = [opt('A', 'X - Butter-Fly', true, { extra: 1 }), opt('B', 'X - Target', false)];
    const a = mergeAliases(opts, ['안녕 디지몬', '안녕디지몬']);
    assert.deepStrictEqual(a.added, ['안녕 디지몬']);
    assert.strictEqual(a.options[0].extra, 1);
    assert.deepStrictEqual(a.options[0].aliases, ['안녕 디지몬']);
    assert.strictEqual(a.options[1].aliases, undefined);
    const again = mergeAliases(a.options, ['안녕 디지몬']);
    assert.deepStrictEqual(again.added, []);
    assert.deepStrictEqual(again.options, a.options);
    assert.strictEqual(opts[0].aliases, undefined, 'input must not be mutated');
});

test('mergeAliases accepts options stored as a JSON string', () => {
    const json = JSON.stringify([opt('A', 'X - Y', true), opt('B', 'X - Z', false)]);
    assert.deepStrictEqual(mergeAliases(json, ['별칭입니다']).added, ['별칭입니다']);
});

test('mergeAliases throws on 0 or 2 correct options and on more than 8 aliases per question', () => {
    assert.throws(() => mergeAliases([opt('A', 'a - b', false), opt('B', 'c - d', false)], ['별칭입니다']), /no_correct_option/);
    assert.throws(() => mergeAliases([opt('A', 'a - b', true), opt('B', 'c - d', true)], ['별칭입니다']), /no_correct_option/);
    const nine = Array.from({ length: 9 }, (_, i) => `별칭${'가나다라마바사아자'[i]}${'가나다라마바사아자'[i]}`);
    assert.throws(() => mergeAliases([opt('A', 'a - b', true), opt('B', 'c - d', false)], nine), /too_many_aliases/);
});

test('aliasConflicts: another answer of the same quiz, its aliases, or a phonetic reading of it', () => {
    // Review Focus 1: 같은 퀴즈의 다른 곡 정답·별칭과 충돌하는 별칭
    const quiz = [q('q1', '와다 코지 - Butter-Fly'), q('q2', '방탄소년단 - Dynamite', ['다이나마이트'])];
    assert.deepStrictEqual(aliasConflicts('다이너마이트', 'q1', quiz), { conflict: true, with: 'Dynamite' });   // 한글 발음(발음 사전 필요)
    assert.deepStrictEqual(aliasConflicts('다이나마이트', 'q1', quiz), { conflict: true, with: 'Dynamite' });   // 다른 문제의 기존 별칭
    assert.strictEqual(aliasConflicts('디지몬 오프닝', 'q1', quiz).conflict, false);
    assert.strictEqual(aliasConflicts('다이너마이트', 'q2', quiz).conflict, false);                           // 자기 문제의 별칭이면 충돌이 아니다
});

test('aliasConflicts reads options stored as JSON strings', () => {
    const quiz = [{ ...q('q1', 'A - Butter-Fly'), options: JSON.stringify(q('q1', 'A - Butter-Fly').options) }, q('q2', 'B - Dynamite')];
    assert.strictEqual(aliasConflicts('다이너마이트', 'q1', quiz).conflict, true);
});

test('aliasIsRedundant when the own title already accepts it', () => {
    assert.strictEqual(aliasIsRedundant('엘리제', '엘리제를 위하여', ['엘리제를 위하여']), true);
    assert.strictEqual(aliasIsRedundant('안녕 디지몬', 'Butter-Fly', ['Butter-Fly']), false);
});

test('stored aliases are honoured by the real matcher (contract with js/utils/answer-match.js)', () => {
    const { options } = mergeAliases([opt('A', '와다 코지 - Butter-Fly', true), opt('B', 'x - y', false)], ['안녕 디지몬']);
    assert.strictEqual(AnswerMatch.isCorrect('안녕디지몬', answerTitle('와다 코지 - Butter-Fly'), options[0].aliases), true);
    assert.strictEqual(AnswerMatch.isCorrect('전혀 다른 곡', answerTitle('와다 코지 - Butter-Fly'), options[0].aliases), false);
});

test('applyDisplaySuffix appends the Korean name to the answer and to the correct option together', () => {
    const answer = '와다 코지 - Butter-Fly';
    const r = applyDisplaySuffix(answer, [opt('A', answer, true), opt('B', 'x - y', false)], '안녕 디지몬');
    assert.strictEqual(r.changed, true);
    assert.strictEqual(r.answer, '와다 코지 - Butter-Fly (안녕 디지몬)');
    assert.strictEqual(r.options[0].text, '와다 코지 - Butter-Fly (안녕 디지몬)');
    assert.strictEqual(r.options[1].text, 'x - y');
});

test('applyDisplaySuffix is idempotent and refuses unsafe cases', () => {
    const answer = '와다 코지 - Butter-Fly';
    const first = applyDisplaySuffix(answer, [opt('A', answer, true), opt('B', 'x - y', false)], '안녕 디지몬');
    const again = applyDisplaySuffix(first.answer, first.options, '안녕 디지몬');
    assert.strictEqual(again.changed, false);
    assert.strictEqual(again.answer, first.answer);
    const withParen = 'Haru Haru (하루하루)';
    assert.throws(() => applyDisplaySuffix(withParen, [opt('A', withParen, true), opt('B', 'x - y', false)], '다른 이름'), /has_parenthesis/);
    assert.throws(() => applyDisplaySuffix(answer, [opt('A', '다른 텍스트 - z', true), opt('B', 'x - y', false)], '안녕 디지몬'), /answer_option_mismatch/);
    assert.throws(() => applyDisplaySuffix(answer, [opt('A', answer, true)], '<b>x</b>'), /invalid_suffix/);
    assert.throws(() => applyDisplaySuffix(answer, [opt('A', answer, true)], '축구'), /invalid_suffix/);
});

test('poolTitles lists the correct title of every question that has exactly one correct option', () => {
    const quiz = [q('q1', 'A - Butter-Fly'), q('q2', 'B - Dynamite'), { id: 'q3', answer: 'x', options: [opt('A', 'x', false)] }];
    assert.deepStrictEqual(poolTitles(quiz), ['Butter-Fly', 'Dynamite']);
});

test('aliasConflicts ignores a duplicate of the same song in the quiz (I7)', () => {
    const quiz = [q('q1', 'A - Butter-Fly', ['안녕 디지몬']), q('q2', 'A - Butter-Fly'), q('q3', 'B - Dynamite')];
    assert.strictEqual(aliasConflicts('안녕 디지몬', 'q2', quiz).conflict, false);      // q1 은 같은 곡이라 '다른 정답'이 아니다
    assert.strictEqual(aliasConflicts('다이너마이트', 'q2', quiz).conflict, true);       // 진짜 다른 곡과의 충돌은 그대로 잡는다
});
