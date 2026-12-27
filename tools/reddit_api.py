#!/usr/bin/env python3
"""reddit_api.py -- the one place that talks to redditapis.com, a third-party reseller of Reddit data that is
not affiliated with Reddit. READS ONLY: this file never calls its login, vote, comment, submit or message
endpoints, and nothing here should be extended to. The key is read from the orchestrator's key file at
runtime and never printed. Every call is counted; a run stops at its cap rather than spend past it.
"""
import json, requests
KEYS = "/home/adrian/orchestrator/config/api_keys.json"
BASE = "https://api.redditapis.com"
READ_COST = 0.0015
UA = "galena-research-bot"


def _key():
    with open(KEYS) as f:
        keys = json.load(f)
    for name, e in keys.items():
        if "redditapi" in name.lower().replace("_", "").replace("-", ""):
            return e if isinstance(e, str) else (e.get("api_key") or e.get("key") or e.get("token"))
    raise RuntimeError("no redditapis entry in config/api_keys.json")


class Client:
    def __init__(self, cap):
        self.cap, self.calls, self.h = cap, 0, {"Authorization": "Bearer " + _key(), "User-Agent": UA}

    def account(self):                                    # free
        r = requests.get(BASE + "/account/me", headers=self.h, timeout=30)
        return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else {})

    def read(self, path, **params):
        """One billed read. Returns (data, error). Never raises for an HTTP answer."""
        assert path.startswith("/api/reddit/") and not any(w in path for w in
               ("login", "vote", "submit", "comment/reply", "message", "session", "schedule")), "reads only"
        if self.calls >= self.cap:
            return None, "run cap reached"
        self.calls += 1
        try:
            r = requests.get(BASE + path, headers=self.h, params=params, timeout=60)
        except requests.RequestException as e:
            return None, type(e).__name__
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}: {r.text[:120]}"
        return r.json(), None

    @property
    def spent(self):
        return round(self.calls * READ_COST, 4)
