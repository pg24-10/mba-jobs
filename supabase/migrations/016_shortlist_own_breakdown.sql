-- A role keeps its own breakdown (what the job is, what they want, skills) when the first
-- system has none for it: the role checker writes it, and the job page falls back to it.

alter table public.sl_roles
  add column if not exists duties      text[] not null default '{}',
  add column if not exists looking_for text[] not null default '{}',
  add column if not exists key_skills  text[] not null default '{}';

-- Save breakdowns, many at a time. A summary already there is kept.
create or replace function public.sl_apply_breakdowns(rows jsonb)
returns integer
language sql
set search_path = public
as $$
  with done as (
    update public.sl_roles r set
      duties      = n.duties,
      looking_for = coalesce(n.looking_for, '{}'),
      key_skills  = coalesce(n.key_skills, '{}'),
      summary     = coalesce(r.summary, n.summary)
    from jsonb_to_recordset(rows) as n(
      id bigint, duties text[], looking_for text[], key_skills text[], summary text
    )
    where r.id = n.id and cardinality(n.duties) > 0
    returning 1
  )
  select count(*)::integer from done;
$$;

revoke execute on function public.sl_apply_breakdowns(jsonb) from public, anon, authenticated;
grant  execute on function public.sl_apply_breakdowns(jsonb) to service_role;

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
  where r.id = role and r.shown and not r.is_stale;
$$;

revoke all on function public.sl_role_detail(bigint) from public;
grant execute on function public.sl_role_detail(bigint) to anon, authenticated;
