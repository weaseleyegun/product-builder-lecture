-- 플레이 출처(ref) 기록: play_events.ref 열 + register_play 4번째 인자(p_ref).
-- 오버로드를 두지 않는다(PostgREST 가 이름 인자로 함수를 고르지 못함): 3인자 함수는 지우고 4인자(기본값 null)로 대체한다.
-- 되돌리기: docs/private/data-fixes/2026-12-17_play_events_ref_restore.sql
-- 적용 순서: 이 마이그레이션 → Worker 배포 (Worker 는 ref 가 있을 때만 p_ref 를 보낸다).

alter table play_events add column if not exists ref text check (ref is null or ref ~ '^[a-z0-9_]{2,20}$');

-- 관리자만 play_events 를 읽을 수 있다(ref 통계 API 가 관리자 JWT 로 읽음). 쓰기 정책은 없다.
drop policy if exists "play_events admin read" on play_events;
create policy "play_events admin read" on play_events for select to authenticated
  using ((select auth.email()) = 'agent@quizrank.com');

drop function if exists public.register_play(text, uuid, text);

CREATE OR REPLACE FUNCTION public.register_play(p_type text, p_id uuid, p_session text, p_ref text default null)
 RETURNS boolean
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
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

  -- 형식이 어긋난 ref 는 버리고(null) 그대로 집계한다
  insert into play_events (content_type, content_id, session_hash, ref)
    values (p_type, p_id, left(p_session, 64), case when p_ref ~ '^[a-z0-9_]{2,20}$' then p_ref else null end)
    on conflict do nothing;
  get diagnostics n = row_count;

  if n = 1 then
    if p_type = 'quiz' then update quizzes set play_count = coalesce(play_count, 0) + 1 where id = p_id;
    elsif p_type = 'worldcup' then update worldcups set play_count = coalesce(play_count, 0) + 1 where id = p_id;
    else update balance_games set play_count = coalesce(play_count, 0) + 1 where id = p_id; end if;
  end if;
  return n = 1;
end $function$;

revoke all on function public.register_play(text, uuid, text, text) from public;
grant execute on function public.register_play(text, uuid, text, text) to anon, authenticated;
