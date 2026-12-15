import test from 'node:test';
import assert from 'node:assert';
import { verifyChange } from '../scripts/lib/alias_verify.mjs';

const opts = (correct, aliases) => [
    { id: 'A', text: correct, isCorrect: true, ...(aliases ? { aliases } : {}) },
    { id: 'B', text: '지드래곤 - Too Bad', isCorrect: false },
];
const prev = opts('비 - Love Song');
const other = { id: 'q2', options: [{ id: 'A', text: '지드래곤 - Too Bad', isCorrect: true }, { id: 'B', text: '비 - Love Song', isCorrect: false }] };
const quizRows = (live) => [{ id: 'q1', options: live }, other];

test('verifyChange passes when only a new working alias was added', () => {
    const live = opts('비 - Love Song', ['널 붙잡을 노래']);
    assert.deepStrictEqual(verifyChange({ questionId: 'q1', prevOptions: prev, liveOptions: live, quizRows: quizRows(live) }), { ok: true, problems: [] });
});

test('verifyChange fails when the alias cannot be typed (normalizes to nothing)', () => {
    const live = opts('비 - Love Song', ['...']);
    const r = verifyChange({ questionId: 'q1', prevOptions: prev, liveOptions: live, quizRows: quizRows(live) });
    assert.strictEqual(r.ok, false);
    assert.ok(r.problems.includes('not_accepted:...'), r.problems.join());
});

test('verifyChange fails when another song in the quiz also accepts the alias', () => {
    const live = opts('비 - Love Song', ['널 붙잡을 노래']);
    const rows = [{ id: 'q1', options: live }, { id: 'q3', options: [{ id: 'A', text: '누군가 - 널 붙잡을 노래 2', isCorrect: true }] }];
    const r = verifyChange({ questionId: 'q1', prevOptions: prev, liveOptions: live, quizRows: rows });
    assert.ok(r.problems.some((p) => p.startsWith('accepted_by_other:')), r.problems.join());
});

test('verifyChange fails when a non-alias field changed', () => {
    const live = opts('비 - Love Song', ['널 붙잡을 노래']);
    live[1] = { ...live[1], text: '바뀐 보기' };
    const r = verifyChange({ questionId: 'q1', prevOptions: prev, liveOptions: live, quizRows: quizRows(live) });
    assert.ok(r.problems.includes('other_fields_changed'), r.problems.join());
});

test('verifyChange fails when the original title stopped being correct (no correct option)', () => {
    const live = opts('비 - Love Song', ['널 붙잡을 노래']).map((o) => ({ ...o, isCorrect: false }));
    const r = verifyChange({ questionId: 'q1', prevOptions: prev, liveOptions: live, quizRows: quizRows(live) });
    assert.strictEqual(r.ok, false);
});

test('verifyChange fails when the alias was already accepted before (no effect)', () => {
    const live = opts('비 - Love Song', ['러브송']);
    const r = verifyChange({ questionId: 'q1', prevOptions: prev, liveOptions: live, quizRows: quizRows(live) });
    assert.ok(r.problems.includes('already_accepted:러브송'), r.problems.join());
});
