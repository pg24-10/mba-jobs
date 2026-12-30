"""Shortlist commands:  python -m shortlist.cli <command>

  load-companies   read the private list file into sl_companies (Mac only)
  find-boards      look for a careers board at companies that have none
  bridge           copy the first system's live jobs at list companies
  boards           read the companies' own careers boards (--only workday on the Mac)
  linkedin         search LinkedIn company by company
  fill             open the original posting of each shown role once: longer text, years asked for
  daily            what the scheduled run does: boards, linkedin, bridge, fill, live, stale marking, clean-up
  live             open older roles again and take off the ones whose posting has closed
  years            read the years asked for from the text of shown roles that state none
  years-open       catch-up: open those roles' postings again (--only indeed|boards|linkedin|naukri)
  years-save       catch-up: save what years-open read (--thin: count only, save nothing)
  text-open        catch-up: open every shown role's posting for the longer text (--only as above)
  text-save        catch-up: save what text-open read
  cleanup          delete the first system's long-closed jobs and the text of turned-away roles
  check-export     write the roles waiting for Claude to files (--thin: roles to write up, new
                   ones first, then those whose posting text grew)
  check-import     save Claude's answers
  report           counts
"""

import argparse
import time
from collections import Counter

from collector.db import DB
from collector.settings import machine

from . import check, collect
from . import companies as co


def run(db, step, fn):
    """Run one step and leave a line in sl_runs."""
    row = db.insert("sl_runs", {"step": step, "machine": machine()})
    run_id = (row[0] if isinstance(row, list) else row or {}).get("id")
    found = new = None
    note = None
    try:
        out = fn()
        if isinstance(out, tuple):
            found, new = out
    except Exception as e:
        note = f"failed: {e}"[:500]
        raise
    finally:
        if run_id:
            db.update("sl_runs", {"id": run_id}, {"finished_at": collect.now().isoformat(),
                                                  "found": found, "new_roles": new, "note": note})


def cleanup(db, rounds=40):
    """Small batches, so no single call runs long. Whatever is left waits for the next night."""
    jobs = briefs = 0
    for _ in range(rounds):
        out = db.rpc("sl_cleanup", days=14, batch=2000) or [{}]
        row = out[0] if isinstance(out, list) else out
        gone, cleared = row.get("jobs_gone") or 0, row.get("briefs_cleared") or 0
        jobs, briefs = jobs + gone, briefs + cleared
        if not gone and not cleared:
            break
    print(f"  clean-up: {jobs} closed jobs deleted, {briefs} turned-away texts emptied")
    return jobs, briefs


def load_companies(db):
    rows = co.read_list()
    for i in range(0, len(rows), 200):
        db.upsert("sl_companies", rows[i:i + 200], on_conflict="company_key")
    print(f"{len(rows)} companies loaded")
    collect.copy_boards(db)


def report(db):
    comps = co.load(db)
    print(f"companies: {len(comps)}  with a board: "
          f"{sum(c.get('ats_type') not in (None, 'none') for c in comps)}")
    roles = db.select("sl_roles", {"select": "shown,role_type,check_by,company", "is_stale": "is.false"})
    state = Counter("shown" if r["shown"] else "waiting" if r["shown"] is None else "turned away" for r in roles)
    print(f"live roles: {len(roles)}  {dict(state)}")
    print("shown by type:", dict(Counter(r["role_type"] for r in roles if r["shown"]).most_common()))
    print("companies with a shown role:", len({r["company"] for r in roles if r["shown"]}))


# The scheduled run is cut off after 240 minutes. Its search may use `--minutes`; everything up
# to and including opening postings must be done this many minutes after that, which leaves
# time to mark stale roles and clean up.
FILL_EXTRA_MINUTES = 60


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command")
    p.add_argument("--most", type=int, help="linkedin / find-boards: how many companies; fill: how many roles")
    p.add_argument("--minutes", type=float, help="linkedin / boards: stop after this long")
    p.add_argument("--parts", type=int, default=20, help="check-export: how many files")
    p.add_argument("--size", type=int, default=100, help="check-export: roles per file")
    p.add_argument("--thin", action="store_true", help="check-export: shown roles with no breakdown instead")
    p.add_argument("--unread", action="store_true", help="check-export: shown roles a rule let in, unread by Claude")
    p.add_argument("--recheck", help="check-export: shown roles of these types instead (comma-separated)")
    p.add_argument("--only", help="boards: read only these kinds of board (comma-separated, e.g. workday)")
    p.add_argument("--skip", help="boards / daily: leave these kinds of board out")
    a = p.parse_args()
    kinds = lambda v: v.split(",") if v else None
    db = DB()
    steps = {
        "load-companies": lambda: load_companies(db),
        "find-boards": lambda: collect.discover_boards(db, a.most),
        "bridge": lambda: run(db, "bridge", lambda: collect.bridge(db)),
        "boards": lambda: run(db, "boards", lambda: collect.boards(db, only=kinds(a.only), skip=kinds(a.skip),
                                                             minutes=a.minutes if a.command == "boards" else None)),
        "linkedin": lambda: run(db, "linkedin", lambda: collect.linkedin(db, most=a.most, minutes=a.minutes)),
        "fill": lambda: run(db, "fill", lambda: collect.fill(db, most=a.most)),
        "check-export": lambda: (check.export_unread(db, a.parts, a.size) if a.unread else
                                 check.export_thin(db, a.parts, a.size) if a.thin
                                 else check.export(db, a.parts, a.size, recheck=a.recheck)),
        "check-import": lambda: run(db, "check", lambda: check.import_answers(db)),
        "live": lambda: run(db, "live", lambda: collect.live_check(db, most=a.most, minutes=a.minutes)),
        "years": lambda: run(db, "years", lambda: collect.read_missing_years(db)),
        "years-open": lambda: collect.open_years(db, a.only or "indeed"),
        "text-open": lambda: collect.open_years(db, a.only or "indeed", full=True),
        "text-save": lambda: run(db, "fill", lambda: collect.save_text(db)),
        "years-save": lambda: run(db, "years", lambda: collect.save_years(db, dry=a.thin)),
        "cleanup": lambda: run(db, "cleanup", lambda: cleanup(db)),
        "report": lambda: report(db),
    }
    if a.command == "daily":
        began = time.time()
        if a.minutes:        # opening postings gets what is left of the search's time plus a little,
            # never less than ten minutes, so the steps after it always run
            steps["fill"] = lambda: run(db, "fill", lambda: collect.fill(
                db, most=a.most, minutes=max(10, a.minutes + FILL_EXTRA_MINUTES - (time.time() - began) / 60)))
        steps["live"] = lambda: run(db, "live", lambda: collect.live_check(db))   # its own time limit (config)
        for step in ("boards", "linkedin", "bridge", "fill", "live"):
            try:
                steps[step]()
            except Exception as e:                 # one step failing never stops the others
                print(f"{step} failed: {e}")
        collect.mark_stale(db)
        try:
            steps["cleanup"]()
        except Exception as e:
            print(f"cleanup failed: {e}")
        report(db)
    elif a.command in steps:
        steps[a.command]()
    else:
        p.error(f"unknown command {a.command}")


if __name__ == "__main__":
    main()
