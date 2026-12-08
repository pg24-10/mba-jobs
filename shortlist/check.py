"""The role check.

Two stages. Rules (this file, free and instant) turn away what is plainly not a
fit and wave through what plainly is. What the rules cannot place waits for
Claude: `export` writes those roles to files, a helper reads each file and
writes its answers, `import` saves them. Until Claude has answered, a role the
rules could not place is not shown.
"""

import json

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
                                  "is_stale": "is.false", "order": "id.desc"})[: parts * size]
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    for old in CHECK_DIR.glob("*.json"):
        old.unlink()
    files = []
    for n in range(0, len(todo), size):
        rows = [{"id": r["id"], "company": r["company"],
                 "sector": sectors.get(companies.get(r["company_id"], {}).get("sector"), ""),
                 "title": r["title"], "city": r["location_city"],
                 "years": [r["experience_min"], r["experience_max"]],
                 "about": (r["brief"] or "")[:2500]} for r in todo[n:n + size]]
        path = CHECK_DIR / f"part-{n // size + 1:02d}.json"
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
        files.append(path)
    log(f"{len(todo)} roles waiting, written to {len(files)} files in {CHECK_DIR}")
    return files


def import_answers(db, model="claude-haiku", log=print):
    """Read every out-NN.json the helpers wrote and save the answers."""
    kinds = set(cfg()["role_types"]) | {"none"}
    rows, bad = [], 0
    for path in sorted(CHECK_DIR.glob("out-*.json")):
        try:
            answers = json.loads(path.read_text())
        except ValueError:
            log(f"  {path.name}: not valid JSON, skipped")
            continue
        for a in answers:
            if not isinstance(a, dict) or not isinstance(a.get("id"), int) or a.get("role_type") not in kinds:
                bad += 1
                continue
            rows.append({"id": a["id"], "role_type": a["role_type"], "shown": a["role_type"] != "none",
                         "check_reason": str(a.get("reason") or "")[:300], "check_by": model,
                         "summary": (str(a["summary"])[:400] if a.get("summary") else None)})
    saved = 0
    for i in range(0, len(rows), 500):
        saved += db.rpc("sl_apply_checks", rows=rows[i:i + 500]) or 0
    log(f"{saved} answers saved ({sum(r['shown'] for r in rows)} shown), {bad} unusable")
    return saved
