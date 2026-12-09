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
