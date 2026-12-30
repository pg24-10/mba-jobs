-- Roles found on LinkedIn alone get longer before they stop showing. The company search there
-- only looks back a week and reaches each company about once a week (less when LinkedIn pushes
-- back), so a role was seen once or twice and then taken off seven days later while still open.
drop function if exists public.sl_mark_stale(integer);
create or replace function public.sl_mark_stale(days integer default 7, linkedin_days integer default null)
returns integer
language sql
set search_path = public
as $$
  with done as (
    update public.sl_roles set is_stale = true
    where not is_stale
      and last_seen_at < now() - make_interval(days =>
            case when sources = array['linkedin'] then coalesce(linkedin_days, days) else days end)
    returning 1
  )
  select count(*)::integer from done;
$$;

revoke execute on function public.sl_mark_stale(integer, integer) from public, anon, authenticated;
grant  execute on function public.sl_mark_stale(integer, integer) to service_role;
