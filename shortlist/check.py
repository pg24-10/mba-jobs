"""The role check.

Two stages. Rules (this file, free and instant) turn away what is plainly not a
fit and wave through what plainly is. What the rules cannot place waits for
Claude: `export` writes those roles to files, a helper reads each file and
writes its answers, `import` saves them. Until Claude has answered, a role the
rules could not place is not shown.
"""

import json
from datetime import datetime, timedelta, timezone

from collector.settings import DATA, config
from collector.text import excluded_by, fold, phrase_pattern

CHECK_DIR = DATA / "shortlist" / "check"       # git-ignored working files


def cfg():
    return config("shortlist")


class Rules:
    def __init__(self):
        c = cfg()
        self.types = [(key, phrase_pattern(t["titles"])) for key, t in c["role_types"].items()]
        self.never = phrase_pattern(c["never_titles"])
        self.senior = phrase_pattern(c["senior_titles"])
        self.senior_ok = phrase_pattern(c["senior_exceptions"])
        self.tech = phrase_pattern(c["tech_titles"])
        self.tech_ok = phrase_pattern(c["tech_exceptions"])
        self.ask = phrase_pattern(c["ask_claude_titles"])
        self.min_fit = c["rule_min_fit"]
        self.max_exp = c["max_experience_min"]
        self.from_function = c["from_function"]
        self.never_functions = set(c["never_functions"])

    def type_of(self, title):
        t = fold(title)
        return next((key for key, pat in self.types if pat.search(t)), None)

    def decide(self, role, old=None):
        """(shown, role_type, reason). shown None = the rules cannot say, ask Claude.
        `old` is the first system's tags for the same job, when it has them."""
        title = fold(role["title"])
        kind = self.type_of(role["title"])
        hit = excluded_by(role["title"])
        if hit:
            return False, "none", f"title: {hit}"
        if fold(role.get("employment_type") or "") in ("internship", "intern"):
            return False, "none", "internship"
        hit = self.never.search(title)
        if hit and not kind:
            return False, "none", f"title: {hit.group(0)}"
        hit = self.tech.search(self.tech_ok.sub(" ", title))
        if hit and kind != "product":
            return False, "none", f"title: {hit.group(0)}"
        if self.senior.search(self.senior_ok.sub(" ", title)):
            return False, "none", "too senior for the range"
        exp = role.get("experience_min")
        if exp is not None and float(exp) > self.max_exp:
            return False, "none", f"asks for {exp:g}+ years"

        if old and old.get("function"):                      # already read by Claude once
            if old.get("seniority") in ("director", "cxo"):
                return False, "none", "too senior for the range"
            fit = old.get("fit_score")
            # A title that names a role type, or a high score, outweighs the first
            # system's "specialist" and "entry level" tags: those go to Claude instead.
            strong = (fit or 0) >= self.min_fit
            if old["function"] in self.never_functions or old.get("hands_on"):
                if not (kind and strong):
                    return False, "none", "specialist work, not a management role"
                return None, kind, "rules cannot place it"
            if fit is not None and fit <= 2:
                return False, "none", f"first system: fit {fit}"
            if old.get("seniority") == "entry" and kind != "leadership_programme":
                if not strong:
                    return False, "none", "entry level, not a programme"
                return None, kind, "rules cannot place it"
            kind = kind or self.from_function.get(old["function"])
            if kind and (fit or 0) >= self.min_fit and not self.ask.search(title):
                return True, kind, f"first system: {old['function']}, fit {fit}"
            return None, kind, "rules cannot place it"
        if kind and exp is not None and exp >= 1 and not self.ask.search(title):
            return True, kind, "title and experience"
        return None, kind, "rules cannot place it"


# ------------------------------------------------------------------ Claude's turn

FILE_CHARS = 200_000     # posting text in one file: about what one helper reads comfortably


def _write(todo, size, parts, log, what):
    """Write the roles to at most `parts` files, each holding up to `size` roles and no more
    posting text than one helper can read; what does not fit waits for the next round."""
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    for old in CHECK_DIR.glob("*.json"):
        old.unlink()
    groups, chars = [[]], 0
    for row in todo:
        n = len(row.get("about") or "")
        if groups[-1] and (len(groups[-1]) >= size or chars + n > FILE_CHARS):
            groups.append([])
            chars = 0
        groups[-1].append(row)
        chars += n
    groups = [g for g in groups if g][:parts]
    left = len(todo) - sum(map(len, groups))
    todo, files = [r for g in groups for r in g], []
    for n, group in enumerate(groups, 1):
        path = CHECK_DIR / f"part-{n:02d}.json"
        path.write_text(json.dumps(group, ensure_ascii=False, indent=1))
        files.append(path)
    if left:
        log(f"{left} more wait for the next round")
    log(f"{len(todo)} roles {what}, written to {len(files)} files in {CHECK_DIR}")
    return files


def export(db, parts, size, log=print, recheck=None):
    """Write the roles waiting for Claude to data/shortlist/check/part-NN.json.
    With `recheck` (role types, comma-separated) it writes the shown roles of those
    types instead, to be judged again after the checker's rules change."""
    companies = {c["id"]: c for c in db.select("sl_companies", {"select": "id,sector"})}
    sectors = cfg()["sectors"]
    todo = db.select("sl_roles", {"select": "id,company_id,company,title,location_city,experience_min,"
                                            "experience_max,brief",
                                  **({"shown": "is.true", "role_type": f"in.({recheck})"} if recheck
                                     else {"shown": "is.null"}),
                                  "is_stale": "is.false", "order": "id.desc"})
    rows = [{"id": r["id"], "company": r["company"],
             "sector": sectors.get(companies.get(r["company_id"], {}).get("sector"), ""),
             "title": r["title"], "city": r["location_city"],
             "years": [r["experience_min"], r["experience_max"]],
             "about": (r["brief"] or "")[:cfg()["posting_chars"]]} for r in todo]
    return _write(rows, size, parts, log, "waiting")


def export_unread(db, parts, size, log=print):
    """Write the shown roles a rule let in without Claude reading the posting, with the posting
    text, so each is judged on what the job is and not only on its title."""
    companies = {c["id"]: c for c in db.select("sl_companies", {"select": "id,sector"})}
    sectors = cfg()["sectors"]
    since = (datetime.now(timezone.utc) - timedelta(days=cfg()["max_age_days"])).isoformat()
    roles = [r for r in db.select("sl_roles", {
                 "select": "id,company_id,company,title,location_city,experience_min,experience_max,brief,"
                           "old_job_id,posted_at,first_seen_at",
                 "shown": "is.true", "is_stale": "is.false", "check_by": "eq.rule", "order": "id.desc"})
             if (r["posted_at"] or r["first_seen_at"]) >= since]
    old, ids = {}, [r["old_job_id"] for r in roles if r["old_job_id"]]
    for i in range(0, len(ids), 150):
        for j in db.select("jobs", {"select": "id,description_trimmed",
                                    "id": f"in.({','.join(map(str, ids[i:i + 150]))})"}):
            old[j["id"]] = j["description_trimmed"] or ""
    rows, short = [], 0
    for r in roles:
        text = max(r["brief"] or "", old.get(r["old_job_id"]) or "", key=len)
        if len(text) < MIN_TEXT:                   # nothing to read yet; the fill step comes first
            short += 1
            continue
        rows.append({"id": r["id"], "company": r["company"],
                     "sector": sectors.get(companies.get(r["company_id"], {}).get("sector"), ""),
                     "title": r["title"], "city": r["location_city"],
                     "years": [r["experience_min"], r["experience_max"]], "about": text[:cfg()["posting_chars"]]})
    log(f"{short} more have too little posting text to judge from")
    return _write(rows, size, parts, log, "let in by a rule, unread")


MIN_TEXT = 300      # below this a posting says too little to write a breakdown from


def export_thin(db, parts, size, log=print):
    """Write the shown roles to write up: first those with no breakdown at all (the site keeps
    these back until they have one, migration 020), then those whose posting was opened again
    and says more than their write-up was made from (`rewrite`, migration 025). Both need
    enough posting text to write from."""
    cols = "id,company,title,brief,old_job_id,summary,duties,rewrite,posted_at,first_seen_at"
    live = {"select": cols, "shown": "is.true", "is_stale": "is.false", "order": "id.desc"}
    roles = db.select("sl_roles", {**live, "duties": "eq.{}", "looking_for": "eq.{}"})
    have = {r["id"] for r in roles}
    again = [r for r in db.select("sl_roles", {**live, "rewrite": "is.true"}) if r["id"] not in have]
    since = (datetime.now(timezone.utc) - timedelta(days=cfg()["max_age_days"])).isoformat()
    roles = [r for r in roles + again
             if (r.get("posted_at") or r.get("first_seen_at") or since) >= since]   # past it: hidden anyway
    old, ids = {}, [r["old_job_id"] for r in roles if r["old_job_id"]]
    for i in range(0, len(ids), 150):
        for j in db.select("jobs", {"select": "id,duties,description_trimmed",
                                    "id": f"in.({','.join(map(str, ids[i:i + 150]))})"}):
            old[j["id"]] = j
    rows, short = [], 0
    for r in roles:
        j, redo = old.get(r["old_job_id"]) or {}, r["id"] not in have
        if j.get("duties") and not redo:
            continue
        text = max(r["brief"] or "", j.get("description_trimmed") or "", key=len)
        if len(text) < MIN_TEXT:
            short += 1
            continue
        rows.append({"id": r["id"], "company": r["company"], "title": r["title"],
                     "has_summary": bool(r["summary"]), "about": text[:cfg()["posting_chars"]],
                     **({"rewrite": True} if redo else {})})
    log(f"{short} more have too little posting text to write from")
    return _write(rows, size, parts, log, "to write up")


def _lines(value, most=6, width=220):
    if not isinstance(value, list):
        return []
    return [str(v).strip()[:width] for v in value if isinstance(v, str) and v.strip()][:most]


def import_answers(db, model="claude-haiku", log=print):
    """Read every out-NN.json the helpers wrote and save the answers: the check itself when
    an answer carries a role type, and the breakdown when it carries one."""
    kinds = set(cfg()["role_types"]) | {"none"}
    rows, breakdowns, bad = [], [], 0
    again = set()                # sent only for a new write-up: already judged, not judged again
    for path in CHECK_DIR.glob("part-*.json"):
        try:
            again |= {r["id"] for r in json.loads(path.read_text()) if r.get("rewrite")}
        except (ValueError, TypeError, KeyError):
            pass
    redone = set()
    for path in sorted(CHECK_DIR.glob("out-*.json")):
        try:
            answers = json.loads(path.read_text())
        except ValueError:
            log(f"  {path.name}: not valid JSON, skipped")
            continue
        for a in answers if isinstance(answers, list) else []:
            if not isinstance(a, dict) or not isinstance(a.get("id"), int):
                bad += 1
                continue
            summary = str(a["summary"])[:400] if a.get("summary") else None
            duties = _lines(a.get("duties"))
            checked = a.get("role_type") in kinds
            redone.add(a["id"])                            # read from the text as it is now
            if a["id"] in again:
                if checked and a["role_type"] == "none":
                    continue                               # keeps the write-up it has
            elif checked:
                rows.append({"id": a["id"], "role_type": a["role_type"], "shown": a["role_type"] != "none",
                             "check_reason": str(a.get("reason") or "")[:300], "check_by": model,
                             "summary": summary})
            wanted = _lines(a.get("looking_for"))
            if (duties or wanted) and a.get("role_type") != "none":   # either half is worth keeping
                breakdowns.append({"id": a["id"], "duties": duties, "looking_for": wanted,
                                   "key_skills": _lines(a.get("skills"), most=8, width=40), "summary": summary})
            elif not checked:
                bad += 1
    saved = written = 0
    for i in range(0, len(rows), 500):
        saved += db.rpc("sl_apply_checks", rows=rows[i:i + 500]) or 0
    for i in range(0, len(breakdowns), 500):
        written += db.rpc("sl_apply_breakdowns", rows=breakdowns[i:i + 500]) or 0
    if redone:
        db.rpc("sl_rewritten", ids=sorted(redone))
    log(f"{saved} answers saved ({sum(r['shown'] for r in rows)} shown), {written} breakdowns saved, {bad} unusable")
    return saved + written, sum(r["shown"] for r in rows)
