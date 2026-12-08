-- Shortlist: a second, company-first system that runs beside the first one.
-- Its tables all start with sl_ and nothing here changes the existing tables.
--
--   sl_companies  the companies we follow (the list itself is loaded from a private file)
--   sl_roles      every role found at those companies; `shown` says whether it passed the role check
--   sl_feedback   "Not for us" / "Good one" clicks from the site
--   sl_runs       one line per collection run

create table if not exists public.sl_companies (
  id            bigint generated always as identity primary key,
  name          text not null,
  company_key   text not null unique,
  sector        text not null,
  grp           text,                         -- private: how the company got on the list
  aliases       text[] not null default '{}', -- private: other names it posts under
  exact         boolean not null default false,
  ats_type      text,
  ats_token     text,
  linkedin_company_id text,
  linkedin_slug text,
  active        boolean not null default true,
  added_at      timestamptz not null default now()
);

create table if not exists public.sl_roles (
  id             bigint generated always as identity primary key,
  dedupe_key     text not null unique,
  company_id     bigint not null references public.sl_companies(id) on delete cascade,
  company        text not null,               -- the list's name for the company
  posted_as      text,                        -- the name on the posting
  title          text not null,
  location_city  text,
  work_mode      text,
  links          text[] not null default '{}',
  sources        text[] not null default '{}',
  source_ids     text[] not null default '{}',
  posted_at      timestamptz,
  first_seen_at  timestamptz not null default now(),
  last_seen_at   timestamptz not null default now(),
  is_stale       boolean not null default false,
  experience_min numeric,
  experience_max numeric,
  employment_type text,
  brief          text,                        -- private: what the role check reads
  old_job_id     bigint,                      -- private: the same job in the first system, if it came from there
  role_type      text,                        -- one of config/shortlist.yaml role_types, or 'none'
  shown          boolean,                     -- null = not checked yet
  check_reason   text,                        -- private
  check_by       text,                        -- private: 'rule' or the model's name
  summary        text,
  checked_at     timestamptz
);

create index if not exists sl_roles_feed    on public.sl_roles (first_seen_at desc) where shown and not is_stale;
create index if not exists sl_roles_company on public.sl_roles (company_id);
create index if not exists sl_roles_todo    on public.sl_roles (id) where shown is null;

create table if not exists public.sl_feedback (
  id         bigint generated always as identity primary key,
  role_id    bigint not null references public.sl_roles(id) on delete cascade,
  vote       text not null check (vote in ('good', 'not_for_us')),
  created_at timestamptz not null default now()
);

create table if not exists public.sl_runs (
  id          bigint generated always as identity primary key,
  started_at  timestamptz not null default now(),
  finished_at timestamptz,
  step        text not null,
  machine     text,
  found       integer,
  new_roles   integer,
  note        text
);

-- ---------------------------------------------------------------- who can read what
alter table public.sl_companies enable row level security;
alter table public.sl_roles     enable row level security;
alter table public.sl_feedback  enable row level security;
alter table public.sl_runs      enable row level security;

revoke all on public.sl_companies, public.sl_roles, public.sl_feedback, public.sl_runs from anon, authenticated;

-- the site reads only these columns, and only roles that passed the check
grant select (id, name, company_key, sector) on public.sl_companies to anon, authenticated;
grant select (id, company_id, company, title, location_city, work_mode, links, posted_at,
              first_seen_at, experience_min, experience_max, role_type, summary, shown, is_stale)
  on public.sl_roles to anon, authenticated;

drop policy if exists sl_companies_read on public.sl_companies;
create policy sl_companies_read on public.sl_companies for select to anon, authenticated using (active);
drop policy if exists sl_roles_read on public.sl_roles;
create policy sl_roles_read on public.sl_roles for select to anon, authenticated using (shown and not is_stale);

-- ---------------------------------------------------------------- functions
create or replace function public.sl_upsert_roles(rows jsonb)
returns table (id bigint, dedupe_key text, is_new boolean)
language sql
set search_path = public
as $$
  insert into public.sl_roles as r (
    dedupe_key, company_id, company, posted_as, title, location_city, work_mode, links, sources,
    source_ids, posted_at, experience_min, experience_max, employment_type, brief, old_job_id
  )
  select
    n.dedupe_key, n.company_id, n.company, n.posted_as, n.title, n.location_city, n.work_mode,
    coalesce(n.links, '{}'), coalesce(n.sources, '{}'), coalesce(n.source_ids, '{}'),
    n.posted_at, n.experience_min, n.experience_max, n.employment_type, n.brief, n.old_job_id
  from jsonb_to_recordset(rows) as n(
    dedupe_key text, company_id bigint, company text, posted_as text, title text, location_city text,
    work_mode text, links text[], sources text[], source_ids text[], posted_at timestamptz,
    experience_min numeric, experience_max numeric, employment_type text, brief text, old_job_id bigint
  )
  on conflict on constraint sl_roles_dedupe_key_key do update set
    links          = array(select distinct unnest(r.links || excluded.links)),
    sources        = array(select distinct unnest(r.sources || excluded.sources)),
    source_ids     = array(select distinct unnest(r.source_ids || excluded.source_ids)),
    last_seen_at   = now(),
    is_stale       = false,
    posted_at      = least(r.posted_at, excluded.posted_at),
    work_mode      = coalesce(r.work_mode, excluded.work_mode),
    experience_min = coalesce(r.experience_min, excluded.experience_min),
    experience_max = coalesce(r.experience_max, excluded.experience_max),
    employment_type = coalesce(r.employment_type, excluded.employment_type),
    brief          = coalesce(r.brief, excluded.brief),
    old_job_id     = coalesce(r.old_job_id, excluded.old_job_id)
  returning r.id, r.dedupe_key, (r.xmax = 0) as is_new;
$$;

-- Roles nobody has seen for `days` days stop showing. Roles copied from the first
-- system follow that system's own stale mark instead (see shortlist/collect.py).
create or replace function public.sl_mark_stale(days integer default 10)
returns integer
language sql
set search_path = public
as $$
  with done as (
    update public.sl_roles set is_stale = true
    where not is_stale and last_seen_at < now() - make_interval(days => days)
    returning 1
  )
  select count(*)::integer from done;
$$;

-- The site's "Not for us" and "Good one" buttons.
create or replace function public.sl_vote(role bigint, how text)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  if how not in ('good', 'not_for_us') then
    raise exception 'unknown vote';
  end if;
  if not exists (select 1 from public.sl_roles where id = role and shown) then
    raise exception 'unknown role';
  end if;
  insert into public.sl_feedback (role_id, vote) values (role, how);
end;
$$;

-- When the newest role was found: the site's "updated" line.
create or replace function public.sl_last_updated()
returns timestamptz
language sql
stable
security definer
set search_path = public
as $$
  select max(first_seen_at) from public.sl_roles where shown;
$$;

revoke execute on function public.sl_upsert_roles(jsonb), public.sl_mark_stale(integer) from public, anon, authenticated;
grant  execute on function public.sl_upsert_roles(jsonb), public.sl_mark_stale(integer) to service_role;
revoke execute on function public.sl_vote(bigint, text), public.sl_last_updated() from public;
grant  execute on function public.sl_vote(bigint, text), public.sl_last_updated() to anon, authenticated, service_role;

-- Roles copied from the first system keep the date they were first found there.
create or replace function public.sl_upsert_roles(rows jsonb)
returns table (id bigint, dedupe_key text, is_new boolean)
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
    brief          = coalesce(r.brief, excluded.brief),
    old_job_id     = coalesce(r.old_job_id, excluded.old_job_id)
  returning r.id, r.dedupe_key, (r.xmax = 0) as is_new;
$$;

-- Save role-check results, many at a time. A rule never overwrites Claude's answer.
create or replace function public.sl_apply_checks(rows jsonb)
returns integer
language sql
set search_path = public
as $$
  with done as (
    update public.sl_roles r set
      role_type    = n.role_type,
      shown        = n.shown,
      check_reason = n.check_reason,
      check_by     = n.check_by,
      summary      = coalesce(n.summary, r.summary),
      checked_at   = now()
    from jsonb_to_recordset(rows) as n(
      id bigint, role_type text, shown boolean, check_reason text, check_by text, summary text
    )
    where r.id = n.id and (n.check_by <> 'rule' or r.check_by is null or r.check_by = 'rule')
    returning 1
  )
  select count(*)::integer from done;
$$;

revoke execute on function public.sl_apply_checks(jsonb) from public, anon, authenticated;
grant  execute on function public.sl_apply_checks(jsonb) to service_role;

-- LinkedIn company searches go least recently searched first.
alter table public.sl_companies add column if not exists linkedin_searched_at timestamptz;
