"""Shortlist: matching a posting's company to the list, and the role rules."""

from shortlist.check import Rules
from shortlist.companies import Matcher, read_list

LIST = [
    {"id": 1, "name": "Bain & Company", "company_key": "bain", "aliases": [], "exact": False},
    {"id": 2, "name": "Bain Capital", "company_key": "bain capital", "aliases": [], "exact": False},
    {"id": 3, "name": "Visa", "company_key": "visa", "aliases": [], "exact": True},
    {"id": 4, "name": "PwC", "company_key": "pwc", "aliases": ["PricewaterhouseCoopers"], "exact": False},
]


def which(name):
    hit = Matcher(LIST).which(name)
    return hit and hit["id"]


def test_matcher():
    assert which("PwC Acceleration Center India") == 4
    assert which("PricewaterhouseCoopers") == 4
    assert which("Bain Capital Credit") == 2           # the longer name wins
    assert which("Visa") == 3
    assert which("Visa Consultancy Services") is None  # exact: full name only
    assert which("Some Other Firm") is None


def test_read_list(tmp_path):
    f = tmp_path / "list.txt"
    f.write_text("# comment\nAcme Corp | TEC | A | Acme Labs, Acme India | x\nAcme Corp | FIN\nNo Sector\n")
    rows = read_list(f)
    assert len(rows) == 1 and rows[0]["sector"] == "TEC" and rows[0]["exact"]
    assert rows[0]["aliases"] == ["Acme Labs", "Acme India"]


def decide(title, old=None, **role):
    return Rules().decide({"title": title, **role}, old)


def test_rules_turn_away():
    assert decide("Software Engineer II")[0] is False
    assert decide("Vice President, Strategy")[0] is False
    assert decide("SAP FICO Consultant", experience_min=4)[0] is False
    assert decide("Strategy Manager", experience_min=12)[0] is False
    assert decide("Manager", old={"function": "strategy", "seniority": "director", "fit_score": 5})[0] is False
    assert decide("Analyst", old={"function": "finance", "seniority": "manager", "fit_score": 4, "hands_on": True})[0] is False


def test_rules_show():
    assert decide("Chief of Staff", experience_min=4)[:2] == (True, "strategy_office")
    assert decide("Associate Vice President - Corporate Strategy", experience_min=6)[0] is True
    assert decide("Senior Technical Program Manager", experience_min=5)[:2] == (True, "product")
    assert decide("Manager", old={"function": "consulting", "seniority": "manager", "fit_score": 5})[:2] == (True, "consulting")


def test_rules_leave_for_claude():
    assert decide("Manager")[0] is None                               # nothing to go on
    assert decide("Strategy Manager")[0] is None                      # no experience stated
    assert decide("Key Account Manager", old={"function": "sales_bd", "seniority": "manager", "fit_score": 3})[0] is None
    # titles that are as often selling or routine operations never pass by rule
    assert decide("Key Account Manager", experience_min=4)[0] is None
    assert decide("Operations Manager", old={"function": "program_management", "seniority": "manager", "fit_score": 5})[0] is None
    assert decide("Business Development Manager - Partnerships", experience_min=3)[0] is None
    assert decide("Category Manager", experience_min=4)[:2] == (True, "business_growth")


def test_rules_strong_signals_go_to_claude():
    # a matching title with a high score outweighs "hands on" and "entry level"
    assert decide("Strategy Analyst", old={"function": "strategy", "seniority": "entry", "fit_score": 4})[0] is None
    assert decide("Business Analyst", old={"function": "consulting", "seniority": "manager", "fit_score": 4, "hands_on": True})[0] is None
    assert decide("Analyst", old={"function": "finance", "seniority": "entry", "fit_score": 3})[0] is False
    assert decide("Manager - Stress Testing", experience_min=3)[0] is not False
    assert decide("Automation Testing Lead", experience_min=3)[0] is False


def test_fill_keeps_fuller_text_and_experience(monkeypatch):
    """A thin role gets its posting opened once; the text and the years it asks for are kept."""
    from datetime import datetime, timezone
    from shortlist import collect

    today = datetime.now(timezone.utc).isoformat()
    thin = {"id": 1, "source_ids": ["linkedin:77"], "brief": "short", "experience_min": None,
            "experience_max": None, "employment_type": None, "posted_at": today, "first_seen_at": today}
    other = dict(thin, id=2, source_ids=["iimjobs:5"])          # no posting we can open

    class DB:
        saved = {}
        def select(self, table, params):
            return [thin, other]
        def update(self, table, match, values):
            self.saved[match["id"]] = values

    class LI:
        def __init__(self, log=print): pass
        def detail(self, key):
            assert key == "77"
            return {"description": "You will lead pricing work for the region. " * 12
                                   + "We need 4-6 years of experience in consulting.",
                    "employment_type": "Full-time"}

    monkeypatch.setattr(collect.li_source, "LinkedIn", LI)
    db = DB()
    assert collect.fill(db, log=lambda *_: None) == (1, 1)
    new = db.saved[1]
    assert len(new["brief"]) > 300 and new["filled_at"] and new["employment_type"] == "Full-time"
    assert (new["experience_min"], new["experience_max"]) == (4, 6)
    assert 2 not in db.saved


def test_iimjobs_posting_text_is_what_sits_between_the_button_rows():
    from collector.sources.iimjobs import posting_text

    page = "Search Jobs\nAcme - Manager\n5 - 10 yrs\nApply\nSave\n\nYou will run pricing.\n\nApply\nSave\n\nSimilar Jobs"
    assert posting_text(page) == "You will run pricing."
    assert posting_text("Search Jobs\nThis job is no longer available") is None
    assert posting_text("Header\nApply\nSave\n\n\nApply\nSave\nSimilar Jobs") is None
    branded = ("Search Jobs\nAcme - Zonal Manager\n8 - 10 yrs\nDelhi\n\nPosted 1 day ago\nSales\nPharma Sales\n\n"
               "Your Tasks:\n\nDrive sales for the region.\n\nRead more\n\nAbout the Company\n\nAcme")
    assert posting_text(branded) == "Your Tasks:\n\nDrive sales for the region."


def test_fill_opens_iimjobs_postings_by_their_link(monkeypatch):
    """An IIMjobs role is opened through its posting link; without a browser it waits for another day."""
    from datetime import datetime, timezone
    from collector.sources import Blocked, iimjobs
    from shortlist import collect

    today = datetime.now(timezone.utc).isoformat()
    role = {"id": 3, "source_ids": ["iimjobs:9"], "links": ["https://www.iimjobs.com/j/acme-manager-9"],
            "brief": "short", "experience_min": 5, "experience_max": 10, "employment_type": None,
            "posted_at": today, "first_seen_at": today}

    class DB:
        def __init__(self): self.saved = {}
        def select(self, table, params): return [role]
        def update(self, table, match, values): self.saved[match["id"]] = values

    class LI:
        def __init__(self, log=print): pass

    class Pages:
        closed = False
        def details(self, url):
            assert url == role["links"][0]
            return {"description": "You will own client delivery across projects. " * 10}
        def close(self): Pages.closed = True

    class NoBrowser(Pages):
        def details(self, url): raise Blocked("no browser")

    monkeypatch.setattr(collect.li_source, "LinkedIn", LI)
    monkeypatch.setattr(iimjobs, "IIMPages", Pages)
    db = DB()
    assert collect.fill(db, log=lambda *_: None) == (1, 0)
    assert len(db.saved[3]["brief"]) > 300 and db.saved[3]["filled_at"] and Pages.closed

    monkeypatch.setattr(iimjobs, "IIMPages", NoBrowser)
    db = DB()
    assert collect.fill(db, log=lambda *_: None) == (0, 0)
    assert db.saved == {}


def test_large_tables_are_read_by_id_not_by_skipping_rows():
    """Each page asks for ids after the last one seen, so no page gets slower than the first."""
    from collector.db import DB
    db = DB.__new__(DB)
    db.base, asked = "x", []
    table = [{"id": i} for i in (3, 4, 9, 12, 20)]

    def send(method, url, params, timeout):
        asked.append(params["id"])
        after = int(params["id"].split(".")[1])
        assert params["order"] == "id" and params["is_stale"] == "is.false"
        return [r for r in table if r["id"] > after][:params["limit"]]
    db._send = send
    assert db.select_by_id("jobs", {"select": "id", "is_stale": "is.false"}, size=2) == table
    assert asked == ["gt.0", "gt.4", "gt.12"]


def test_boards_step_can_take_only_or_leave_out_a_kind_of_board(monkeypatch):
    from shortlist import collect
    read = []

    class Client:
        def __init__(self, log=print): pass
        def fetch(self, name, kind, token, since):
            read.append(name)
            return []
    comps = [{"name": "A", "ats_type": "workday", "ats_token": "t"},
             {"name": "B", "ats_type": "greenhouse", "ats_token": "t"},
             {"name": "C", "ats_type": "none", "ats_token": None}]
    monkeypatch.setattr(collect.ats_source, "ATS", Client)
    monkeypatch.setattr(collect.co, "load", lambda db: comps)
    monkeypatch.setattr(collect, "save", lambda db, rows, x, log: (0, 0))
    collect.boards(None, log=lambda m: None, only=["workday"])
    collect.boards(None, log=lambda m: None, skip=["workday"])
    collect.boards(None, log=lambda m: None)
    assert read == ["A", "B", "A", "B"]


def test_a_write_up_with_no_duties_but_what_they_look_for_is_kept(tmp_path, monkeypatch):
    import json
    from shortlist import check
    (tmp_path / "out-01.json").write_text(json.dumps([
        {"id": 1, "role_type": "product", "summary": "s", "looking_for": ["Five years in product."]},
        {"id": 2, "role_type": "product", "summary": "s"},
        {"id": 3, "duties": ["Runs pricing."]}]))
    monkeypatch.setattr(check, "CHECK_DIR", tmp_path)
    sent = {}

    class Db:
        def rpc(self, fn, rows=None, ids=None):
            sent[fn] = rows if rows is not None else ids
            return len(sent[fn])
    check.import_answers(Db(), log=lambda m: None)
    assert [r["id"] for r in sent["sl_apply_checks"]] == [1, 2]
    assert [(r["id"], r["duties"], r["looking_for"]) for r in sent["sl_apply_breakdowns"]] == [
        (1, [], ["Five years in product."]), (3, ["Runs pricing."], [])]


def test_years_asked_reads_the_common_wordings():
    from shortlist.collect import years_asked
    assert years_asked("Who You Are 2+ years of full-time experience as a Product Analyst") == (2, None)
    assert years_asked("Minimum of 6 years of experience in operations") == (6, None)
    assert years_asked("Experience: 3 to 5 yrs in consulting") == (3, 5)
    assert years_asked("5-10 Yrs") == (5, 10)                           # a board's own field
    assert years_asked("We have grown 3x in 4 years") == (None, None)   # not about experience
    assert years_asked(None) == (None, None)
    assert years_asked("at least 8+ years to 15 years of experience in Life Insurance") == (8, 15)
    assert years_asked("Masters Degree (± 18 years) Experience: Minimum 2 years") == (2, None)


def test_years_asked_reads_years_written_as_words():
    from collector.tagging import years_asked
    assert years_asked("Minimum five years’ experience in digital client enablement") == (5, None)
    assert years_asked("three to five years of relevant experience") == (3, 5)
    assert years_asked("Five (5) years experience required") == (5, None)
    assert years_asked("a ten-year history of experience in banking") == (None, None)
    assert years_asked("one of the best years; experience matters") == (None, None)


def test_old_system_reads_years_from_the_whole_posting():
    from collector import pipeline
    assert pipeline.years_asked is not None                     # the full-text reader, not ranges only
    long_post = "About the role. " + "We build things. " * 300 + "You have 4+ years of experience in strategy."
    assert pipeline.years_asked(long_post) == (4, None)


def test_catch_up_picks_the_quickest_site_and_stops_once_read():
    from shortlist.collect import _years_site
    role = {"source_ids": ["linkedin:1", "indeed:in-abc"]}
    assert _years_site(role, {}) == "indeed"
    assert _years_site(role, {"indeed": {"chars": 0}}) == "linkedin"
    assert _years_site(role, {"indeed": {"chars": 900}}) is None


def test_years_asked_board_fields_and_company_history():
    from collector.tagging import years_asked
    assert years_asked("Required Experience, minimum: 3 years Required Experience, maximum: 20 years") == (3, 20)
    assert years_asked("With more than 20 years of experience, Siemens GBS taps into its understanding") == (None, None)
    assert years_asked("With over 5 years of experience, you will lead the team") == (5, None)


def test_years_asked_up_to_is_a_ceiling():
    from collector.tagging import years_asked
    assert years_asked("Up to 10 years of experience managing business projects") == (0, 10)


def test_one_cut_for_what_the_shortlist_keeps_of_a_posting():
    from shortlist.collect import cut
    from shortlist.check import cfg
    long_post = "About the role. " + "We build things. " * 600 + "Requirements: 4+ years in strategy. " * 100
    kept = cut(long_post)
    assert 2500 < len(kept) <= cfg()["posting_chars"] == 6000
    assert cut(None) == "" and cut("Short posting.") == "Short posting."


def test_reopened_posting_marks_a_new_write_up_only_when_it_says_more():
    from shortlist.collect import keep_text

    class DB:
        def __init__(self): self.saved = {}
        def update(self, table, match, values): self.saved[match["id"]] = values

    def role(i, brief, low=None):
        return {"id": i, "brief": brief, "experience_min": low, "experience_max": None, "employment_type": None}

    db = DB()
    assert keep_text(db, role(1, "x" * 2400), "y" * 5000, (3, 5)) == (True, True, False)
    assert db.saved[1]["rewrite"] is True and db.saved[1]["experience_min"] == 3 and db.saved[1]["filled_at"]
    assert keep_text(db, role(2, "x" * 2400), "y" * 2500, (None, None)) == (True, False, False)
    assert "rewrite" not in db.saved[2] and len(db.saved[2]["brief"]) == 2500       # barely longer
    assert keep_text(db, role(3, "x" * 2400, low=2), "y" * 900, (4, None)) == (False, False, False)
    assert set(db.saved[3]) == {"filled_at"}                    # shorter text, years already known
    made = "A short line.\nDoes: runs pricing\nWants: five years"   # the first system's write-up
    assert keep_text(db, role(4, made), "y" * 1500, (None, None))[0] is True
    assert db.saved[4]["brief"] == "y" * 1500 and "rewrite" not in db.saved[4]      # was made from 2,500
    assert keep_text(db, role(5, made), "y" * 4000, (None, None))[0] and db.saved[5]["rewrite"] is True
    assert keep_text(db, role(6, "x" * 400), "y" * 4000, (12, None)) == (True, True, True)
    assert db.saved[6]["shown"] is False and "rewrite" not in db.saved[6]           # above the range


def test_export_files_hold_no_more_text_than_one_helper_reads(tmp_path, monkeypatch):
    import json
    from shortlist import check
    monkeypatch.setattr(check, "CHECK_DIR", tmp_path)
    rows = [{"id": i, "about": "x" * 6000} for i in range(100)]
    said = []
    files = check._write(rows, 100, 2, said.append, "to write up")
    assert len(files) == 2 and said[0].startswith("34 more wait")   # 33 long postings a file; the rest wait
    assert all(sum(len(r["about"]) for r in json.loads(f.read_text())) <= check.FILE_CHARS for f in files)
    files = check._write([{"id": i, "about": "x" * 500} for i in range(250)], 100, 20, lambda m: None, "w")
    assert [len(json.loads(f.read_text())) for f in files] == [100, 100, 50]


def test_a_role_sent_only_for_a_new_write_up_is_not_judged_again(tmp_path, monkeypatch):
    import json
    from shortlist import check
    (tmp_path / "part-01.json").write_text(json.dumps([{"id": 1, "rewrite": True}, {"id": 2, "rewrite": True},
                                                       {"id": 3}]))
    (tmp_path / "out-01.json").write_text(json.dumps([
        {"id": 1, "role_type": "finance", "summary": "s", "duties": ["Runs pricing."]},
        {"id": 2, "role_type": "none", "reason": "too senior", "duties": ["Leads."]},
        {"id": 3, "role_type": "product", "summary": "s", "duties": ["Ships."]}]))
    monkeypatch.setattr(check, "CHECK_DIR", tmp_path)
    sent = {}

    class Db:
        def rpc(self, fn, rows=None, ids=None):
            sent[fn] = rows if rows is not None else ids
            return len(sent[fn])
    check.import_answers(Db(), log=lambda m: None)
    assert [r["id"] for r in sent["sl_apply_checks"]] == [3]
    assert [r["id"] for r in sent["sl_apply_breakdowns"]] == [1, 3]
    assert sent["sl_rewritten"] == [1, 2, 3]


def test_years_asked_reads_an_ask_without_the_word_experience():
    from shortlist.collect import years_asked
    assert years_asked("What You Bring 3+ years in a customer-facing role") == (3, None)
    assert years_asked("MBA from a business school. 8 or more years of brand marketing") == (8, None)
    assert years_asked("Qualifications 3-5+ years of Capital Markets, Treasury or Asset Management work") == (3, 5)
    assert years_asked("At least 3 years managing corporate travel programmes") == (3, None)
    assert years_asked("Experience: No experience mandatory, we want people willing to learn") == (0, None)
    assert years_asked("Trusted by customers for 50+ years") == (None, None)          # the company's age
    assert years_asked("A firm with 25+ years of heritage in lending") == (None, None)


def test_live_check_takes_off_only_roles_whose_every_posting_is_closed(monkeypatch):
    from datetime import timedelta
    from shortlist import collect
    old = (collect.now() - timedelta(days=25)).isoformat()
    young = (collect.now() - timedelta(days=10)).isoformat()
    lately = (collect.now() - timedelta(days=1)).isoformat()

    def role(i, ids, posted=old, checked=None):
        return {"id": i, "source_ids": ids, "posted_at": posted, "first_seen_at": posted, "live_checked_at": checked}

    rows = [role(1, ["linkedin:closed1"]),                          # closed: taken off
            role(2, ["linkedin:open1"]),                            # open: stays, stamped
            role(3, ["linkedin:closed2", "naukri:nk-open2"]),       # Naukri open settles it, LinkedIn not asked
            role(4, ["linkedin:closed3", "naukri:nk-closed4"]),     # both closed: taken off
            role(5, ["linkedin:unsure"]),                           # could not tell: untouched
            role(6, ["indeed:in-x"]),                               # cannot be checked: untouched
            role(7, ["linkedin:closed5"], posted=young),            # too young: not looked at
            role(8, ["linkedin:closed6"], checked=lately),          # looked at yesterday: not again
            role(9, ["linkedin:closed7"], posted=(collect.now() - timedelta(days=40)).isoformat())]  # too old to be on the site

    class DB:
        def __init__(self): self.saved = {}
        def select(self, table, params): return rows
        def update(self, table, match, values): self.saved[match["id"]] = values

    asked = []

    class Site:
        def closed(self, key):
            asked.append(key)
            return None if key == "unsure" else key.startswith("closed")

    db = DB()
    out = collect.live_check(db, log=lambda m: None, make={"linkedin": Site, "naukri": Site})
    assert out == (4, 2)
    assert sorted(db.saved) == [1, 2, 3, 4]
    assert db.saved[1]["is_stale"] is True and db.saved[1]["closed_at"]
    assert db.saved[4]["is_stale"] is True
    assert set(db.saved[2]) == set(db.saved[3]) == {"live_checked_at"}
    assert "closed2" not in asked and "closed5" not in asked and "closed6" not in asked and "closed7" not in asked
    assert "open2" in asked and "closed4" in asked            # the "nk-" is taken off for Naukri


def test_live_check_never_calls_a_role_closed_when_the_site_pushes_back():
    from datetime import timedelta
    from shortlist import collect
    from collector.sources import Blocked
    old = (collect.now() - timedelta(days=25)).isoformat()
    rows = [{"id": i, "source_ids": [f"linkedin:{i}"], "posted_at": old, "first_seen_at": old,
             "live_checked_at": None} for i in (1, 2, 3)]

    class DB:
        saved = {}
        def select(self, table, params): return rows
        def update(self, table, match, values): self.saved[match["id"]] = values

    class Site:
        calls = 0
        def closed(self, key):
            Site.calls += 1
            raise Blocked("3 blocks")

    assert collect.live_check(DB(), log=lambda m: None, make={"linkedin": Site}) == (0, 0)
    assert DB.saved == {} and Site.calls == 1                 # stops asking after the push-back


def test_linkedin_closed_reads_the_page_and_the_status():
    from collector.sources import linkedin as L
    li = L.LinkedIn(log=lambda m: None)
    pages = {"a": ('<figcaption class="closed-job__flavor--closed">No longer accepting applications</figcaption>', 200),
             "b": ('<div class="show-more-less-html__markup">Run pricing.</div>', 200),
             "c": (None, 404), "d": (None, 500), "e": ("<html>sign in</html>", 200)}

    def get(url, params=None):
        body, li.last_status = pages[url.rsplit("/", 1)[1]]
        return body
    li._get = get
    assert [li.closed(k) for k in "abcde"] == [True, False, True, None, None]
