"""Small Supabase client over its REST API (service key: read and write)."""

import json
import time

import requests

from .net import online, wait_until_online
from .settings import secret

try:
    import certifi
    _VERIFY = certifi.where()
except ImportError:
    _VERIFY = True


class DB:
    def __init__(self):
        url = secret("SUPABASE_URL").rstrip("/")
        url = url[: -len("/rest/v1")] if url.endswith("/rest/v1") else url   # either form works
        self.base = url + "/rest/v1"
        key = secret("SUPABASE_SERVICE_KEY")
        self.s = requests.Session()
        self.s.verify = _VERIFY
        self.s.headers.update({
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        })

    WAITS = [5, 15, 30, 60, 120]        # about 4 minutes in all, for a slow or busy Supabase
    OFFLINE_WAIT = 30 * 60              # and up to 30 minutes when the internet itself is down

    def _send(self, method, url, **kw):
        """One request, retried on network errors, 5xx, and HTML error pages: Supabase
        itself always answers in JSON, so an HTML page is Cloudflare in front of it
        having a moment (e.g. 'DNS resolution error' sent as 409, 16 Nov)."""
        waits = list(self.WAITS) + [None]
        while True:
            try:
                r = self.s.request(method, url, **kw)
                passing = r.status_code >= 500 or "text/html" in r.headers.get("content-type", "")
                if not passing or waits[0] is None:
                    return self._check(r)
            except requests.RequestException:
                if not online() and wait_until_online(self.OFFLINE_WAIT):
                    continue                            # the drop is over: try again, same budget
                if waits[0] is None:
                    raise
            time.sleep(waits.pop(0))

    def _check(self, r):
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase {r.request.method} {r.url.split('?')[0]} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.text else None

    def rpc(self, fn, **args):
        return self._send("POST", f"{self.base}/rpc/{fn}", data=json.dumps(args, default=str), timeout=120)

    def select(self, table, params=None):
        """Read all matching rows, 1,000 at a time."""
        out, start = [], 0
        while True:
            rows = self._send("GET", f"{self.base}/{table}", params=params or {},
                              headers={"Range": f"{start}-{start + 999}"}, timeout=60)
            out += rows
            if len(rows) < 1000:
                return out
            start += 1000

    def select_by_id(self, table, params=None, size=1000):
        """Read all matching rows of a large table in id order, each page starting after the
        last id of the one before. Unlike select(), a late page costs no more than the first:
        nothing is skipped over, so a table of 100,000+ rows cannot run into the time limit.
        `select` must include id."""
        out, last = [], 0
        while True:
            rows = self._send("GET", f"{self.base}/{table}", timeout=60,
                              params={**(params or {}), "id": f"gt.{last}", "order": "id", "limit": size})
            out += rows
            if len(rows) < size:
                return out
            last = rows[-1]["id"]

    def insert(self, table, row):
        return self._send("POST", f"{self.base}/{table}", data=json.dumps(row, default=str),
                          headers={"Prefer": "return=representation"}, timeout=60)[0]

    def update(self, table, match, values):
        params = {k: f"eq.{v}" for k, v in match.items()}
        return self._send("PATCH", f"{self.base}/{table}", params=params,
                          data=json.dumps(values, default=str), timeout=60)

    def upsert(self, table, rows, on_conflict):
        for i in range(0, len(rows), 500):
            self._send("POST", f"{self.base}/{table}", params={"on_conflict": on_conflict},
                       data=json.dumps(rows[i:i + 500], default=str),
                       headers={"Prefer": "resolution=merge-duplicates,return=minimal"}, timeout=120)

    def upsert_jobs(self, rows):
        out = []
        for i in range(0, len(rows), 200):
            out += self.rpc("upsert_jobs", rows=rows[i:i + 200])
        return out

    def described_keys(self, keys):
        """Of these dedupe keys, the jobs already saved with a description (or tagged)."""
        found, keys = set(), list(keys)
        for i in range(0, len(keys), 100):
            quoted = ",".join('"' + k.replace("\\", "\\\\").replace('"', '\\"') + '"' for k in keys[i:i + 100])
            rows = self.select("jobs", {"select": "dedupe_key", "dedupe_key": f"in.({quoted})",
                                        "or": "(description_trimmed.not.is.null,tagged_at.not.is.null)"})
            found |= {r["dedupe_key"] for r in rows}
        return found

    def known_source_ids(self, ids):
        found = set()
        ids = list(ids)
        for i in range(0, len(ids), 500):
            found |= set(self.rpc("known_source_ids", ids=ids[i:i + 500]) or [])
        return found
