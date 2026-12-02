"""A network drop must never look like "no more results" (that marked steps done with 0 jobs)."""

import pytest
import requests

from collector.sources import NetworkDown
from collector.sources import linkedin as li_mod


class _Resp:
    status_code, url, text = 200, "https://www.linkedin.com/x", "<li>ok</li>"


def _client(monkeypatch, answers, up):
    monkeypatch.setattr(li_mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(li_mod, "online", lambda: up["now"])
    li = li_mod.LinkedIn(log=lambda *a: None)
    li.rest_every = 0

    def get(url, params=None, timeout=None):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    li.http.get = get
    return li


def test_waits_out_a_drop_and_carries_on(monkeypatch):
    up = {"now": False}
    def back(limit, log=None):
        up["now"] = True
        return True
    monkeypatch.setattr(li_mod, "wait_until_online", back)
    err = requests.ConnectionError("Failed to resolve")
    li = _client(monkeypatch, [err, _Resp()], up)
    assert li._get("u") == "<li>ok</li>"


def test_internet_stays_down_fails_the_step(monkeypatch):
    monkeypatch.setattr(li_mod, "wait_until_online", lambda limit, log=None: False)
    li = _client(monkeypatch, [requests.ConnectionError("Failed to resolve")], {"now": False})
    with pytest.raises(NetworkDown):
        li._get("u")


def test_linkedin_going_quiet_rests_like_a_push_back(monkeypatch):
    t = requests.ReadTimeout("Read timed out")
    li = _client(monkeypatch, [t, t, t, _Resp()], {"now": True})
    assert li._get("u") == "<li>ok</li>"
    assert li.blocks == 1


class _429(_Resp):
    status_code = 429


def test_rest_schedule_then_blocked(monkeypatch):
    rests = []
    li = _client(monkeypatch, [_429()] * 9, {"now": True})
    monkeypatch.setattr(li_mod.time, "sleep", lambda s: rests.append(s))
    li.block_rests = [m * 60 for m in (5, 5, 10, 10, 20, 20, 30, 30)]
    li.quick_retries = []
    with pytest.raises(li_mod.Blocked):
        li._get("u")
    long_rests = [r / 60 for r in rests if r >= 60]
    assert long_rests == [5, 5, 10, 10, 20, 20, 30, 30]


def test_one_off_429_is_retried_without_a_push_back(monkeypatch):
    li = _client(monkeypatch, [_429(), _Resp()], {"now": True})
    li.quick_retries = [15, 30, 60]
    assert li._get("u") == "<li>ok</li>"
    assert li.blocks == 0 and li.wait == li.delay


def test_429s_past_the_short_retries_count_as_a_push_back(monkeypatch):
    waits = []
    li = _client(monkeypatch, [_429()] * 4 + [_Resp()], {"now": True})
    monkeypatch.setattr(li_mod.time, "sleep", waits.append)
    li.quick_retries = [15, 30, 60]
    li.block_rests = [5 * 60]
    assert li._get("u") == "<li>ok</li>"
    assert li.blocks == 1
    assert [w for w in waits if 10 < w < 100] and 300 in waits   # 3 short waits, then the 5-min rest
    assert len([w for w in waits if 10 < w < 100]) == 3


def test_slower_pace_held_after_push_back(monkeypatch):
    li = _client(monkeypatch, [_429()] + [_Resp()] * 5, {"now": True})
    li.slow_for = 3
    li.quick_retries = []
    for _ in range(3):                        # the push-back plus 3 good answers
        li._get("u")
    assert li.wait == li.delay * 2            # still held
    li._get("u")
    assert li.wait < li.delay * 2             # then eases back


def test_database_waits_out_a_drop(monkeypatch):
    from collector import db as db_mod
    calls, up = [], {"now": False}
    class S:
        def request(self, method, url, **kw):
            calls.append(1)
            if not up["now"]:
                raise requests.ConnectionError("Failed to resolve")
            return type("R", (), {"status_code": 200, "text": "", "headers": {}, "json": lambda self: None})()
    def back(limit, log=None):
        up["now"] = True
        return True
    monkeypatch.setattr(db_mod, "online", lambda: up["now"])
    monkeypatch.setattr(db_mod, "wait_until_online", back)
    monkeypatch.setattr(db_mod.time, "sleep", lambda s: pytest.fail("should not use up a retry"))
    d = db_mod.DB.__new__(db_mod.DB)
    d.s = S()
    assert d._send("GET", "u") is None and len(calls) == 2


def test_database_retries_a_cloudflare_error_page(monkeypatch):
    from collector import db as db_mod
    pages = [(409, "text/html; charset=UTF-8"), (200, "application/json")]
    class S:
        def request(self, method, url, **kw):
            code, kind = pages.pop(0)
            return type("R", (), {"status_code": code, "text": "", "headers": {"content-type": kind},
                                  "json": lambda self: None})()
    waited = []
    monkeypatch.setattr(db_mod.time, "sleep", waited.append)
    d = db_mod.DB.__new__(db_mod.DB)
    d.s = S()
    assert d._send("GET", "u") is None and waited == [db_mod.DB.WAITS[0]] and not pages
