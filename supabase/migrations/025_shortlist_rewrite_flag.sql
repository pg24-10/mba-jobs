-- A shown role's posting is opened once more to keep a longer cut of its text (6,000
-- characters where the first system keeps 2,500). When that says more than the write-up was
-- made from, the role is marked here and the next Claude round writes it up again.

alter table public.sl_roles add column if not exists rewrite boolean not null default false;

create index if not exists sl_roles_rewrite_idx on public.sl_roles (id) where rewrite;

-- Clear the mark on roles the round has answered for, whether or not the write-up changed.
create or replace function public.sl_rewritten(ids bigint[])
returns integer
language sql
set search_path = public
as $$
  with done as (
    update public.sl_roles set rewrite = false where id = any(ids) and rewrite returning 1
  )
  select count(*)::integer from done;
$$;

revoke execute on function public.sl_rewritten(bigint[]) from public, anon, authenticated;
grant  execute on function public.sl_rewritten(bigint[]) to service_role;
