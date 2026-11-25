import test from 'node:test';
import assert from 'node:assert';
import { readFileSync } from 'node:fs';

// 마이그레이션은 DB 에 적용해야 검증되지만, "변경 기록은 관리자 읽기·쓰기만, 수정·삭제 정책 없음"이라는 보안 전제는 파일에서 정적으로 지킨다.
const sql = readFileSync(new URL('../sql/migrations/2026-11-25_alias_changes.sql', import.meta.url), 'utf8');
const policies = [...sql.matchAll(/create policy "([^"]+)" on alias_changes for (\w+)/gi)].map((m) => ({ name: m[1], cmd: m[2].toLowerCase() }));

test('alias_changes enables row level security', () => {
    assert.match(sql, /alter table alias_changes enable row level security/i);
});

test('only admin select and insert policies exist (no update/delete/all)', () => {
    assert.deepStrictEqual(policies.map((p) => p.cmd).sort(), ['insert', 'select']);
    // 두 정책 모두 관리자 이메일 조건이 있어야 한다(주석에 적힌 이메일은 세지 않는다)
    assert.strictEqual((sql.match(/\(select auth\.email\(\)\) = 'agent@quizrank\.com'/g) || []).length, 2);
});

test('the log keeps the previous options and answer so a batch can be rolled back', () => {
    for (const col of ['seq bigint generated always as identity', 'batch_id text not null', 'question_id uuid not null', 'prev_options jsonb not null', 'new_options jsonb not null', 'prev_answer text', 'new_answer text']) {
        assert.ok(sql.includes(col), `missing column: ${col}`);
    }
    assert.match(sql, /kind text not null check \(kind in \('aliases', ?'display'\)\)/);
    assert.match(sql, /create index if not exists alias_changes_batch_idx on alias_changes \(batch_id\)/);
});

test('migration documents how to undo it and is safe to run twice', () => {
    assert.match(sql, /--\s*되돌리기:\s*drop table if exists alias_changes/);
    assert.match(sql, /create table if not exists alias_changes/);
    assert.match(sql, /drop policy if exists "Admin can read alias changes"/);
});
