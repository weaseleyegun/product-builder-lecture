-- update_quiz_stats(정답률 통계)를 공개 키(anon)·로그인 회원(authenticated)이 직접 부르지 못하게 한다.
-- 이 함수는 한 번에 0~100 범위만 받지만, 누구나 /rest/v1/rpc/update_quiz_stats 를 반복 호출해 정답률을 조작할 수 있었다.
-- 적용 순서(꼭 지킬 것): Worker 비밀값 SUPABASE_SERVICE_ROLE_KEY 등록 → Worker 배포(서버 키로 호출) → 이 SQL.
--   순서를 어기면 그동안 정답률 통계가 쌓이지 않는다(퀴즈 플레이에는 영향 없음).
-- 되돌리기: grant execute on function public.update_quiz_stats(uuid, integer, integer) to anon, authenticated;
revoke execute on function public.update_quiz_stats(uuid, integer, integer) from public, anon, authenticated;
grant execute on function public.update_quiz_stats(uuid, integer, integer) to service_role;
