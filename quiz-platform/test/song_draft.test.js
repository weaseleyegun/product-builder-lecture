import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildSongDraft } from '../scripts/lib/song_draft.mjs';

const mk = (n, dur = 200) => Array.from({ length: n }, (_, i) => ({ answer: `가수${i} - 노래${i}`, id: `vid${i}`, dur }));

test('clip start follows 28 percent rule', () => {
    const a = buildSongDraft({ title: 't', blurb: 'b', songs: mk(6, 200) });
    assert.equal(a.questions[0].startTime, 56);
    assert.equal(a.questions[0].endTime, 66);
    const b = buildSongDraft({ title: 't', blurb: 'b', songs: mk(6, 30) });
    assert.equal(b.questions[0].startTime, 10);
    assert.equal(b.questions[0].endTime, 20);
});

test('each question has 4 options with exactly one correct', () => {
    const d = buildSongDraft({ title: 't', blurb: 'b', songs: mk(8) });
    for (const q of d.questions) {
        assert.equal(q.options.length, 4);
        const correct = q.options.filter((o) => o.isCorrect);
        assert.equal(correct.length, 1);
        assert.equal(correct[0].text, q.answer);
    }
});

test('duplicate video ids keep the first song only', () => {
    const songs = [...mk(5), { answer: '다른 - 곡', id: 'vid0', dur: 200 }];
    const d = buildSongDraft({ title: 't', blurb: 'b', songs });
    assert.equal(d.questions.length, 5);
    assert.ok(!d.questions.some((q) => q.answer === '다른 - 곡'));
});

test('caps at 30 songs', () => {
    assert.equal(buildSongDraft({ title: 't', blurb: 'b', songs: mk(40) }).questions.length, 30);
    assert.equal(buildSongDraft({ title: 't', blurb: 'b', songs: mk(40), max: 12 }).questions.length, 12);
});

test('description mentions song count', () => {
    const d = buildSongDraft({ title: 't', blurb: 'BLURB.', songs: mk(7) });
    assert.ok(d.description.startsWith('BLURB. 이 퀴즈에는 7곡이 들어 있고'));
    assert.equal(d.title, 't');
});
