-- 밸런스 게임: 문항마다 선택지(사진)를 고르면 다른 사람들의 선택 비율이 나온다.
--  - balance_games      세트(제목·설명·크레딧). 공개 상태가 published 일 때만 누구나 읽을 수 있다.
--  - balance_questions  문항: 질문, 고를 개수(1~3), 선택지 [{id,label,image_url}]
--  - balance_votes      투표: (문항, 세션)당 1표. REST로 직접 접근 불가(정책 없음) → 아래 함수로만 쓰고 읽는다.
-- 되돌리기: drop function balance_cast_vote, balance_tally, balance_summary; drop table balance_votes, balance_questions, balance_games;
--          play_events 제약은 아래 'balance'를 뺀 목록으로 다시 만든다.

create table if not exists balance_games (
  id uuid primary key default gen_random_uuid(),
  slug text unique,
  title text not null check (char_length(title) between 4 and 80),
  description text not null default '',
  status text not null default 'draft' check (status in ('draft', 'published', 'hidden')),
  source text not null default 'curated',
  play_count integer not null default 0,
  thumbnail_url text,
  thumbnail_data text,
  has_thumbnail_data boolean generated always as (thumbnail_data is not null) stored,
  credits jsonb not null default '[]'::jsonb,
  hidden_reason text,
  created_at timestamptz not null default now(),
  published_at timestamptz
);

create table if not exists balance_questions (
  id uuid primary key default gen_random_uuid(),
  game_id uuid not null references balance_games(id) on delete cascade,
  position integer not null,
  prompt text not null check (char_length(prompt) between 2 and 120),
  pick_count integer not null default 1 check (pick_count between 1 and 3),
  options jsonb not null check (jsonb_typeof(options) = 'array' and jsonb_array_length(options) between 2 and 9),
  created_at timestamptz not null default now(),
  unique (game_id, position)
);

create table if not exists balance_votes (
  question_id uuid not null references balance_questions(id) on delete cascade,
  session_hash text not null,
  choices text[] not null,
  created_at timestamptz not null default now(),
  primary key (question_id, session_hash)
);
create index if not exists balance_votes_question_idx on balance_votes (question_id);

alter table balance_games enable row level security;
alter table balance_questions enable row level security;
alter table balance_votes enable row level security;   -- 정책 없음 = REST 직접 접근 불가

drop policy if exists "Public read published balance games" on balance_games;
drop policy if exists "Admin manage balance games" on balance_games;
drop policy if exists "Public read questions of published games" on balance_questions;
drop policy if exists "Admin manage balance questions" on balance_questions;

create policy "Public read published balance games" on balance_games for select to anon, authenticated
  using (status = 'published' or (select auth.email()) = 'agent@quizrank.com');
create policy "Admin manage balance games" on balance_games for all to authenticated
  using ((select auth.email()) = 'agent@quizrank.com') with check ((select auth.email()) = 'agent@quizrank.com');

create policy "Public read questions of published games" on balance_questions for select to anon, authenticated
  using (exists (select 1 from balance_games g where g.id = game_id and g.status = 'published') or (select auth.email()) = 'agent@quizrank.com');
create policy "Admin manage balance questions" on balance_questions for all to authenticated
  using ((select auth.email()) = 'agent@quizrank.com') with check ((select auth.email()) = 'agent@quizrank.com');

-- 한 문항의 집계: { total: 투표한 사람 수, counts: { 선택지id: 그 선택지를 고른 사람 수 }, mine: 내 선택 }
create or replace function balance_tally(p_question uuid, p_mine text[]) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
    'question_id', p_question,
    'total', (select count(*) from balance_votes where question_id = p_question),
    'counts', coalesce((select jsonb_object_agg(c, n) from (select unnest(choices) c, count(*) n from balance_votes where question_id = p_question group by 1) t), '{}'::jsonb),
    'mine', to_jsonb(coalesce(p_mine, '{}'::text[]))
  )
$$;

-- 투표: 공개된 세트의 문항에, 정해진 개수의 서로 다른 선택지를. 같은 세션의 두 번째 투표는 무시하고 첫 선택을 돌려준다.
create or replace function balance_cast_vote(p_question uuid, p_session text, p_choices text[]) returns jsonb
language plpgsql security definer set search_path = public as $$
declare q record; ids text[]; mine text[]; sess text;
begin
  if p_session is null or length(p_session) < 8 then raise exception 'invalid_session'; end if;
  sess := left(p_session, 64);
  select bq.pick_count, bq.options, g.status into q from balance_questions bq join balance_games g on g.id = bq.game_id where bq.id = p_question;
  if not found or q.status <> 'published' then raise exception 'not_found'; end if;
  select array_agg(o ->> 'id') into ids from jsonb_array_elements(q.options) o;
  if p_choices is null or cardinality(p_choices) <> q.pick_count
     or (select count(distinct c) from unnest(p_choices) c) <> q.pick_count
     or not (p_choices <@ ids) then
    raise exception 'invalid_choices';
  end if;
  insert into balance_votes (question_id, session_hash, choices) values (p_question, sess, p_choices) on conflict do nothing;
  select choices into mine from balance_votes where question_id = p_question and session_hash = sess;
  return balance_tally(p_question, mine);
end $$;

-- 세트 전체: 이 세션이 투표한 문항들의 집계 (끝 화면에서 "다수와 일치율"을 계산한다)
create or replace function balance_summary(p_game uuid, p_session text) returns jsonb
language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(balance_tally(bq.id, v.choices) order by bq.position), '[]'::jsonb)
  from balance_questions bq
  join balance_games g on g.id = bq.game_id and g.status = 'published'
  join balance_votes v on v.question_id = bq.id and v.session_hash = left(p_session, 64)
  where bq.game_id = p_game
$$;

revoke all on function balance_tally(uuid, text[]) from public;
revoke all on function balance_cast_vote(uuid, text, text[]) from public;
revoke all on function balance_summary(uuid, text) from public;
grant execute on function balance_cast_vote(uuid, text, text[]) to anon, authenticated;
grant execute on function balance_summary(uuid, text) to anon, authenticated;

-- 플레이 집계(register_play)가 밸런스 게임도 세도록 확장
alter table play_events drop constraint if exists play_events_content_type_check;
alter table play_events add constraint play_events_content_type_check check (content_type in ('quiz', 'worldcup', 'balance'));

create or replace function register_play(p_type text, p_id uuid, p_session text) returns boolean
language plpgsql security definer set search_path = public as $$
declare n int;
begin
  if p_type not in ('quiz', 'worldcup', 'balance') or p_session is null or length(p_session) < 8 then
    return false;
  end if;
  if p_type = 'quiz' then
    if not exists (select 1 from quizzes where id = p_id and status = 'published') then return false; end if;
  elsif p_type = 'worldcup' then
    if not exists (select 1 from worldcups where id = p_id and status = 'published') then return false; end if;
  else
    if not exists (select 1 from balance_games where id = p_id and status = 'published') then return false; end if;
  end if;

  insert into play_events (content_type, content_id, session_hash) values (p_type, p_id, left(p_session, 64))
    on conflict do nothing;
  get diagnostics n = row_count;

  if n = 1 then
    if p_type = 'quiz' then update quizzes set play_count = coalesce(play_count, 0) + 1 where id = p_id;
    elsif p_type = 'worldcup' then update worldcups set play_count = coalesce(play_count, 0) + 1 where id = p_id;
    else update balance_games set play_count = coalesce(play_count, 0) + 1 where id = p_id; end if;
  end if;
  return n = 1;
end $$;

-- balance_tally 는 위 두 함수가 안에서만 쓰는 내부 함수다. Supabase 기본 권한이 anon/authenticated 에게 직접 부여돼 있으므로 명시적으로 회수한다.
revoke execute on function balance_tally(uuid, text[]) from anon, authenticated;
