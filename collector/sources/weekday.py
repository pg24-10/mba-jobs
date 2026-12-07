"""Weekday's job site (jobs.weekday.works): the public job pages its sitemaps list.

jobs.weekday.works shows jobs gathered from LinkedIn and company careers pages, each on
its own page with the full description. Its robots.txt allows these pages and points to
the sitemaps; nothing else on the site is read (no search, no API). One page a second.

  sitemap.xml -> /sitemaps/jobs/<function>-N.xml (newest first, with the date added)
    -> keep the functions in settings (weekday.functions), added since the window start,
       titles that look like the searches (from the page address), not saved before
    -> open each page: the job is in the page's __NEXT_DATA__ (title, company,
       locations, date added, pay, experience, the description, and the LinkedIn or
       careers-page link it came from) -> keep India jobs

A job that came from LinkedIn carries its LinkedIn id too, so it lands on the same row
as LinkedIn's copy (and fills in that row's description if LinkedIn's page was never
opened).
"""

import json
import re
import time
from datetime import datetime, timezone

import requests

from ..settings import config
from ..text import big_board_title_ok
from . import TimeUp
from .ats import _VERIFY, _plain, in_india

SITE = "https://jobs.weekday.works"
_LOC = re.compile(r"<url>\s*<loc>([^<]+)</loc>\s*(?:<lastmod>([^<]+)</lastmod>)?", re.S)
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_LD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
_LINKEDIN_ID = re.compile(r"linkedin\.com/jobs/view/(?:[^/?#]*-)?(\d{6,})")


def _when(text):
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def slug_title(url):
    """'.../director-product-at-affinity-global-wkdyx3tqp6' -> 'director product'."""
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    return slug.split("-at-", 1)[0].replace("-", " ") if "-at-" in slug else ""


def canonical_id(url):
    return url.rstrip("/").rsplit("/", 1)[-1]


def linkedin_id(link):
    m = _LINKEDIN_ID.search(link or "")
    return m.group(1) if m else None


def _lpa(value, currency):
    """Weekday's pay figures: rupees a year, or already in lakhs when small."""
    if value in (None, "", 0) or (currency and currency.upper() != "INR"):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return round(v / 100000, 1) if v >= 1000 else v


def parse_job(page, url):
    """A job page -> raw job (India or not; the caller checks), or None if it has no job."""
    m = _NEXT.search(page or "")
    try:
        jd = json.loads(m.group(1))["props"]["pageProps"]["jobDetails"] if m else None
    except (ValueError, KeyError, TypeError):
        jd = None
    if not jd or not jd.get("jobTitle"):
        return None
    ld = {}
    for block in _LD.findall(page):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            ld = d
    link = jd.get("careersPageLink") or jd.get("directJobLink")
    li = linkedin_id(link)
    cur = jd.get("salaryCurrencyCode")
    exp = jd.get("minimumExperience")
    return {
        "source": "weekday",
        "source_id": f"weekday:{jd.get('canonicalId') or canonical_id(url)}",
        "extra_source_ids": [f"linkedin:{li}"] if li else [],
        "linkedin_id": li,
        "title": (jd.get("jobTitle") or "").strip(),
        "company": (jd.get("companyName") or "").strip(),
        "location": " / ".join(jd.get("locationList") or []),
        "url": link or url,
        "extra_links": [url],
        "posted_at": jd.get("addedOn") or ld.get("datePosted"),
        "employment_type": jd.get("employmentType"),
        "salary_min_lpa": _lpa(jd.get("minimumSalary"), cur),
        "salary_max_lpa": _lpa(jd.get("maximumSalary"), cur),
        "experience_min": exp if isinstance(exp, (int, float)) and exp >= 0 else None,
        "industry": ld.get("industry") if isinstance(ld.get("industry"), str) else "",
        "apply_on_company_site": bool(link) and not li,
        "description": _plain(jd.get("aboutRole") or ld.get("description")),
    }


class Weekday:
    def __init__(self, log=print):
        s = config("settings").get("weekday") or {}
        self.delay = float(s.get("delay_seconds", 1.0))
        self.functions = list(s.get("functions") or [])
        self.lookback_days = int(s.get("lookback_days", 7))
        self.http = requests.Session()
        self.http.verify = _VERIFY
        self.http.headers["User-Agent"] = "mba-jobs/1.0 (job aggregator for students)"
        self.log = log
        self.requests = 0
        self._last = 0.0

    def _get(self, url):
        time.sleep(max(0.0, self._last + self.delay - time.time()))
        self._last = time.time()
        self.requests += 1
        r = self.http.get(url, timeout=30)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.text

    def listed(self, since):
        """[(url, added)] in the chosen functions, added since `since`, titles like the
        searches; newest first within each function."""
        index = self._get(f"{SITE}/sitemap.xml") or ""
        files = re.findall(r"<loc>([^<]+)</loc>", index)
        wanted = [f for f in files
                  if re.sub(r"-\d+\.xml$", "", f.rsplit("/", 1)[-1]) in self.functions]
        out, seen = [], set()
        for f in wanted:
            body = self._get(f) or ""
            entries = _LOC.findall(body)
            fresh = [(u, _when(d)) for u, d in entries if not since or not _when(d) or _when(d) >= since]
            kept = [(u, d) for u, d in fresh if u not in seen and big_board_title_ok(slug_title(u))]
            seen.update(u for u, _ in kept)
            out += kept
            self.log(f"  weekday {f.rsplit('/', 1)[-1]}: {len(entries)} listed, {len(fresh)} in window, "
                     f"{len(kept)} with titles like the searches")
        return out

    def jobs(self, urls, deadline=None, flush=None, every=100):
        """Open each page; India jobs only. `flush(batch)` saves as it goes."""
        batch, n_india = [], 0
        for n, url in enumerate(urls, 1):
            if deadline and time.time() > deadline:
                raise TimeUp(f"time limit after {n - 1} of {len(urls)} pages", partial=batch)
            try:
                raw = parse_job(self._get(url), url)
            except requests.RequestException as e:
                self.log(f"    weekday {canonical_id(url)}: {e}")
                continue
            if raw and in_india(raw["location"]):
                batch.append(raw)
                n_india += 1
            if flush and len(batch) >= every:
                flush(batch)
                batch = []
            if n % 200 == 0:
                self.log(f"    weekday: {n}/{len(urls)} pages opened, {n_india} in India")
        return batch

