import test from 'node:test';
import assert from 'node:assert';
import { parseAnswer, scriptPriority, groupSongs, knownTitles, videoRows, loadQuizTitles } from '../scripts/lib/alias_targets.mjs';

test('parseAnswer splits on the first " - "', () => {
    assert.deepStrictEqual(parseAnswer('와다 코지 - Butter-Fly'), { artist: '와다 코지', title: 'Butter-Fly' });
    assert.deepStrictEqual(parseAnswer('EXO - Love Me - Remix'), { artist: 'EXO', title: 'Love Me - Remix' });
    assert.strictEqual(parseAnswer('2015'), null);
});

test('scriptPriority orders where Korean-name aliases matter most', () => {
    assert.strictEqual(scriptPriority('이누야샤', '時代を越える想い'), 0);
    assert.strictEqual(scriptPriority('Beethoven', 'Für Elise'), 1);
    assert.strictEqual(scriptPriority('아이유', 'Celebrity'), 2);
    assert.strictEqual(scriptPriority('베토벤', '엘리제를 위하여'), null);
});

test('groupSongs merges the same song across quizzes and sorts by priority', () => {
    const songs = groupSongs([
        { id: 'q1', quiz_id: 'z1', answer: 'Beethoven - Für Elise' },
        { id: 'q2', quiz_id: 'z1', answer: '이누야샤 - 時代を越える想い' },
        { id: 'q3', quiz_id: 'z2', answer: 'beethoven - für elise' },
        { id: 'q4', quiz_id: 'z2', answer: '베토벤 - 엘리제를 위하여' },   // 둘 다 한글 → 제외
        { id: 'q5', quiz_id: 'z2', answer: '2015' },                       // 연도 → 제외
    ]);
    assert.deepStrictEqual(songs.map((s) => s.priority), [0, 1]);
    assert.strictEqual(songs[1].key, 'beethoven|fürelise');
    assert.strictEqual(songs[1].artist, 'Beethoven');
    assert.deepStrictEqual(songs[1].questions, [{ id: 'q1', quiz_id: 'z1' }, { id: 'q3', quiz_id: 'z2' }]);
});

test('groupSongs skips questions whose correct option already has aliases', () => {
    const answer = '와다 코지 - Butter-Fly';
    const songs = groupSongs([
        { id: 'q1', quiz_id: 'z1', answer, options: [{ id: 'A', text: answer, isCorrect: true, aliases: ['안녕 디지몬'] }, { id: 'B', text: 'x - y', isCorrect: false }] },
        { id: 'q2', quiz_id: 'z1', answer, options: [{ id: 'A', text: answer, isCorrect: true }] },
        { id: 'q3', quiz_id: 'z2', answer, options: JSON.stringify([{ id: 'A', text: answer, isCorrect: true, aliases: [] }]) },
    ]);
    assert.deepStrictEqual(songs[0].questions.map((q) => q.id), ['q2', 'q3']);
});

test('knownTitles indexes every parsed answer title, including Hangul songs and ones that already have aliases (I2)', () => {
    const kt = knownTitles([
        { answer: 'BTS - 봄날' },
        { answer: 'Beethoven - Für Elise', options: [{ id: 'A', text: 'Beethoven - Für Elise', isCorrect: true, aliases: ['엘리제'] }] },
        { answer: '2015' },
    ]);
    assert.deepStrictEqual(kt, { '봄날': 'bts|봄날', 'fürelise': 'beethoven|fürelise' });
});

test('videoRows keeps every video question with its quiz title', () => {
    const rows = [{ id: 'q1', quiz_id: 'z', answer: 'IU - Blueming', video_id: 'v1', options: [] }];
    assert.deepStrictEqual(videoRows(rows, new Map([['z', '아이유 퀴즈']])),
        [{ question_id: 'q1', quiz_id: 'z', quiz_title: '아이유 퀴즈', video_id: 'v1', answer: 'IU - Blueming' }]);
    assert.strictEqual(videoRows(rows, new Map())[0].quiz_title, '');
});

test('loadQuizTitles chunks ids by 100, and a failing chunk warns instead of throwing', async () => {
    const ids = Array.from({ length: 250 }, (_, i) => `id${i}`);
    const sizes = [];
    const warns = [];
    const titles = await loadQuizTitles(ids, async (chunk) => {
        sizes.push(chunk.length);
        if (sizes.length === 2) return { data: null, error: { message: 'boom' } };
        return { data: chunk.map((id) => ({ id, title: 'T' + id })), error: null };
    }, (m) => warns.push(m));
    assert.deepStrictEqual(sizes, [100, 100, 50]);
    assert.strictEqual(warns.length, 1);
    assert.match(warns[0], /boom/);
    assert.strictEqual(titles.size, 150);
    assert.strictEqual(titles.get('id0'), 'Tid0');
    assert.strictEqual(titles.has('id100'), false);
    const thrown = await loadQuizTitles(['a'], async () => { throw new Error('net'); }, (m) => warns.push(m));
    assert.strictEqual(thrown.size, 0);
});
