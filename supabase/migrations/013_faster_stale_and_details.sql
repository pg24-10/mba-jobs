-- Two queries that read the whole jobs table (Dec 2026). Each took 5-6 s even with the
-- database idle; with 30 collector machines writing at once they passed the 8 s limit
-- the collector's connections have, and failed.
--
-- mark_stale: an index on the date that decides staleness (the earlier of last seen and
-- posted; least() skips a missing posted date), and at most `max_rows` rows a call, so
-- a backlog is cleared over several short calls instead of one long one.
-- LinkedIn details: an index on the jobs still waiting for a description.

create index if not exists jobs_stale_due_idx
  on public.jobs (least(last_seen_at, posted_at)) where not is_stale;

create index if not exists jobs_no_description_idx
  on public.jobs (first_seen_at desc) where tagged_at is null and description_trimmed is null;

drop function if exists public.mark_stale();
create or replace function public.mark_stale(max_rows integer default 500)
returns integer
language sql
as $$
  with due as (
    select id from public.jobs
    where not is_stale and least(last_seen_at, posted_at) < now() - interval '30 days'
    limit max_rows
  ), u as (
    update public.jobs j set is_stale = true from due where j.id = due.id
    returning 1
  )
  select count(*)::integer from u;
$$;
revoke execute on function public.mark_stale(integer) from public, anon, authenticated;
grant  execute on function public.mark_stale(integer) to service_role;
