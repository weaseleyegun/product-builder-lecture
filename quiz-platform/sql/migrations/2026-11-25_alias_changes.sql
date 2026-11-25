-- 정답 별칭·표시 이름 변경 기록 (별칭 파이프라인, 설계: docs/superpowers/specs/2026-11-25-quizrank-local-llm-alias-pipeline-design.md)
--  - Worker 엔드포인트 POST /api/admin/aliases/apply 가 문제를 바꾸기 *전에* 이전 answer/options 를 여기에 남긴다 → batch_id 단위로 되돌릴 수 있다.
--  - 관리자(agent@quizrank.com)만 읽고 쓸 수 있다. UPDATE/DELETE 정책이 없어 기록은 API 로 고치거나 지울 수 없다(기록 보존).
--  - question_id 에 FK 를 두지 않는다: 문제가 지워져도 감사 기록은 남아야 한다.
-- 되돌리기: drop table if exists alias_changes;

-- seq: 삽입 순서. 한 요청의 일괄 insert 는 created_at(now())이 모두 같아 시각으로는 순서를 알 수 없으므로, 롤백 SQL 은 seq 내림차순으로 만든다.
create table if not exists alias_changes (
  seq bigint generated always as identity,
  id uuid primary key default gen_random_uuid(),
  batch_id text not null,
  question_id uuid not null,
  kind text not null check (kind in ('aliases','display')),
  prev_answer text,
  prev_options jsonb not null,
  new_answer text,
  new_options jsonb not null,
  model text,
  evidence_summary text,
  created_at timestamptz not null default now()
);

create index if not exists alias_changes_batch_idx on alias_changes (batch_id);
create index if not exists alias_changes_question_idx on alias_changes (question_id, created_at);

alter table alias_changes enable row level security;
revoke all on alias_changes from anon;

drop policy if exists "Admin can read alias changes" on alias_changes;
drop policy if exists "Admin can insert alias changes" on alias_changes;
create policy "Admin can read alias changes" on alias_changes for select to authenticated
  using ((select auth.email()) = 'agent@quizrank.com');
create policy "Admin can insert alias changes" on alias_changes for insert to authenticated
  with check ((select auth.email()) = 'agent@quizrank.com');
