"""Finding roles at the list's companies.

Three ways in, all ending in sl_roles:
  bridge    live jobs the first system already holds, at companies on the list
  boards    the companies' own careers boards (Workday, Greenhouse, Lever...)
  linkedin  LinkedIn searched one company at a time
"""

import html
import json
import re
import time
from datetime import datetime, timedelta, timezone

from collector.settings import DATA
from collector.sources import ats as ats_source
from collector.sources import linkedin as li_source
from collector.tagging import years_asked
from collector.text import (city_of, experience_range, fold, is_vague, title_key,
                            trim_requirements, work_mode_of)

from . import companies as co
from .check import Rules, cfg


def now():
    return datetime.now(timezone.utc)


def _cities():
    from collector.settings import config
    return {l["name"] for l in config("searches")["locations"]}


def read_missing_years(db, log=print):
    """Read the years asked for from the text of shown roles that have none, and take a role
    that asks for more than the range allows off the list. Safe to run again."""
    most = Rules().max_exp
    roles = db.select("sl_roles", {"select": "id,brief", "shown": "is.true", "is_stale": "is.false",
                                   "experience_min": "is.null", "experience_max": "is.null",
                                   "brief": "not.is.null", "order": "id"})
    got = gone = 0
    for r in roles:
        low, high = years_asked(r["brief"])
        if low is None:
            continue
        new = {"experience_min": low, "experience_max": high}
        if low > most:
            new.update(shown=False, role_type="none", check_by="rule", check_reason=f"asks for {low:g}+ years")
            gone += 1
        db.update("sl_roles", {"id": r["id"]}, new)
        got += 1
    log(f"  years: {len(roles)} shown roles had none; read {got}, {gone} of them above {most} years taken off")
    return got, gone


def to_row(raw, company):
    """A raw job from any source -> an sl_roles row, or None (a city we do not cover)."""
    title = (raw.get("title") or "").strip()
    if not title:
        return None
    location = raw.get("location") or ""
    city = city_of(location)
    if city not in _cities():
        if not is_vague(location):
            return None
        city = None
    exp_min, exp_max = raw.get("experience_min"), raw.get("experience_max")
    if exp_min is None and exp_max is None:
        exp_min, exp_max = years_asked(raw.get("description"))
    brief = trim_requirements(raw.get("description")) if raw.get("description") else None
    return {
        "dedupe_key": f"{company['company_key']}|{title_key(title)}|{fold(city or '')}",
        "company_id": company["id"], "company": company["name"], "posted_as": raw.get("company"),
        "title": title, "location_city": city,
        "work_mode": work_mode_of(raw.get("work_mode_hint"), location, title),
        "links": [raw["url"]] if raw.get("url") else [],
        "sources": [raw["source"]], "source_ids": [raw["source_id"]],
        "posted_at": raw.get("posted_at"), "first_seen_at": None,
        "experience_min": exp_min, "experience_max": exp_max,
        "employment_type": raw.get("employment_type"),
        "brief": brief[:4000] if brief else None, "old_job_id": None,
    }


def save(db, rows, olds=None, log=print):
    """Upsert the rows, then run the rules over the ones not yet checked by Claude."""
    merged = {}
    for r in rows:
        m = merged.setdefault(r["dedupe_key"], r)
        if m is not r:
            for f in ("links", "sources", "source_ids"):
                m[f] = list(dict.fromkeys(m[f] + r[f]))
            m["brief"] = m["brief"] or r["brief"]
    rows = list(merged.values())
    new, ids, fresh = 0, {}, set()
    for i in range(0, len(rows), 200):
        for out in db.rpc("sl_upsert_roles", rows=rows[i:i + 200]) or []:
            ids[out["dedupe_key"]] = out["id"]
            new += bool(out["is_new"])
            if out["is_new"]:
                fresh.add(out["dedupe_key"])
    rules, checks = Rules(), []
    for r in rows:
        old = (olds or {}).get(r["dedupe_key"]) or {}
        shown, kind, reason = rules.decide(r, old or None)
        # "Cannot place it" is only recorded for a new role. A role seen before keeps the
        # answer it has: a board carries no first-system tags, and a rule change must not
        # quietly take down roles that are already showing.
        if shown is None and r["dedupe_key"] not in fresh:
            continue
        checks.append({"id": ids[r["dedupe_key"]], "role_type": kind, "shown": shown,
                       "check_reason": reason, "check_by": "rule",
                       "summary": old.get("summary") if shown else None})
    for i in range(0, len(checks), 500):
        db.rpc("sl_apply_checks", rows=checks[i:i + 500])
    log(f"  saved {len(rows)} roles ({new} new); rules showed {sum(c['shown'] is True for c in checks)}, "
        f"turned away {sum(c['shown'] is False for c in checks)}, "
        f"left {sum(c['shown'] is None for c in checks)} for Claude")
    return len(rows), new


# ------------------------------------------------------------------ bridge

OLD_COLS = ("id,title,company,location_city,work_mode,source_links,sources,source_ids,posted_at,"
            "first_seen_at,experience_min,experience_max,employment_type,function,seniority,"
            "fit_score,hands_on,summary,duties,looking_for,description_trimmed")


def bridge(db, log=print):
    """Copy the first system's live jobs at list companies."""
    matcher = co.Matcher(co.load(db))
    light = db.select_by_id("jobs", {"select": "id,company", "is_stale": "eq.false"})
    wanted = {j["id"]: matcher.which(j["company"]) for j in light}
    wanted = {i: c for i, c in wanted.items() if c}
    log(f"  bridge: {len(light)} live jobs in the first system, {len(wanted)} at list companies")
    rows, olds, ids = [], {}, list(wanted)
    for i in range(0, len(ids), 150):
        chunk = ids[i:i + 150]
        for j in db.select("jobs", {"select": OLD_COLS, "id": f"in.({','.join(map(str, chunk))})"}):
            c = wanted[j["id"]]
            city = j["location_city"]
            parts = [j.get("summary"),
                     "Does: " + "; ".join(j["duties"]) if j.get("duties") else None,
                     "Wants: " + "; ".join(j["looking_for"]) if j.get("looking_for") else None]
            brief = "\n".join(p for p in parts if p) or j.get("description_trimmed")
            row = {
                "dedupe_key": f"{c['company_key']}|{title_key(j['title'])}|{fold(city or '')}",
                "company_id": c["id"], "company": c["name"], "posted_as": j["company"],
                "title": j["title"], "location_city": city if city != "Remote (India)" else None,
                "work_mode": "remote" if city == "Remote (India)" else j["work_mode"],
                "links": j["source_links"] or [], "sources": j["sources"] or [],
                "source_ids": j["source_ids"] or [], "posted_at": j["posted_at"],
                "first_seen_at": j["first_seen_at"],
                "experience_min": j["experience_min"], "experience_max": j["experience_max"],
                "employment_type": j["employment_type"],
                "brief": brief[:4000] if brief else None, "old_job_id": j["id"],
            }
            rows.append(row)
            olds.setdefault(row["dedupe_key"], j)
    return save(db, rows, olds, log)


# ------------------------------------------------------------------ boards

def copy_boards(db, log=print):
    """Boards the first system has already found, copied onto list companies without one."""
    matcher = co.Matcher(co.load(db))
    known = db.select("companies", {"select": "name,ats_type,ats_token", "ats_type": "not.in.(none)",
                                    "ats_token": "not.is.null"})
    done = 0
    for k in known:
        c = matcher.full.get(co.company_key(k["name"]))
        if c and not c.get("ats_type"):
            db.update("sl_companies", {"id": c["id"]}, {"ats_type": k["ats_type"], "ats_token": k["ats_token"]})
            c["ats_type"] = k["ats_type"]
            done += 1
    log(f"  boards copied from the first system: {done}")
    return done


def discover_boards(db, limit=None, log=print):
    """Guess a board for list companies that have none ('none' is remembered too)."""
    client = ats_source.ATS(log=log)
    todo = [c for c in co.load(db) if not c.get("ats_type")][:limit]
    found = 0
    for c in todo:
        try:
            ats_type, token = client.discover(c["company_key"], c["name"])
        except Exception as e:
            log(f"  {c['name']}: {e}")
            continue
        db.update("sl_companies", {"id": c["id"]}, {"ats_type": ats_type or "none", "ats_token": token})
        found += bool(ats_type)
    log(f"  boards looked for at {len(todo)} companies, found {found}")
    return found


def boards(db, log=print, only=None, skip=None, minutes=None):
    """`only` and `skip` are lists of board kinds. Workday turns away GitHub's servers, so
    the scheduled run there skips it and the Mac's task reads only it. With `minutes` it
    stops starting new boards after that long and saves what it has; each run starts at
    a different board, so the ones one run missed are reached by the next."""
    deadline = now() + timedelta(minutes=minutes) if minutes else None
    since = now() - timedelta(days=cfg()["board_days"])
    client = ats_source.ATS(log=log)
    list_ = [c for c in co.load(db) if c.get("ats_type") not in (None, "none") and c.get("ats_token")
             and (not only or c["ats_type"] in only) and c["ats_type"] not in (skip or ())]
    rows, read = [], 0
    if deadline:                                 # a different starting point each half day
        start = int(now().timestamp() // 43200) * 17 % max(len(list_), 1)
        list_ = list_[start:] + list_[:start]
    for c in list_:
        if deadline and now() > deadline:
            log(f"  boards: out of time after {read} of {len(list_)}")
            break
        read += 1
        try:
            raws = client.fetch(c["name"], c["ats_type"], c["ats_token"], since)
        except Exception as e:                   # one board failing never stops the rest
            log(f"  board {c['name']}: {e}")
            continue
        rows += [r for r in (to_row(raw, c) for raw in raws) if r]
    log(f"  boards: {read} read, {len(rows)} India roles")
    return save(db, rows, None, log)


def learn_boards(db, links, log=print):
    """LinkedIn job pages carry the link to where the company takes applications.
    `links` is {company id: [apply links]}. A link to a careers system we can read is
    saved as that company's board; a link to the company's own site is saved as "site"
    when the site lists its jobs the Google Jobs way. Only for companies with no board."""
    from collector.sources.careers_site import CareersSite, careers_host
    client = ats_source.ATS(log=log)
    by_id = {c["id"]: c for c in co.load(db)}
    learned = 0
    for cid, urls in links.items():
        c = by_id.get(cid)
        if not c or c.get("ats_type") not in (None, "none"):
            continue
        found, hosts = None, []
        for url in urls:
            url = ats_source.resolve_short_link(client.http, url)
            ats_type, token = ats_source.board_from_url(url)
            if ats_type:
                found = (ats_type, token)
                break
            host = careers_host(url)
            if host and host not in hosts:
                hosts.append(host)
        for host in ([] if found else hosts[:2]):
            try:
                if CareersSite(client, host).check():
                    found = ("site", host)
                    break
            except Exception as e:
                log(f"  could not check {host}: {e}")
        if found:
            db.update("sl_companies", {"id": cid}, {"ats_type": found[0], "ats_token": found[1]})
            log(f"  learned careers page: {c['name']} -> {found[0]} / {found[1]}")
            learned += 1
    log(f"  careers pages learned from apply links: {learned}")
    return learned


# ------------------------------------------------------------------ LinkedIn

def linkedin(db, log=print, most=None, minutes=None):
    """Search LinkedIn for each company by name and keep the cards that are really its own.
    Least recently searched companies go first, so every run moves down the list."""
    s = cfg()["linkedin"]
    list_ = co.load(db)
    matcher = co.Matcher(list_)
    by_id = {c["id"]: c for c in list_}
    todo = sorted(list_, key=lambda c: c.get("linkedin_searched_at") or "")[: most or s["companies_per_run"]]
    li = li_source.LinkedIn(log=log)
    li.max_pages = 5
    if minutes:
        li.deadline = time.time() + minutes * 60
    rules, rows, opened, links = Rules(), [], 0, {}
    try:
        for c in todo:
            cards = [k for k in li.search(c["name"], "India", s["days"] * 86400)
                     if (matcher.which(k["company"]) or {}).get("id") == c["id"]]
            for k in cards:
                raw = li_source.to_raw(k)
                row = to_row(raw, by_id[c["id"]])
                if not row:
                    continue
                # open the job page only when the title alone does not rule it out
                if rules.decide(row)[0] is None and opened < s["details_per_run"]:
                    info = li.detail(k["id"])
                    opened += 1
                    if info and info.get("apply_url"):
                        links.setdefault(c["id"], []).append(info["apply_url"])
                    if info:
                        row = to_row(li_source.to_raw(k, info), by_id[c["id"]]) or row
                rows.append(row)
            db.update("sl_companies", {"id": c["id"]}, {"linkedin_searched_at": now().isoformat()})
    except (li_source.Blocked, li_source.TimeUp) as e:
        log(f"  linkedin stopped early: {e}")
    log(f"  linkedin: {len(rows)} roles from company searches, {opened} job pages opened")
    try:
        learn_boards(db, links, log)
    except Exception as e:                       # never lose the roles over this
        log(f"  learning careers pages failed: {e}")
    return save(db, rows, None, log) if rows else (0, 0)


# ------------------------------------------------------------------ fill

FILL_SITES = ("linkedin:", "naukri:", "iimjobs:")     # postings the fill step can open


def fill(db, log=print, most=None):
    """Open the original posting of shown roles that have too little text to write up, and keep
    the full text and the experience it asks for. Each posting is opened once (filled_at).
    LinkedIn and Naukri are plain requests; IIMjobs pages need a headless browser."""
    s, days = cfg()["fill"], cfg()["max_age_days"]
    since = (now() - timedelta(days=days)).isoformat()
    roles = [r for r in db.select("sl_roles", {
                 "select": "id,source_ids,links,brief,experience_min,experience_max,employment_type,posted_at,first_seen_at",
                 "shown": "is.true", "is_stale": "is.false", "filled_at": "is.null", "order": "id.desc"})
             if len(r["brief"] or "") < s["thin_text"] and (r["posted_at"] or r["first_seen_at"]) >= since
             and any(i.startswith(FILL_SITES) for i in r["source_ids"])]
    roles = roles[: most or s["per_run"]]
    li, nk, iim, down = li_source.LinkedIn(log=log), None, None, set()
    got = years = 0
    for r in roles:
        text, kind, reached = "", None, False
        for sid in r["source_ids"]:
            site, _, key = sid.partition(":")
            if site in down or not sid.startswith(FILL_SITES):
                continue
            try:
                if site == "linkedin":
                    info = li.detail(key)
                elif site == "iimjobs":
                    url = next((u for u in r.get("links") or [] if "iimjobs.com/j/" in u), None)
                    if not url:
                        continue
                    if iim is None:
                        from collector.sources.iimjobs import IIMPages
                        iim = IIMPages()
                    info = iim.details(url)
                else:
                    if nk is None:
                        from collector.sources.jobspy_sources import NaukriPages
                        nk = NaukriPages(s["naukri_delay_seconds"])
                    info = nk.details(key.removeprefix("nk-"))
            except li_source.Blocked as e:
                log(f"  {site} stopped early: {e}")
                down.add(site)
                continue
            reached = True
            if info and len(info.get("description") or "") > len(text):
                text, kind = info["description"], info.get("employment_type")
            if len(text) >= s["thin_text"]:
                break
        if not reached:
            if down >= {i.rstrip(":") for i in FILL_SITES}:
                break
            continue                               # its site is blocked today; try another day
        new = {"filled_at": now().isoformat()}
        brief = (trim_requirements(text) or "")[:4000] if text else ""
        if len(brief) > len(r["brief"] or ""):
            new["brief"] = brief
            got += 1
        if text and r["experience_min"] is None and r["experience_max"] is None:
            low, high = years_asked(text)
            if low is not None or high is not None:
                new["experience_min"], new["experience_max"] = low, high
                years += 1
        if kind and not r["employment_type"]:
            new["employment_type"] = kind
        db.update("sl_roles", {"id": r["id"]}, new)
    if iim is not None:
        iim.close()
    log(f"  fill: {len(roles)} thin roles, fuller text for {got}, experience found for {years}")
    return got, years


def mark_stale(db, log=print):
    n = db.rpc("sl_mark_stale", days=cfg()["stale_after_days"])
    log(f"  {n} roles not seen lately marked stale")
    return n


# ------------------------------------------------------------------ years catch-up
# Shown roles with no experience figure: open the original posting again, read the years from
# the whole text, keep the answer in a file (one line a role), then save. Each kind of site is
# its own worker so they can run side by side; a worker picks up where its file stops, and
# waits out a dropped connection instead of failing.

YEARS_DIR = DATA / "shortlist" / "years"
BOARDS = ("greenhouse", "lever", "smartrecruiters", "oracle", "workday", "site")
WORKERS = {"indeed": ("indeed",), "boards": BOARDS, "linkedin": ("linkedin",), "naukri": ("naukri",)}
_ORDER = ("indeed",) + BOARDS + ("linkedin", "naukri")          # quickest site first


def _years_done():
    """{role id: {site: line}} from the workers' files."""
    done = {}
    for f in sorted(YEARS_DIR.glob("*.jsonl")):
        for line in f.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done.setdefault(d["id"], {})[d["site"]] = d
    return done


def _years_site(role, tried):
    """The site to open this role on next, or None: settled once any site gave its text."""
    if any(d["chars"] for d in tried.values()):
        return None
    have = {i.partition(":")[0] for i in role["source_ids"]}
    return next((s for s in _ORDER if s in have and s not in tried), None)


def _board_text(client, role, site):
    sid = next(i for i in role["source_ids"] if i.startswith(site + ":"))
    token, _, key = sid.partition(":")[2].rpartition(":")
    links = role.get("links") or []
    if site == "greenhouse":
        d = client._get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{key}") or {}
        return ats_source._plain(html.unescape(d.get("content") or ""))
    if site == "lever":
        d = client._get(f"https://api.lever.co/v0/postings/{token}/{key}") or {}
        return " ".join([d.get("descriptionPlain") or ""] + [ats_source._plain(l.get("content", ""))
                                                             for l in d.get("lists") or []])
    if site == "smartrecruiters":
        d = client._get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings/{key}") or {}
        parts = ((d.get("jobAd") or {}).get("sections")) or {}
        return ats_source._plain(" ".join((parts.get(k) or {}).get("text") or "" for k in
                                          ("jobDescription", "qualifications", "additionalInformation")))
    if site == "oracle":
        host, where = token.split("|", 1)
        d = client._get(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
                        f'?expand=all&onlyData=true&finder=ById;Id="{key}",siteNumber={where}')
        d = ((d or {}).get("items") or [{}])[0]
        return ats_source._plain(" ".join(filter(None, [d.get("ExternalDescriptionStr"),
                                                        d.get("ExternalResponsibilitiesStr"),
                                                        d.get("ExternalQualificationsStr")])))
    if site == "workday":
        tenant_wd, where = token.split("|", 1)
        host = f"https://{tenant_wd}.myworkdayjobs.com"
        for u in links:
            m = re.match(re.escape(host) + r"/(?:[a-z]{2}-[A-Z]{2}/)?" + re.escape(where) + r"(/job/.+)", u)
            if m:
                d = client._get(f"{host}/wday/cxs/{tenant_wd.split('.')[0]}/{where}{m.group(1)}") or {}
                text = ats_source._plain((d.get("jobPostingInfo") or {}).get("jobDescription"))
                if text:
                    return text
        return ""
    host = token                                                    # a company's own careers site
    from collector.sources.careers_site import CareersSite
    for u in links:
        if host in u:
            p = CareersSite(client, host).posting(u) or {}
            return ats_source._plain(p.get("description") or "")
    return ""


def _indeed_texts(keys):
    """{key: text} for up to 20 Indeed postings in one request (the search API, by job key)."""
    import requests
    from jobspy.indeed.constant import headers
    q = ("query { jobData(input: {jobKeys: [%s]}) { results { job { key description { html } } } } }"
         % ",".join(f'"{k}"' for k in keys))
    r = requests.post("https://apis.indeed.com/graphql", json={"query": q}, timeout=30,
                      headers=dict(headers) | {"indeed-co": "IN", "indeed-locale": "en-IN"})
    r.raise_for_status()
    found = ((r.json().get("data") or {}).get("jobData") or {}).get("results") or []
    return {x["job"]["key"]: ats_source._plain((x["job"].get("description") or {}).get("html") or "")
            for x in found if x.get("job")}


def _near(text, low):
    m = (re.search(rf"[^.\n]{{0,70}}\b{low:g}\s*\+?\s*(?:(?:-|–|to)\s*\d+\s*\+?\s*)?(?:years?|yrs?)[^.\n]{{0,70}}",
                   _WORDS_TO_DIGITS(text), re.I) if low is not None else None)
    return m.group(0).strip() if m else ""


def _WORDS_TO_DIGITS(text):
    from collector.tagging import _WORD_YEARS, _digits
    return _WORD_YEARS.sub(_digits, text)


def open_years(db, worker, log=print, wait=60):
    """One worker of the catch-up: open its postings and write what each asks for to its file.
    Run again any time: postings already in the files are skipped."""
    import requests
    sites = WORKERS[worker]
    YEARS_DIR.mkdir(parents=True, exist_ok=True)
    roles = db.select("sl_roles", {"select": "id,source_ids,links", "shown": "is.true", "is_stale": "is.false",
                                   "experience_min": "is.null", "experience_max": "is.null", "order": "id"})
    done = _years_done()
    todo = [(r, s) for r in roles for s in [_years_site(r, done.get(r["id"], {}))] if s in sites]
    log(f"  years {worker}: {len(todo)} postings to open")
    out = open(YEARS_DIR / f"{worker}.jsonl", "a")

    def keep(role, site, text):
        low, high = years_asked(text)
        out.write(json.dumps({"id": role["id"], "site": site, "chars": len(text or ""), "low": low,
                              "high": high, "near": _near(text or "", low)}) + "\n")
        out.flush()

    def patient(fn):                 # a dropped connection: wait for it to come back, then go on
        for _ in range(240):
            try:
                return fn()
            except requests.HTTPError:
                raise                                    # the site answered "no": not a lost connection
            except (requests.ConnectionError, requests.Timeout, OSError) as e:
                log(f"  years {worker}: no connection ({type(e).__name__}); trying again in {wait}s")
                time.sleep(wait)
        raise RuntimeError("no connection for four hours")

    if worker == "indeed":
        for i in range(0, len(todo), 20):
            part = todo[i:i + 20]
            keys = {r["id"]: next(s for s in r["source_ids"] if s.startswith("indeed:"))[len("indeed:in-"):]
                    for r, _ in part}
            texts = patient(lambda: _indeed_texts(list(keys.values())))
            for r, s in part:
                keep(r, s, texts.get(keys[r["id"]], ""))
            time.sleep(3)
    else:
        client = ats_source.ATS(log=log) if worker == "boards" else None
        li = li_source.LinkedIn(log=log) if worker == "linkedin" else None
        nk = None
        for n, (r, s) in enumerate(todo, 1):
            try:
                if worker == "boards":
                    text = patient(lambda: _board_text(client, r, s))
                elif worker == "linkedin":
                    text = ""
                    for sid in [i for i in r["source_ids"] if i.startswith("linkedin:")][:2]:
                        info = patient(lambda: li.detail(sid.split(":", 1)[1]))
                        text = (info or {}).get("description") or ""
                        if text:
                            break
                else:
                    if nk is None:
                        from collector.sources.jobspy_sources import NaukriPages
                        nk = NaukriPages(cfg()["fill"]["naukri_delay_seconds"])
                    key = next(i for i in r["source_ids"] if i.startswith("naukri:")).split(":", 1)[1]
                    text = ((patient(lambda: nk.details(key.removeprefix("nk-"))) or {}).get("description")) or ""
            except li_source.Blocked as e:
                log(f"  years {worker}: stopped by the site ({e}); run it again later")
                return n - 1
            except requests.HTTPError as e:
                log(f"  years {worker}: role {r['id']} refused ({e})")
                text = ""
            keep(r, s, text)
            if n % 25 == 0:
                log(f"  years {worker}: {n}/{len(todo)}")
    log(f"  years {worker}: done")
    return len(todo)


def save_years(db, log=print, dry=False):
    """Save what the workers read. A role that asks for more than the range allows comes off
    the list. Only roles that still have no figure are touched."""
    most, done = Rules().max_exp, _years_done()
    blank = {r["id"] for r in db.select("sl_roles", {"select": "id", "experience_min": "is.null",
                                                    "experience_max": "is.null", "shown": "is.true"})}
    got = gone = 0
    for rid, by in done.items():
        d = next((x for x in by.values() if x["low"] is not None), None)
        if not d or rid not in blank:
            continue
        new = {"experience_min": d["low"], "experience_max": d["high"]}
        if d["low"] > most:
            new.update(shown=False, role_type="none", check_by="rule", check_reason=f"asks for {d['low']:g}+ years")
            gone += 1
        if not dry:
            db.update("sl_roles", {"id": rid}, new)
        got += 1
    opened = sum(1 for by in done.values() if any(x["chars"] for x in by.values()))
    log(f"  years: {len(done)} roles tried, {opened} postings read, {got} state their years, "
        f"{gone} of them above {most} years taken off" + (" (nothing saved)" if dry else ""))
    return got, gone
