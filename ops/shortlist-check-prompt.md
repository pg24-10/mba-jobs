# Shortlist role check (run on the Mac, in Claude Code)

The rules in `shortlist/check.py` place most roles. Some wait for Claude (part A). Others
are let in by a rule but have no write-up, and a role is listed only once it has one
(part B). The Mac task does both, twice a day (about 6:30 AM and 2:30 PM), B also when
nothing was waiting. Reading the Workday boards comes last and is capped at 30 minutes, so
a slow board can never hold up the judging.

If the first command fails with a network error, the Mac has probably just woken up: wait
two minutes and try again, up to three times.

Part A, roles waiting for a judgement:

1. `.venv/bin/python -m shortlist.cli check-export --parts 20 --size 100`
   writes up to 20 files, `data/shortlist/check/part-01.json` ...
2. Start one `role-checker` helper per file, all at once (never more than 20). Give each
   its batch file and its output file: `part-NN.json` -> `out-NN.json` in the same folder.
3. When all are done: `.venv/bin/python -m shortlist.cli check-import`
   (leaves a line in `sl_runs` with step `check`)

Part B, roles to write up:

4. `.venv/bin/python -m shortlist.cli check-export --thin --parts 20 --size 100`
   clears the folder and writes the roles that have no breakdown, then the roles whose
   posting was opened again and says more than their write-up was made from. A file holds
   fewer than 100 roles when the postings are long; what does not fit in 20 files waits for
   the next run.
5. Helpers as in step 2, then `.venv/bin/python -m shortlist.cli check-import`
6. `.venv/bin/python -m shortlist.cli report`

Last, the Workday boards. Workday turns away GitHub's servers, so the scheduled run there
skips them and they are read from here:

7. `.venv/bin/python -m shortlist.cli boards --only workday --minutes 30`
   stops starting new boards after 30 minutes and saves what it has. Each run starts at a
   different board. If it fails, say so in the report.

To judge shown roles again after the checker's rules change, export them by type
instead of step 1, then carry on from step 2:
`.venv/bin/python -m shortlist.cli check-export --recheck business_growth,program_ops`
