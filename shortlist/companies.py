"""The company list, and matching a posting's company name to it.

The list lives in reference/shortlist_companies.txt on the Mac (never uploaded)
and in the sl_companies table. Everything else reads the table.
"""

from functools import lru_cache

from collector.settings import REFERENCE
from collector.text import company_key

LIST_FILE = REFERENCE / "shortlist_companies.txt"


def read_list(path=LIST_FILE):
    """Rows for sl_companies from the list file. The first line for a company wins."""
    rows = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")] + ["", "", "", ""]
        name, sector, grp, aliases, flag = parts[:5]
        key = company_key(name)
        if not key or not sector or key in rows:
            continue
        rows[key] = {"name": name, "company_key": key, "sector": sector, "grp": grp or None,
                     "aliases": [a.strip() for a in aliases.split(",") if a.strip()],
                     "exact": flag.lower() == "x"}
    return list(rows.values())


class Matcher:
    """Which list company a posting belongs to, or None.

    A name matches when it is the company's name or one of its other names, or when
    one of those is its first whole word(s): "Amazon Development Centre" is Amazon.
    Companies marked exact ("Visa", "Target") only match their full names.
    """

    def __init__(self, companies):
        self.full, self.prefix = {}, {}
        for c in companies:
            for name in [c["name"]] + list(c.get("aliases") or []):
                key = company_key(name)
                if not key:
                    continue
                self.full.setdefault(key, c)
                if not c.get("exact") and len(key) >= 3:
                    self.prefix.setdefault(key, c)

    @lru_cache(maxsize=50000)
    def which(self, posted_as):
        key = company_key(posted_as or "")
        if not key:
            return None
        if key in self.full:
            return self.full[key]
        words = key.split()
        for n in range(len(words) - 1, 0, -1):          # longest first: "bain capital" before "bain"
            hit = self.prefix.get(" ".join(words[:n]))
            if hit:
                return hit
        return None


def load(db):
    """The active companies from the database."""
    return db.select("sl_companies", {"select": "id,name,company_key,sector,aliases,exact,ats_type,"
                                                "ats_token,linkedin_company_id,linkedin_searched_at",
                                      "active": "is.true"})
