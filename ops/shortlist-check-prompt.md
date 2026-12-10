# Shortlist role check (run on the Mac, in Claude Code)

The rules in `shortlist/check.py` place most roles. Some wait for Claude (part A). Others
are let in by a rule and listed with no write-up on their page (part B). The nightly task
does both, B also when nothing was waiting.

First, the Workday boards. Workday turns away GitHub's servers, so the scheduled run
there skips them and they are read from here:

0. `.venv/bin/python -m shortlist.cli boards --only workday`
   takes about an hour. If it fails, say so in the report and carry on.

Part A, roles waiting for a judgement:

1. `.venv/bin/python -m shortlist.cli check-export --parts 20 --size 100`
   writes up to 20 files, `data/shortlist/check/part-01.json` ...
2. Start one `role-checker` helper per file, all at once (never more than 20). Give each
   its batch file and its output file: `part-NN.json` -> `out-NN.json` in the same folder.
3. When all are done: `.venv/bin/python -m shortlist.cli check-import`

Part B, listed roles with no write-up:

4. `.venv/bin/python -m shortlist.cli check-export --thin --parts 20 --size 100`
   clears the folder and writes the listed roles that have no breakdown.
5. Helpers as in step 2, then `.venv/bin/python -m shortlist.cli check-import`
6. `.venv/bin/python -m shortlist.cli report`

To judge shown roles again after the checker's rules change, export them by type
instead of step 1, then carry on from step 2:
`.venv/bin/python -m shortlist.cli check-export --recheck business_growth,program_ops`
