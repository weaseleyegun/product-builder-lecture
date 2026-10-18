-- 조합(예산) 밸런스 게임: 칸(행)마다 선택지를 하나씩 골라 '정해진 예산'을 맞추는 형식.
--   예) "주어진 100만 원을 전부 소진할 것" — 외모/성격/친구관계/과거 4칸에서 10·20·30·40만 원짜리를 하나씩 골라 합계를 정확히 100만 원으로 맞춘다.
--  - balance_games.kind   'classic'(기존: 문항마다 1~3개 선택) | 'budget'(조합)
--  - balance_games.rules  budget 일 때 {"budget":100,"mode":"exact"|"max","unit":"만 원","tiers":[10,20,30,40]}
--  - balance_questions    budget 에서는 한 행 = 한 문항(prompt = 행 이름, pick_count = 1), options 의 각 선택지에 "cost"(정수)가 들어간다.
--  - 투표 규칙은 서버가 검증한다: 모든 행에서 하나씩, 합계가 예산 조건에 맞아야 한 번에 저장된다(세션당 한 세트 한 번, 첫 제출이 유지됨).
--    budget 세트의 행을 낱개로 투표하는 길(balance_cast_vote)은 막아 조건을 우회하지 못하게 한다.
-- 되돌리기: drop function balance_cast_build(uuid, text, jsonb), balance_build_result(uuid, text);
--          balance_cast_vote 는 2026-10-17_balance_games.sql 의 정의로 다시 만들고, alter table balance_games drop column rules, drop column kind;

alter table balance_games add column if not exists kind text not null default 'classic';
alter table balance_games add column if not exists rules jsonb;
alter table balance_games drop constraint if exists balance_games_kind_check;
alter table balance_games add constraint balance_games_kind_check check (kind in ('classic', 'budget'));
alter table balance_games drop constraint if exists balance_games_budget_rules_check;
alter table balance_games add constraint balance_games_budget_rules_check check (
  (kind = 'classic') or (kind = 'budget' and rules is not null and jsonb_typeof(rules) = 'object' and (rules ->> 'budget') ~ '^[0-9]+$')
);

-- 낱개 투표는 classic 세트에서만 (budget 은 balance_cast_build 로만)
create or replace function balance_cast_vote(p_question uuid, p_session text, p_choices text[]) returns jsonb
language plpgsql security definer set search_path = public as $$
declare q record; ids text[]; mine text[]; sess text;
begin
  if p_session is null or length(p_session) < 8 then raise exception 'invalid_session'; end if;
  sess := left(p_session, 64);
  select bq.pick_count, bq.options, g.status, g.kind into q from balance_questions bq join balance_games g on g.id = bq.game_id where bq.id = p_question;
  if not found or q.status <> 'published' then raise exception 'not_found'; end if;
  if q.kind <> 'classic' then raise exception 'invalid_use_build'; end if;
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

-- 한 세트의 결과: 행별 집계(+내 선택), 같은 조합을 고른 사람 수, 전체 제출 수, 가장 많이 고른 조합 TOP 3
--   조합 표기: "행번호:선택지id,행번호:선택지id,…" (행번호 = balance_questions.position)
create or replace function balance_build_result(p_game uuid, p_session text) returns jsonb
language sql stable security definer set search_path = public as $$
  with qn as (select count(*) n from balance_questions where game_id = p_game),
  combos as (
    select v.session_hash, string_agg(bq.position::text || ':' || v.choices[1], ',' order by bq.position) combo
    from balance_votes v join balance_questions bq on bq.id = v.question_id
    where bq.game_id = p_game
    group by v.session_hash
    having count(*) = (select n from qn)
  ),
  tops as (select combo, count(*) n from combos group by combo order by count(*) desc, combo limit 3),
  mine as (select combo from combos where session_hash = left(p_session, 64))
  select jsonb_build_object(
    'results', coalesce((
      select jsonb_agg(balance_tally(bq.id, v.choices) order by bq.position)
      from balance_questions bq left join balance_votes v on v.question_id = bq.id and v.session_hash = left(p_session, 64)
      where bq.game_id = p_game), '[]'::jsonb),
    'builds', (select count(*) from combos),
    'same', coalesce((select count(*) from combos c where c.combo = (select combo from mine)), 0),
    'mine', (select combo from mine),
    'top', coalesce((select jsonb_agg(jsonb_build_object('combo', combo, 'n', n) order by n desc, combo) from tops), '[]'::jsonb)
  )
$$;

-- 제출: p_picks = { "<문항 id>": "<선택지 id>", … } — 모든 행에서 하나씩, 합계가 예산 조건(exact: 정확히 / max: 이하)에 맞아야 한다.
-- 이 세션이 이미 이 세트에 제출했다면 새 값은 무시하고 첫 제출을 기준으로 결과를 돌려준다.
create or replace function balance_cast_build(p_game uuid, p_session text, p_picks jsonb) returns jsonb
language plpgsql security definer set search_path = public as $$
declare g record; sess text; qn int; r record; chosen text; cost int; total int := 0; budget int; mode text; already int;
begin
  if p_session is null or length(p_session) < 8 then raise exception 'invalid_session'; end if;
  sess := left(p_session, 64);
  select id, kind, rules, status into g from balance_games where id = p_game;
  if not found or g.status <> 'published' or g.kind <> 'budget' then raise exception 'not_found'; end if;
  budget := (g.rules ->> 'budget')::int;
  mode := coalesce(g.rules ->> 'mode', 'exact');
  if p_picks is null or jsonb_typeof(p_picks) <> 'object' then raise exception 'invalid_choices'; end if;
  select count(*) into qn from balance_questions where game_id = p_game;
  if qn = 0 or (select count(*) from jsonb_object_keys(p_picks)) <> qn then raise exception 'invalid_choices'; end if;

  select count(*) into already from balance_votes v join balance_questions bq on bq.id = v.question_id where bq.game_id = p_game and v.session_hash = sess;
  if already = 0 then
    for r in select id, options from balance_questions where game_id = p_game order by position loop
      chosen := p_picks ->> r.id::text;
      if chosen is null then raise exception 'invalid_choices'; end if;
      cost := null;
      select (o ->> 'cost')::int into cost from jsonb_array_elements(r.options) o where o ->> 'id' = chosen;
      if cost is null then raise exception 'invalid_choices'; end if;
      total := total + cost;
    end loop;
    if (mode = 'exact' and total <> budget) or (mode = 'max' and total > budget) then raise exception 'invalid_budget'; end if;
    for r in select id from balance_questions where game_id = p_game loop
      insert into balance_votes (question_id, session_hash, choices) values (r.id, sess, array[p_picks ->> r.id::text]) on conflict do nothing;
    end loop;
  end if;
  return balance_build_result(p_game, sess);
end $$;

revoke all on function balance_build_result(uuid, text) from public;
revoke all on function balance_cast_build(uuid, text, jsonb) from public;
revoke execute on function balance_build_result(uuid, text) from anon, authenticated;
grant execute on function balance_cast_build(uuid, text, jsonb) to anon, authenticated;
