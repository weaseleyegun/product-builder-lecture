import test from 'node:test';
import assert from 'node:assert';
import { readFileSync } from 'node:fs';
import AnswerMatch from '../js/utils/answer-match.js';

// Python 쪽(pipeline/alias_pipeline/text.py)의 norm 과 같은 벡터를 공유한다: 두 언어의 정규화가 같다는 계약.
const VECTORS = JSON.parse(readFileSync(new URL('../pipeline/tests/norm_vectors.json', import.meta.url), 'utf8'));

for (const [raw, expected] of VECTORS) {
    test(`AnswerMatch.normalize matches shared vector ${JSON.stringify(raw)}`, () => {
        assert.strictEqual(AnswerMatch.normalize(raw), expected);
    });
}
