"""IIMjobs: the JSON feed behind its public search page (plain requests, no login).

robots.txt asks for 10 seconds between requests, so that is the pace. The feed
has no description; IIMjobs' own role tags are passed to Claude instead.
IIMPages reads the full text off a posting page for the Shortlist fill step.
"""

import re
import time
from datetime import datetime, timezone

import requests

from ..settings import config

SEARCH_URL = "https://gladiator.iimjobs.com/job/search"
POSTING_DAYS = [1, 3, 7, 15, 30]          # the site's "posted in last N days" choices

try:
    import certifi
    _VERIFY = certifi.where()
except ImportError:
    _VERIFY = True


class IIMJobs:
    def __init__(self, log=print):
        self.delay = float(config("settings")["iimjobs"]["delay_seconds"])
        self.max_pages = int(config("settings")["iimjobs"]["max_pages_per_search"])
        self.http = requests.Session()
        self.http.verify = _VERIFY
        self.http.headers["User-Agent"] = "mba-jobs/1.0 (job aggregator for students)"
        self.log = log
        self.requests = 0
        self._last = 0.0

    def _get(self, params):
        time.sleep(max(0.0, self._last + self.delay - time.time()))
        self._last = time.time()
        self.requests += 1
        r = self.http.get(SEARCH_URL, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def search(self, term, since):
        """All jobs for one phrase posted since `since` (aware datetime)."""
        days = (datetime.now(timezone.utc) - since).total_seconds() / 86400
        posting = next((d for d in POSTING_DAYS if d >= days), POSTING_DAYS[-1])
        cutoff = since.timestamp() * 1000
        out = []
        for page in range(self.max_pages):
            data = self._get({"query": term.replace('"', ""), "page": page,
                              "posting": posting, "industry": ""})
            jobs = data.get("data") or []
            out += [j for j in jobs if (j.get("createdTimeMs") or 0) >= cutoff]
            if not data.get("hasMore") or not jobs:
                break
        return out


def to_raw(job):
    company = ((job.get("companyData") or {}).get("companyName") or "").strip()
    title = (job.get("jobdesignation") or "").strip()
    if not title:                                   # "Paytm - Product Manager"
        title = job.get("title", "")
        if company and title.lower().startswith(company.lower() + " - "):
            title = title[len(company) + 3:]
    locations = [l.get("name") for l in job.get("locations") or [] if l.get("name")]
    if job.get("otherLocation"):
        locations.append(job["otherLocation"])
    tags = ", ".join(t.get("name") for t in job.get("tags") or [] if t.get("name"))
    # minSal/maxSal are already lakhs a year (checked 3 Nov 2026: 3-8 yrs -> 15-22); 99 is the top of their scale
    show_salary = not job.get("hideSal") and (job.get("minSal") or job.get("maxSal"))
    posted = job.get("createdTimeMs")
    return {
        "source": "iimjobs",
        "source_id": f"iimjobs:{job['id']}",
        "url": job.get("jobDetailUrl"),
        "title": title,
        "company": company if not job.get("confidential") else "",
        "location": " / ".join(locations),
        "locations": locations,
        "posted_at": datetime.fromtimestamp(posted / 1000, timezone.utc).isoformat() if posted else None,
        "description": f"IIMjobs role tags: {tags}" if tags else None,
        "experience_min": job.get("min"),
        "experience_max": job.get("max"),
        "salary_min_lpa": job.get("minSal") if show_salary else None,
        "salary_max_lpa": job.get("maxSal") if show_salary else None,
        "work_mode_hint": "remote" if job.get("workFromHome") else None,
        "apply_on_company_site": bool(job.get("applyUrl")) or None,
    }


def posting_text(page_text):
    """The job text out of a posting page's visible text, or None when the page has no
    posting (closed, removed). Two layouts: the usual one has the text between two
    "Apply / Save" button rows; a company-branded one has it after the "Posted ..." line
    and its tags, cut short at "Read more" (the opening part is enough to write from)."""
    parts = page_text.split("Apply\nSave")
    if len(parts) >= 3:
        return parts[1].strip() or None
    m = re.search(r"^Posted .*\n(?:.+\n)*\n", page_text, re.M)       # the line, its tags, a gap
    if not m:
        return None
    rest = page_text[m.end():]
    ends = [i for i in (rest.find("\nRead more\n"), rest.find("\nAbout the Company\n")) if i >= 0]
    return (rest[:min(ends)].strip() or None) if ends else None


class IIMPages:
    """IIMjobs posting pages, one at a time at the robots.txt pace. The job text is put on
    the page by its own script, so the page is opened in a headless browser (Playwright)
    and its visible text read; nothing is clicked. Raises Blocked when Playwright or its
    browser is missing, so the caller can leave these roles for another day."""

    def __init__(self, delay=None):
        self.delay = float(config("settings")["iimjobs"]["delay_seconds"]) if delay is None else delay
        self.wait = 15                                  # seconds to give a page to show its job
        self.requests, self._last, self._play, self._page = 0, 0.0, None, None

    def _open(self):
        from . import Blocked
        try:
            from playwright.sync_api import sync_playwright
            self._play = sync_playwright().start()
            self._page = self._play.chromium.launch(headless=True).new_page()
        except Exception as e:
            self.close()
            raise Blocked(f"no browser to read IIMjobs pages with ({type(e).__name__})")

    def details(self, url):
        """{"description": text} for one posting page, or None when it shows no job."""
        if self._page is None:
            self._open()
        time.sleep(max(0.0, self._last + self.delay - time.time()))
        self._last = time.time()
        self.requests += 1
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception:
            return None
        text, until = None, time.time() + self.wait
        while text is None and time.time() < until:     # the job text arrives a few seconds later
            time.sleep(1)
            try:
                text = posting_text(self._page.inner_text("body"))
            except Exception:                           # the page is still changing under us
                pass
        return {"description": text} if text else None

    def close(self):
        if self._play is not None:
            try:
                self._play.stop()
            except Exception:
                pass
        self._play = self._page = None
