import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseWatchInfo } from '../scripts/lib/watch_info.mjs';

const page = (pr) => `<html><script>var ytInitialPlayerResponse = ${JSON.stringify(pr)};var meta = 1;</script></html>`;

test('parses Released on date from description', () => {
    const r = parseWatchInfo(page({ videoDetails: { shortDescription: 'Song\n\nReleased on: 2024-05-17\n\nAuto-generated', author: 'Artist - Topic' } }));
    assert.equal(r.released, '2024-05-17');
    assert.equal(r.channel, 'Artist - Topic');
    assert.match(r.description, /Auto-generated/);
});

test('null when absent', () => {
    const r = parseWatchInfo(page({ videoDetails: { shortDescription: 'no date here', author: 'A' } }));
    assert.equal(r.released, null);
    assert.deepEqual(parseWatchInfo('<html>nothing</html>'), { released: null, channel: null, description: '' });
});

test('reads owner channel name', () => {
    const r = parseWatchInfo(page({ videoDetails: { shortDescription: 'x' }, microformat: { playerMicroformatRenderer: { ownerChannelName: 'HYBE LABELS' } } }));
    assert.equal(r.channel, 'HYBE LABELS');
});
