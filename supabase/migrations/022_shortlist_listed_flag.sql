-- The site's list used to time out now and then: to decide whether a role may be read, the
-- database looked up its write-up (and the first system's job) once per row, for all 58,000
-- rows, inside the public key's 3-second limit. Now "has a write-up" is a stored column kept
-- up to date as rows change, and the listed roles have small indexes of their own.

alter table public.sl_roles add column if not exists written boolean not null default false;
-- The moment a role first appeared on the site. "New" on the site counts from here.
alter table public.sl_roles add column if not exists listed_at timestamptz;

-- A shown role with no write-up of its own takes the first system's, so the role no longer
-- depends on that job staying in the database.
update public.sl_roles r
set duties = j.duties, looking_for = coalesce(j.looking_for, '{}'), key_skills = coalesce(j.key_skills, '{}')
from public.jobs j
where j.id = r.old_job_id and r.shown and cardinality(j.duties) > 0
  and coalesce(cardinality(r.duties), 0) = 0 and coalesce(cardinality(r.looking_for), 0) = 0;

update public.sl_roles set written = true
where coalesce(cardinality(duties), 0) > 0 or coalesce(cardinality(looking_for), 0) > 0;

update public.sl_roles set listed_at = least(first_seen_at, now()) where shown and written;

create or replace function public.sl_roles_keep()
returns trigger
language plpgsql
set search_path = public
as $$
declare j record;
begin
  if new.shown and new.old_job_id is not null
     and coalesce(cardinality(new.duties), 0) = 0 and coalesce(cardinality(new.looking_for), 0) = 0 then
    select o.duties, o.looking_for, o.key_skills into j
    from public.jobs o where o.id = new.old_job_id and cardinality(o.duties) > 0;
    if found then
      new.duties := j.duties;
      new.looking_for := coalesce(j.looking_for, '{}');
      new.key_skills := coalesce(j.key_skills, '{}');
    end if;
  end if;
  new.written := coalesce(cardinality(new.duties), 0) > 0 or coalesce(cardinality(new.looking_for), 0) > 0;
  if new.listed_at is null and new.shown and new.written then
    new.listed_at := now();
  end if;
  return new;
end;
$$;

drop trigger if exists sl_roles_keep on public.sl_roles;
create trigger sl_roles_keep before insert or update on public.sl_roles
  for each row execute function public.sl_roles_keep();

create index if not exists sl_roles_listed_idx on public.sl_roles (id desc)
  where shown and not is_stale and written;
create index if not exists sl_roles_listed_company_idx on public.sl_roles (company_id)
  where shown and not is_stale and written;
create index if not exists sl_roles_old_job_idx on public.sl_roles (old_job_id)
  where old_job_id is not null;

grant select (written, listed_at) on public.sl_roles to anon, authenticated;

-- Same rule as sl_open() plus the write-up, spelled out so the indexes above are used.
drop policy if exists sl_roles_read on public.sl_roles;
create policy sl_roles_read on public.sl_roles for select to anon, authenticated
  using (shown and not is_stale and written
         and coalesce(posted_at, first_seen_at) >= now() - interval '31 days');

drop policy if exists sl_companies_read on public.sl_companies;
create policy sl_companies_read on public.sl_companies for select to anon, authenticated
  using (active and exists (
    select 1 from public.sl_roles r
    where r.company_id = sl_companies.id and r.shown and not r.is_stale and r.written
      and coalesce(r.posted_at, r.first_seen_at) >= now() - interval '31 days'));

drop function if exists public.sl_written(bigint);

-- The role page: the write-up is now always the role's own. Pay still comes from the first
-- system's job while that job exists.
create or replace function public.sl_role_detail(role bigint)
returns table(duties text[], looking_for text[], key_skills text[], salary_min_lpa numeric,
              salary_max_lpa numeric, employment_type text)
language sql stable security definer set search_path = public
as $$
  select r.duties, r.looking_for, r.key_skills,
         j.salary_min_lpa, j.salary_max_lpa, coalesce(r.employment_type, j.employment_type)
  from public.sl_roles r
  left join public.jobs j on j.id = r.old_job_id
  where r.id = role and r.written and public.sl_open(r.shown, r.is_stale, r.posted_at, r.first_seen_at);
$$;
