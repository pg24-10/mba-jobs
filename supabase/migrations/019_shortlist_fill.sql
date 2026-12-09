-- Shortlist: remember when a role's original posting was opened to fetch its full text, so the
-- fill step opens each posting once rather than every day.
alter table public.sl_roles add column if not exists filled_at timestamptz;
