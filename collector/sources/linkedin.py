"""LinkedIn, public guest pages only. No login, no cookies, no Voyager API.

Pacing: 2-3 s between requests with jitter, never under 1.5 s, and a short
break every few hundred requests. A single 429/999 is first tried again after a
short wait (15, 30, 60 s by default): LinkedIn sometimes refuses about 1 request
in 3 at random while letting the next one through (seen on campus Wi-Fi, 28 Nov
2026). Only when those retries are used up does it count as a push-back. A
push-back (or LinkedIn going quiet while the internet is up) rests for the next entry in `block_rests_minutes` (5, 5, 10, 10,
20, 20, 30, 30) and keeps a doubled delay for a while; once the rests run out the
run raises Blocked so the caller can mark LinkedIn "pending" (keeping the jobs
finished so far).
"""

import html
import os
import random
import re
import time
from urllib.parse import parse_qs, urlparse

import requests

from ..net import online, wait_until_online
from ..settings import config
from . import Blocked, NetworkDown, TimeUp

SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
CLOSED = re.compile(r"closed-job__flavor--closed|No longer accepting applications")
COMPANY_URL = "https://www.linkedin.com/company/{slug}"
JOB_URL = "https://www.linkedin.com/jobs/view/{job_id}"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

try:
    import certifi
    _VERIFY = certifi.where()
except ImportError:
    _VERIFY = True


def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def _grab(chunk, cls):
    m = re.search(r'class="[^"]*' + cls + r'[^"]*"[^>]*>(.*?)</', chunk, re.S)
    return _text(m.group(1)) if m else ""


def parse_cards(body):
    jobs = []
    for chunk in re.split(r"<li[ >]", body)[1:]:
        m = re.search(r"urn:li:jobPosting:(\d+)", chunk)
        if not m:
            continue
        company = _grab(chunk, "base-search-card__subtitle")
        slug = re.search(r'href="https://[a-z]+\.linkedin\.com/company/([^?"/]+)', chunk)
        posted = re.search(r'<time[^>]*datetime="([^"]+)"', chunk)
        jobs.append({
            "id": m.group(1),
            "title": _grab(chunk, "base-search-card__title"),
            "company": company,
            "company_slug": slug.group(1) if slug else "",
            "location": _grab(chunk, "job-search-card__location"),
            "posted": posted.group(1) if posted else None,
            "salary": _grab(chunk, "job-search-card__salary-info"),
        })
    return jobs


class LinkedIn:
    def __init__(self, log=print):
        s = config("settings")["linkedin"]
        self.delay = float(s["delay_seconds"])
        self.min_delay = float(s["min_delay_seconds"])
        self.max_pages = int(s["max_pages_per_search"])
        # rests after each push-back, in minutes; once they run out the step stops (Blocked)
        # LINKEDIN_BLOCK_RESTS_MINUTES="5,10" (set on GitHub) gives up sooner: there a block
        # outlasts any rest, so waiting out all eight only burns machine time
        rests = os.environ.get("LINKEDIN_BLOCK_RESTS_MINUTES")
        rests = [m for m in rests.split(",") if m.strip()] if rests else s.get("block_rests_minutes", [5, 10, 20])
        self.block_rests = [float(m) * 60 for m in rests]
        # short waits (seconds) before retrying a one-off 429/999; after these, a real push-back
        self.quick_retries = [float(x) for x in s.get("quick_retry_seconds", [15, 30, 60])]
        self.slow_for = int(s.get("slow_after_block_requests", 100))
        self.slow_left = 0
        self.rest_every = int(s.get("rest_every_requests", 0))
        self.rest_minutes = float(s.get("rest_minutes", 0))
        self.offline_wait = float(s.get("offline_wait_minutes", 30)) * 60
        self.wait = self.delay
        self.blocks = 0
        self.requests = 0
        self.log = log
        self.http = requests.Session()
        self.http.verify = _VERIFY
        self.http.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        self._last = 0.0
        self.deadline = None          # time.time() value; past it, stop with TimeUp
        self.last_status = None       # HTTP status of the last answer (None behind a sign-in wall)

    def _time_left(self, needed=0.0):
        if self.deadline and time.time() + needed >= self.deadline:
            raise TimeUp("time limit for this run reached")

    def _get(self, url, params=None):
        """GET with pacing and back-off. Returns body text, or None for a 4xx/5xx.
        A network drop waits for the internet; if it stays down, raises NetworkDown
        (never a silent "no results"). LinkedIn going quiet counts as a push-back."""
        timeouts = 0
        quick = 0                                             # short retries used on this request
        while True:
            self._time_left()
            pause = max(self.min_delay, self.wait + random.uniform(-0.5, 0.8))
            time.sleep(max(0.0, self._last + pause - time.time()))
            self._last = time.time()
            self.requests += 1
            if self.rest_every and self.requests % self.rest_every == 0:
                self._time_left(self.rest_minutes * 60)
                self.log(f"  {self.requests} LinkedIn requests: short {self.rest_minutes:.0f}-minute break")
                time.sleep(self.rest_minutes * 60)
            try:
                r = self.http.get(url, params=params, timeout=30)
            except requests.RequestException as e:
                self.log(f"  linkedin network error: {str(e)[:160]}")
                if not online():
                    if not wait_until_online(self.offline_wait, self.log):
                        raise NetworkDown(f"internet down for over {self.offline_wait / 60:.0f} min")
                    continue                                  # a drop doesn't count as a try
                timeouts += 1
                if timeouts < 3:
                    time.sleep(5 * timeouts)
                    continue
                # internet is up but LinkedIn keeps going quiet: treat it like a push-back
                timeouts = 0
                self._push_back("no answer")
                continue
            if r.status_code in (429, 999):
                if quick < len(self.quick_retries):
                    wait = self.quick_retries[quick] + random.uniform(0, 5)
                    quick += 1
                    self._time_left(wait)
                    self.log(f"  linkedin said {r.status_code}; trying again in {wait:.0f}s")
                    time.sleep(wait)
                    continue
                quick = 0
                self._push_back(r.status_code)
                continue
            self.last_status = None if "authwall" in r.url else r.status_code
            if "authwall" in r.url:
                return None
            if r.status_code >= 400:
                return None
            # after a push-back keep the slower pace for a while, then ease back
            if self.slow_left:
                self.slow_left -= 1
            else:
                self.wait = max(self.delay, self.wait * 0.9)
            return r.text

    def closed(self, job_id):
        """Has this posting closed? True: LinkedIn says it no longer takes applications, or
        the page is gone (404). False: it is open. None: could not tell this time."""
        body = self._get(DETAIL_URL.format(job_id=job_id))
        if body is None:
            return True if self.last_status == 404 else None
        if CLOSED.search(body):
            return True
        return False if "show-more-less-html__markup" in body or "topcard" in body else None

    def _push_back(self, why):
        """LinkedIn asked us to slow down: rest (5, 5, 10, 10, 20, 20, 30, 30 min by default),
        then carry on at a slower pace. Raises Blocked once the rests are used up."""
        self.blocks += 1
        self.wait = max(self.wait, self.delay * 2)
        self.slow_left = self.slow_for
        self.log(f"  linkedin pushed back ({why}), block {self.blocks}; waiting {self.wait:.0f}s between requests")
        if self.blocks > len(self.block_rests):
            raise Blocked(f"{self.blocks} blocks (last: {why})")
        rest = self.block_rests[self.blocks - 1]
        self._time_left(rest)
        self.log(f"  resting {rest / 60:.0f} minutes before trying LinkedIn again")
        time.sleep(rest)

    # ---------------------------------------------------------- search

    def search(self, keywords, location, seconds, extra=None):
        """Yield job cards for one search, paging by 10 until results run out."""
        seen = set()
        for page in range(self.max_pages):
            params = {"keywords": keywords, "location": location,
                      "f_TPR": f"r{int(seconds)}", "start": page * 10}
            params.update(extra or {})
            body = self._get(SEARCH_URL, params)
            cards = parse_cards(body) if body else []
            fresh = [c for c in cards if c["id"] not in seen]
            if not fresh:
                return
            for c in fresh:
                seen.add(c["id"])
                yield c

    def company_jobs(self, company_id, seconds):
        yield from self.search("", "India", seconds, extra={"f_C": company_id})

    # ---------------------------------------------------------- detail

    def detail(self, job_id):
        body = self._get(DETAIL_URL.format(job_id=job_id))
        if not body:
            return None
        m = re.search(r'class="[^"]*show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>', body, re.S)
        criteria = {
            _text(k): _text(v)
            for k, v in re.findall(
                r'description__job-criteria-subheader[^>]*>(.*?)</h3>.*?description__job-criteria-text[^>]*>(.*?)</span>',
                body, re.S)
        }
        # externally-applied jobs carry the offsite URL in a hidden <code id="applyUrl">
        code = re.search(r'<code id="applyUrl"[^>]*>\s*<!--\s*"?(.*?)"?\s*-->', body, re.S)
        offsite = bool(code) or bool(re.search(r'id="applyUrl"', body))
        caption = re.search(r'num-applicants__caption[^>]*>(.*?)</', body, re.S)
        return {
            "description": _text(m.group(1).replace("<br>", "\n").replace("</li>", "\n")) if m else "",
            "seniority": criteria.get("Seniority level"),
            "employment_type": criteria.get("Employment type"),
            "job_function": criteria.get("Job function"),
            "industry": criteria.get("Industries"),
            "apply_offsite": offsite,
            "apply_url": company_link(html.unescape(code.group(1))) if code else None,
            "applicants": applicants_of(_text(caption.group(1)) if caption else ""),
        }

    # ---------------------------------------------------------- companies

    def find_company(self, name):
        """Best-effort (slug, numeric id) for a company name, for the company sweep."""
        from ..text import company_key

        want = company_key(name)
        body = self._get(SEARCH_URL, {"keywords": name, "location": "India", "start": 0})
        slug = None
        for c in parse_cards(body or ""):
            if c["company_slug"] and company_key(c["company"]) == want:
                slug = c["company_slug"]
                break
        if not slug:
            return None, None
        page = self._get(COMPANY_URL.format(slug=slug)) or ""
        ids = re.findall(r"urn:li:(?:organization|company|fsd_company):(\d+)", page) + re.findall(r"f_C=(\d+)", page)
        if not ids:
            return slug, None
        return slug, max(set(ids), key=ids.count)


def company_link(url):
    """LinkedIn wraps offsite links as .../externalApply/...?url=<encoded>; return the inner one."""
    inner = parse_qs(urlparse(url).query).get("url")
    return inner[0] if inner and "linkedin.com" in (urlparse(url).hostname or "") else url


def applicants_of(caption):
    """'106 applicants' -> 106, 'Over 200 applicants' -> 200,
    'Be among the first 25 applicants' -> 25. A snapshot from when we fetched it."""
    m = re.search(r"([\d,]+)\s+applicant", caption or "", re.I)
    return int(m.group(1).replace(",", "")) if m else None


def to_raw(card, info=None):
    """Card (+ detail) -> the shared raw job shape the pipeline normalizes."""
    info = info or {}
    return {
        "source": "linkedin",
        "source_id": f"linkedin:{card['id']}",
        "url": JOB_URL.format(job_id=card["id"]),
        "title": card["title"],
        "company": card["company"],
        "location": card["location"],
        "posted_at": card.get("posted"),
        "description": info.get("description"),
        "employment_type": info.get("employment_type"),
        "industry": info.get("industry"),
        "salary_text": card.get("salary"),
        "apply_on_company_site": info.get("apply_offsite") if info else None,
        "applicants": info.get("applicants"),
        "apply_url": info.get("apply_url"),
    }
