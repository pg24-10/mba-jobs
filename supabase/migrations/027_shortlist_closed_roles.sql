-- Older roles are opened again on LinkedIn and Naukri to see whether the posting has closed.
-- closed_at marks one that has; live_checked_at is when it was last looked at.
-- A closed role is hidden the same way as one not seen lately (is_stale), and the nightly copy
-- from the first system no longer brings it back. It comes back only if a posting we have not
-- seen before (a new id) turns up under the same company, title and city.

alter table public.sl_roles add column if not exists closed_at timestamptz;
alter table public.sl_roles add column if not exists live_checked_at timestamptz;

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
    is_stale       = r.closed_at is not null and excluded.source_ids <@ r.source_ids,
    closed_at      = case when excluded.source_ids <@ r.source_ids then r.closed_at end,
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
