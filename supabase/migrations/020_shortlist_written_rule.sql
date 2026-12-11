-- The write-up rule: a role is listed only once it has a write-up, its own or the first
-- system's. A role a rule lets in at midday waits for the nightly check to write it up, and
-- a role whose posting says too little to write from stays off the site.
-- A write-up may now be partial: what they are looking for, with no duties, is kept.

-- The rule looks the role up by id, as the table's owner: the public key cannot read the
-- write-up columns or the first system's job id itself, so a policy naming them is refused.
create or replace function public.sl_written(role bigint)
returns boolean
language sql stable security definer set search_path = public cost 1000
as $$
  select cardinality(r.duties) > 0 or cardinality(r.looking_for) > 0
      or exists (select 1 from public.jobs j where j.id = r.old_job_id and cardinality(j.duties) > 0)
  from public.sl_roles r where r.id = role;
$$;
revoke all on function public.sl_written(bigint) from public;
grant execute on function public.sl_written(bigint) to anon, authenticated, service_role;

drop policy if exists sl_roles_read on public.sl_roles;
create policy sl_roles_read on public.sl_roles for select to anon, authenticated
  using (public.sl_open(shown, is_stale, posted_at, first_seen_at) and public.sl_written(id));

drop policy if exists sl_companies_read on public.sl_companies;
create policy sl_companies_read on public.sl_companies for select to anon, authenticated
  using (active and exists (
    select 1 from public.sl_roles r
    where r.company_id = sl_companies.id and public.sl_open(r.shown, r.is_stale, r.posted_at, r.first_seen_at)
      and public.sl_written(r.id)));

-- Save write-ups, many at a time. A summary already there is kept.
create or replace function public.sl_apply_breakdowns(rows jsonb)
returns integer
language sql
set search_path = public
as $$
  with done as (
    update public.sl_roles r set
      duties      = coalesce(n.duties, '{}'),
      looking_for = coalesce(n.looking_for, '{}'),
      key_skills  = coalesce(n.key_skills, '{}'),
      summary     = coalesce(r.summary, n.summary)
    from jsonb_to_recordset(rows) as n(
      id bigint, duties text[], looking_for text[], key_skills text[], summary text
    )
    where r.id = n.id and (cardinality(n.duties) > 0 or cardinality(n.looking_for) > 0)
    returning 1
  )
  select count(*)::integer from done;
$$;
