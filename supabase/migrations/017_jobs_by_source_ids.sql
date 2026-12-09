-- The rows that carry any of these source ids. One index probe per id, so the plan cannot
-- tip into reading the whole table (the plain "overlaps" read through the API did, once the
-- table grew, and timed out: Weekday's part of the daily run, 8 Dec), and its own time
-- limit so a busy hour does not cut it off.
create or replace function public.jobs_by_source_ids(ids text[])
returns table (dedupe_key text, source_ids text[])
language sql stable
set statement_timeout = '60s'
as $$
  select distinct j.dedupe_key, j.source_ids
  from unnest(ids) as i(sid)
  cross join lateral (
    select x.dedupe_key, x.source_ids from public.jobs x where x.source_ids @> array[i.sid]
  ) j;
$$;
revoke execute on function public.jobs_by_source_ids(text[]) from public, anon, authenticated;
grant  execute on function public.jobs_by_source_ids(text[]) to service_role;
