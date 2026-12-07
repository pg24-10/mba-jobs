"""Weekday: its Workable board (client roles) and its job site's sitemap pages."""

import json
from datetime import datetime, timezone

import pytest

from collector import pipeline
from collector.companies import IsbMatcher
from collector.pipeline import normalize
from collector.sources import TimeUp
from collector.sources import weekday as wk
from collector.sources.ats import ATS, _weekday_board, board_from_url

ISB = IsbMatcher([])


def _workable_job(code, title, dept="Weekday's Client via platform", desc="", city="Bengaluru"):
    return {"shortcode": code, "title": title, "url": f"https://apply.workable.com/j/{code}",
            "published_on": "2026-12-04", "department": dept, "employment_type": "Full-time",
            "telecommuting": False, "description": desc,
            "locations": [{"city": city, "region": "Karnataka", "country": "India"}]}


def test_workable_board_link():
    assert board_from_url("https://apply.workable.com/weekday-1/j/AB12/") == ("workable", "weekday-1")
    assert board_from_url("https://apply.workable.com/j/AB12") == (None, None)


def test_weekday_workable_board():
    desc = ("<p>This role is for one of the Weekday's clients</p>"
            "<p>𝗦𝗮𝗹𝗮𝗿𝘆 range: Rs 500000 - Rs 2000000 (ie INR 5-20 LPA)</p><p>Min Experience: 6+ years</p>")
    data = {"jobs": [_workable_job("A1", "Product Manager", desc=desc),
                     _workable_job("A2", "Product Manager", desc=desc),
                     _workable_job("B1", "Hindi Annotator", dept="AI Training"),
                     _workable_job("C1", "Backend Engineer"),
                     _workable_job("D1", "Growth Lead", dept="Weekday's Internal Team")]}
    jobs = list(_weekday_board(ATS._parse("workable", data)))
    assert [j["_id"] for j in jobs] == ["A1", "A2", "D1"]
    a1 = jobs[0]
    assert a1["company"] == "Confidential (via Weekday)" and a1["dedupe_extra"] == "A1"
    assert (a1["salary_min_lpa"], a1["salary_max_lpa"]) == (5.0, 20.0)
    assert a1["experience_min"] == 6
    assert "Salary range" in a1["description"]          # bold letters read as plain ones
    assert jobs[2]["company"] == "Weekday" and "dedupe_extra" not in jobs[2]

    rows = [normalize(dict(j, source="ats", source_id=f"workable:weekday-1:{j.pop('_id')}",
                           _when=None), ISB)[0] for j in jobs[:2]]
    assert rows[0]["dedupe_key"] != rows[1]["dedupe_key"]   # two clients' PM roles stay apart
    assert rows[0]["is_agency"] is True


def _page(**job):
    jd = {"jobTitle": "Director, Product", "companyName": "Affinity Global Inc.",
          "locationList": ["Mumbai, Maharashtra, India"], "addedOn": "2026-12-04T11:51:11.000Z",
          "canonicalId": "director-product-at-affinity-global-wkdyx3tqp6",
          "careersPageLink": "https://www.linkedin.com/jobs/view/director-product-at-affinity-global-4498530207",
          "aboutRole": "<p>Own the roadmap. 8+ years of product experience.</p>",
          "employmentType": "full-time", "minimumSalary": 4000000, "maximumSalary": 6000000,
          "salaryCurrencyCode": "INR", "minimumExperience": 8, **job}
    nd = json.dumps({"props": {"pageProps": {"jobDetails": jd}}})
    return f'<html><script id="__NEXT_DATA__" type="application/json">{nd}</script></html>'


def test_parse_job_page():
    url = "https://jobs.weekday.works/director-product-at-affinity-global-wkdyx3tqp6"
    raw = wk.parse_job(_page(), url)
    assert raw["source_id"] == "weekday:director-product-at-affinity-global-wkdyx3tqp6"
    assert raw["extra_source_ids"] == ["linkedin:4498530207"]
    assert (raw["salary_min_lpa"], raw["salary_max_lpa"], raw["experience_min"]) == (40.0, 60.0, 8)
    assert raw["description"] == "Own the roadmap. 8+ years of product experience."
    row, _ = normalize(raw, ISB)
    assert row["location_city"] == "Mumbai"
    assert row["source_ids"] == [raw["source_id"], "linkedin:4498530207"]
    assert row["source_links"] == [raw["url"], url]
    assert wk.parse_job("<html>no job</html>", url) is None
    assert wk.slug_title(url) == "director product"


class _FakeDB:
    def __init__(self, known=(), jobs=()):
        self.known, self.jobs = set(known), list(jobs)

    def known_source_ids(self, ids):
        return self.known & set(ids)

    def select(self, table, params):
        wanted = set(params["source_ids"][4:-1].split(","))
        return [j for j in self.jobs if wanted & set(j["source_ids"])]


def _site(monkeypatch, pages, listed):
    monkeypatch.setattr(wk.Weekday, "listed", lambda self, since: listed)
    monkeypatch.setattr(wk.Weekday, "_get", lambda self, url: pages[url])


def test_collect_weekday_skips_saved_pages_and_joins_linkedin_rows(monkeypatch):
    base = "https://jobs.weekday.works/"
    pages = {base + "pm-at-a-wkdy1": _page(canonicalId="pm-at-a-wkdy1"),
             base + "pm-at-b-wkdy2": _page(canonicalId="pm-at-b-wkdy2", careersPageLink="https://b.com/jobs/7",
                                           locationList=["London, UK"]),
             base + "pm-at-c-wkdy3": _page(canonicalId="pm-at-c-wkdy3")}
    _site(monkeypatch, pages, [(u, None) for u in pages])
    db = _FakeDB(known={"weekday:pm-at-c-wkdy3"},
                 jobs=[{"dedupe_key": "affinity global|director product|mumbai",
                        "source_ids": ["linkedin:4498530207"]}])
    raws = pipeline.collect_weekday(db, None, log=lambda *a: None)
    assert [r["source_id"] for r in raws] == ["weekday:pm-at-a-wkdy1"]       # c saved before, b in London
    assert raws[0]["dedupe_key"] == "affinity global|director product|mumbai"


def test_collect_weekday_saves_what_it_opened_at_the_time_limit(monkeypatch):
    base = "https://jobs.weekday.works/"
    pages = {base + f"pm-at-a-wkdy{i}": _page(canonicalId=f"pm-at-a-wkdy{i}") for i in range(3)}
    _site(monkeypatch, pages, [(u, None) for u in pages])
    clock = iter([0, 100])                      # second page: past the limit
    monkeypatch.setattr(wk.time, "time", lambda: next(clock, 100))
    monkeypatch.setattr(wk.time, "sleep", lambda s: None)
    with pytest.raises(TimeUp) as e:
        pipeline.collect_weekday(_FakeDB(), None, log=lambda *a: None, deadline=50)
    assert [r["source_id"] for r in e.value.partial] == ["weekday:pm-at-a-wkdy0"]


def test_sitemap_window_and_titles(monkeypatch):
    index = "<sitemapindex><sitemap><loc>https://jobs.weekday.works/sitemaps/jobs/product_management-0.xml</loc></sitemap>" \
            "<sitemap><loc>https://jobs.weekday.works/sitemaps/jobs/software_engineering-0.xml</loc></sitemap></sitemapindex>"
    pm = ("<urlset><url><loc>https://jobs.weekday.works/product-manager-at-a-wkdy1</loc><lastmod>2026-12-04T10:00:00.000Z</lastmod></url>"
          "<url><loc>https://jobs.weekday.works/cashier-at-b-wkdy2</loc><lastmod>2026-12-04T09:00:00.000Z</lastmod></url>"
          "<url><loc>https://jobs.weekday.works/product-manager-at-c-wkdy3</loc><lastmod>2026-11-01T09:00:00.000Z</lastmod></url></urlset>")
    got = []

    def fake_get(self, url):
        got.append(url)
        return index if url.endswith("sitemap.xml") else pm
    monkeypatch.setattr(wk.Weekday, "_get", fake_get)
    client = wk.Weekday(log=lambda *a: None)
    client.functions = ["product_management"]
    listed = client.listed(datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert [u for u, _ in listed] == ["https://jobs.weekday.works/product-manager-at-a-wkdy1"]
    assert not any("software_engineering" in u for u in got)


def test_weekday_looks_back_a_week(monkeypatch):
    seen = {}
    monkeypatch.setattr(wk.Weekday, "listed", lambda self, since: seen.setdefault("since", since) and [])
    recent = pipeline.now() - pipeline.timedelta(hours=20)
    pipeline.collect_weekday(_FakeDB(), recent, log=lambda *a: None)
    assert (pipeline.now() - seen["since"]).days == 7


def test_date_only_postings_get_a_day_of_grace(monkeypatch):
    """Workable gives a date only: a role posted the evening of the last run's day still
    counts on the next run."""
    data = {"jobs": [_workable_job("E1", "Product Manager"), _workable_job("E2", "Product Manager")]}
    data["jobs"][0]["published_on"] = "2026-12-05"
    data["jobs"][1]["published_on"] = "2026-12-03"
    monkeypatch.setattr(ATS, "_get", lambda self, url: data)
    since = datetime(2026, 12, 5, 16, 40, tzinfo=timezone.utc)
    got = ATS().fetch("Weekday", "workable", "weekday-1", since)
    assert [j["source_id"] for j in got] == ["workable:weekday-1:E1"]


def test_mark_stale_in_batches():
    class DB:
        left, calls = 1200, []

        def rpc(self, fn, **args):
            self.calls.append(args["max_rows"])
            n = min(self.left, args["max_rows"])
            self.left -= n
            return n
    db = DB()
    assert pipeline.mark_stale(db) == 1200 and db.calls == [500, 500, 500]

    class Failing:
        n = 0

        def rpc(self, fn, **args):
            self.n += 1
            if self.n == 2:
                raise RuntimeError("timeout")
            return 500
    assert pipeline.mark_stale(Failing()).startswith("500+? (timeout")
