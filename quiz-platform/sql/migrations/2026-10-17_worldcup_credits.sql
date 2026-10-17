-- 월드컵 이미지 출처(CC BY 등 표시 의무): [{ label, creator, license, page }]  — 플레이 페이지 하단에 접이식으로 보여 준다.
-- 되돌리기: alter table worldcups drop column credits;
alter table worldcups add column if not exists credits jsonb not null default '[]'::jsonb;
