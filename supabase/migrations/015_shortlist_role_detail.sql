-- Shortlist job page: the breakdown of one role (what the job is, what they want, skills, pay).
-- It is read from the first system's row for the same job, so nothing is copied or kept twice.
-- Only a role that is showing on the site can be asked for, and only these fields come back.

create or replace function public.sl_role_detail(role bigint)
returns table (duties text[], looking_for text[], key_skills text[],
               salary_min_lpa numeric, salary_max_lpa numeric, employment_type text)
language sql stable security definer set search_path = public as $$
  select coalesce(j.duties, '{}'), coalesce(j.looking_for, '{}'), coalesce(j.key_skills, '{}'),
         j.salary_min_lpa, j.salary_max_lpa, coalesce(r.employment_type, j.employment_type)
  from public.sl_roles r
  left join public.jobs j on j.id = r.old_job_id
  where r.id = role and r.shown and not r.is_stale;
$$;

revoke all on function public.sl_role_detail(bigint) from public;
grant execute on function public.sl_role_detail(bigint) to anon, authenticated;
