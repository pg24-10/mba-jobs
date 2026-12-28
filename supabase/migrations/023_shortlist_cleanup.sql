-- The database had grown past the free plan's limit, mostly with rows nobody reads: the first
-- system's jobs that closed weeks ago, and the long posting text of roles Shortlist turned
-- away. sl_cleanup() removes a batch of each and is called nightly until nothing is left.
-- Turned-away roles keep their row, so they are not collected and judged again.

create index if not exists jobs_stale_seen_idx on public.jobs (last_seen_at) where is_stale;
create index if not exists sl_roles_brief_spare_idx on public.sl_roles (id)
  where shown is false and brief is not null;

create or replace function public.sl_cleanup(days integer default 14, batch integer default 2000)
returns table(jobs_gone integer, briefs_cleared integer)
language sql
set search_path = public
as $$
  with old as (
    select j.id from public.jobs j
    where j.is_stale and j.last_seen_at < now() - make_interval(days => days)
      and not exists (select 1 from public.sl_roles r where r.old_job_id = j.id and not r.is_stale)
      and not exists (select 1 from public.user_jobs u where u.job_id = j.id)
    order by j.last_seen_at limit batch
  ), gone as (
    delete from public.jobs j using old where j.id = old.id returning 1
  ), spare as (
    select r.id from public.sl_roles r where r.shown is false and r.brief is not null limit batch
  ), cleared as (
    update public.sl_roles r set brief = null from spare where r.id = spare.id returning 1
  )
  select (select count(*)::integer from gone), (select count(*)::integer from cleared);
$$;
revoke all on function public.sl_cleanup(integer, integer) from public, anon, authenticated;
grant execute on function public.sl_cleanup(integer, integer) to service_role;

-- A turned-away role seen again does not get its long text back.
create or replace function public.sl_upsert_roles(rows jsonb)
returns table(id bigint, dedupe_key text, is_new boolean)
language sql
set search_path = public
as $$
  insert into public.sl_roles as r (
    dedupe_key, company_id, company, posted_as, title, location_city, work_mode, links, sources,
    source_ids, posted_at, first_seen_at, experience_min, experience_max, employment_type, brief, old_job_id
  )
  select
    n.dedupe_key, n.company_id, n.company, n.posted_as, n.title, n.location_city, n.work_mode,
    coalesce(n.links, '{}'), coalesce(n.sources, '{}'), coalesce(n.source_ids, '{}'),
    n.posted_at, coalesce(n.first_seen_at, now()), n.experience_min, n.experience_max,
    n.employment_type, n.brief, n.old_job_id
  from jsonb_to_recordset(rows) as n(
    dedupe_key text, company_id bigint, company text, posted_as text, title text, location_city text,
    work_mode text, links text[], sources text[], source_ids text[], posted_at timestamptz,
    first_seen_at timestamptz, experience_min numeric, experience_max numeric, employment_type text,
    brief text, old_job_id bigint
  )
  on conflict on constraint sl_roles_dedupe_key_key do update set
    links          = array(select distinct unnest(r.links || excluded.links)),
    sources        = array(select distinct unnest(r.sources || excluded.sources)),
    source_ids     = array(select distinct unnest(r.source_ids || excluded.source_ids)),
    last_seen_at   = now(),
    is_stale       = false,
    posted_at      = least(r.posted_at, excluded.posted_at),
    first_seen_at  = least(r.first_seen_at, excluded.first_seen_at),
    work_mode      = coalesce(r.work_mode, excluded.work_mode),
    experience_min = coalesce(r.experience_min, excluded.experience_min),
    experience_max = coalesce(r.experience_max, excluded.experience_max),
    employment_type = coalesce(r.employment_type, excluded.employment_type),
    brief          = case when r.shown is false then r.brief else coalesce(r.brief, excluded.brief) end,
    old_job_id     = coalesce(r.old_job_id, excluded.old_job_id)
  returning r.id, r.dedupe_key, (r.xmax = 0) as is_new;
$$;
