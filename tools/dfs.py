"""The product's own DataForSEO client: search results, search volumes, and the record of what each call cost.
Brought in from the portfolio's dataforseo.py on 29 December 2026 so the product stands on its own code. Only what
the product uses came across; the portfolio's link resolver and snapshots did not.

The login is read at run time from the key file and never printed. The DataForSEO account is shared with the
portfolio, so each call is also written to the portfolio's ledger when that file is there; the product's own
record is its spend table, written by the caller."""
import base64, json, os, sys, time
from datetime import datetime, timezone

import requests

KEYS = "/home/adrian/orchestrator/config/api_keys.json"
DB = os.path.expanduser("~/orchestrator/orchestrator.db")       # the shared account's ledger
API = "https://api.dataforseo.com/v3"
COST = {"standard": 0.0006, "priority": 0.0012, "live": 0.002}
LAST_COST = None                                                # what the provider charged for the last serp_live call
TASK_LAST_COST = {}                                             # keyword -> what the provider charged at task_post
TASK_POLL_S, TASK_TIMEOUT_S = 20, 1500


def headers():
    try:
        with open(KEYS) as f:
            d = json.load(f).get("dataforseo") or {}
    except Exception as e:
        sys.exit("ABORT: the key file could not be read (%s)" % type(e).__name__)
    if not d.get("login") or not d.get("password"):
        sys.exit("ABORT: no DataForSEO login in the key file")
    token = base64.b64encode(("%s:%s" % (d["login"], d["password"])).encode()).decode()
    return {"Authorization": "Basic " + token, "Content-Type": "application/json"}


def record(conn, endpoint, n, mode, cost=None):
    """One line in the shared ledger. cost is the provider's own figure where we have it."""
    c = cost if cost is not None else n * COST.get(mode, 0.0006)
    caller = os.path.abspath(sys.argv[0]) if sys.argv and sys.argv[0] not in ("", "-c") else (sys.argv[0] if sys.argv else "")
    try:
        conn.execute("ALTER TABLE dfs_spend ADD COLUMN caller TEXT")
    except Exception:
        pass                                                    # already there
    conn.execute("INSERT INTO dfs_spend (ran_at,endpoint,requests,mode,cost_usd,caller) VALUES (?,?,?,?,?,?)",
                 (datetime.now(timezone.utc).isoformat(), endpoint, n, mode, c, caller))
    conn.commit()
    return c


def serp_live(h, keyword, location=2840, language="en", depth=20, **extra):
    """One page of search results, at once. (res, err)."""
    extra.pop("resolve_goto", None); extra.pop("wall_wait", None); extra.pop("goto_focus", None)   # the portfolio's resolver is not here
    global LAST_COST
    j = requests.post(API + "/serp/google/organic/live/advanced", headers=h, timeout=120,
                      json=[{"keyword": keyword, "location_code": location, "language_code": language, "depth": depth, **extra}]).json()
    LAST_COST = j.get("cost")
    if j.get("status_code") != 20000:
        return None, j.get("status_message", "error")
    try:
        return j["tasks"][0]["result"][0], None
    except Exception:
        return None, "no result in response"


def serp_tasks(h, keywords, location=2840, language="en", depth=20, poll_s=None, timeout_s=None, **extra):
    """Search results from the standard queue: one post for all keywords, then each is collected when ready.
    {keyword: (res, err)}. Costs land in TASK_LAST_COST[keyword]."""
    extra.pop("fallback", None); extra.pop("resolve_goto", None); extra.pop("wall_wait", None); extra.pop("goto_focus", None)
    poll_s, timeout_s = poll_s or TASK_POLL_S, timeout_s or TASK_TIMEOUT_S
    out, kws = {}, list(dict.fromkeys(keywords))
    for i in range(0, len(kws), 100):
        chunk = kws[i:i + 100]
        body = [{"keyword": kw, "location_code": location, "language_code": language, "depth": depth, "priority": 1,
                 "resolve_goto_urls": True, "tag": "k%d" % (i + j), **extra} for j, kw in enumerate(chunk)]
        try:
            j = requests.post(API + "/serp/google/organic/task_post", headers=h, json=body, timeout=120).json()
        except Exception as e:
            out.update({kw: (None, "task_post " + type(e).__name__) for kw in chunk}); continue
        if j.get("status_code") != 20000:
            out.update({kw: (None, "task_post " + str(j.get("status_message", "error"))) for kw in chunk}); continue
        pending, by_tag = {}, {"k%d" % (i + n): kw for n, kw in enumerate(chunk)}
        for t in j.get("tasks") or []:
            d = t.get("data") or {}
            kw = by_tag.get(d.get("tag")) or (d.get("keyword") if d.get("keyword") in chunk else None)
            if kw is None:
                continue
            if t.get("status_code") != 20100 or not t.get("id"):
                out[kw] = (None, "task_post " + str(t.get("status_message", "error"))); continue
            TASK_LAST_COST[kw] = t.get("cost"); pending[t["id"]] = kw
        for kw in chunk:
            if kw not in out and kw not in pending.values():
                out[kw] = (None, "task_post: task missing from response")
        start = time.time()
        while pending and time.time() - start < timeout_s:
            time.sleep(poll_s)
            for tid, kw in list(pending.items()):
                try:
                    t = (requests.get(API + "/serp/google/organic/task_get/advanced/" + tid, headers=h, timeout=120).json().get("tasks") or [{}])[0]
                except Exception:
                    continue                                    # passing fault: next round
                sc = t.get("status_code")
                if sc in (40601, 40602):                        # handed over, or still in the queue
                    continue
                del pending[tid]
                if sc != 20000:
                    out[kw] = (None, "task_get " + str(t.get("status_message", sc))); continue
                try:
                    res = t["result"][0]
                except Exception:
                    out[kw] = (None, "task_get: no result"); continue
                res["_dfs_queue"], res["_dfs_task_id"] = "standard", tid
                out[kw] = (res, None)
        for tid, kw in pending.items():
            out[kw] = (None, "task_get timeout after %ds (task %s)" % (timeout_s, tid))
    return out


def volume(h, keywords, location=2840, language="en"):
    """Monthly searches for up to 700 phrases in one call, about 5 cents whatever the number. (result, err)."""
    j = requests.post(API + "/keywords_data/google_ads/search_volume/live", headers=h, timeout=180,
                      json=[{"keywords": list(keywords)[:700], "location_code": location, "language_code": language}]).json()
    if j.get("status_code") != 20000:
        return None, j.get("status_message", "error")
    try:
        return j["tasks"][0]["result"], None
    except Exception:
        return None, "no result in response"
