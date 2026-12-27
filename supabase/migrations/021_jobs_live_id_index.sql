-- The Shortlist bridge reads the first system's live jobs in id order, a
-- thousand at a time. The lowest ids are by now all stale, so walking the
-- primary key to the first live job ran past the statement time limit.
-- This index holds live jobs only, already in id order, with the company
-- name the bridge needs beside it.
create index if not exists jobs_live_id_idx
    on public.jobs (id) include (company)
    where is_stale = false;
