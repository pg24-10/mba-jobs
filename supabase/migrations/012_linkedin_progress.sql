-- LinkedIn coverage (Dec 2026).
-- search_progress: when each search (one search group in one city) last finished, so the
-- next time it runs it looks back to then instead of a fixed 1 day.
-- jobs.detail_tries: how often the LinkedIn detail machines opened a job's page without
-- getting a description; after a few tries it is left alone.

create table if not exists public.search_progress (
  source      text        not null,
  step        text        not null,          -- "<group id>|<city name>"
  finished_at timestamptz not null,          -- when the finished search started
  primary key (source, step)
);
alter table public.search_progress enable row level security;   -- collector only (service key)

alter table public.jobs add column if not exists detail_tries smallint not null default 0;
