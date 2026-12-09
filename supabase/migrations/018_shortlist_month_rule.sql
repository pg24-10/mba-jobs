-- The month rule: a role posted more than 31 days ago is no longer shown, whatever else is
-- true of it. The database enforces it, so it holds between collector runs as well.
-- (config/shortlist.yaml carries the same number as max_age_days for the collector's own counts.)

create or replace function public.sl_open(shown boolean, is_stale boolean, posted_at timestamptz, first_seen_at timestamptz)
returns boolean
language sql stable
as $$
  select coalesce(shown, false) and not is_stale
     and coalesce(posted_at, first_seen_at) >= now() - interval '31 days';
$$;
grant execute on function public.sl_open(boolean, boolean, timestamptz, timestamptz) to anon, authenticated, service_role;

drop policy if exists sl_roles_read on public.sl_roles;
create policy sl_roles_read on public.sl_roles for select to anon, authenticated
  using (public.sl_open(shown, is_stale, posted_at, first_seen_at));

-- The site no longer lists companies. The public key can read a company's sector only while
-- that company has a role showing, so the full list of companies we follow stays private.
drop policy if exists sl_companies_read on public.sl_companies;
create policy sl_companies_read on public.sl_companies for select to anon, authenticated
  using (active and exists (
    select 1 from public.sl_roles r
    where r.company_id = sl_companies.id and public.sl_open(r.shown, r.is_stale, r.posted_at, r.first_seen_at)));

create or replace function public.sl_role_detail(role bigint)
returns table (duties text[], looking_for text[], key_skills text[],
               salary_min_lpa numeric, salary_max_lpa numeric, employment_type text)
language sql stable security definer set search_path = public as $$
  select case when cardinality(j.duties) > 0 then j.duties else r.duties end,
         case when cardinality(j.duties) > 0 then coalesce(j.looking_for, '{}') else r.looking_for end,
         case when cardinality(j.duties) > 0 then coalesce(j.key_skills, '{}') else r.key_skills end,
         j.salary_min_lpa, j.salary_max_lpa, coalesce(r.employment_type, j.employment_type)
  from public.sl_roles r
  left join public.jobs j on j.id = r.old_job_id
  where r.id = role and public.sl_open(r.shown, r.is_stale, r.posted_at, r.first_seen_at);
$$;

revoke all on function public.sl_role_detail(bigint) from public;
grant execute on function public.sl_role_detail(bigint) to anon, authenticated;
