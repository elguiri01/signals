#!/usr/bin/env python3
"""deploy.py -- put the sign-in page on app.verocontext.com as a Cloudflare Worker.

    python3 app/deploy.py check             what exists now; changes nothing
    python3 app/deploy.py deploy --confirm  upload the worker, add the DNS placeholder and the route

The Supabase project address and its publishable key are written into the script at upload time. The key is the
publishable one, meant for browsers; the secret key must never be put here, and the script refuses one.
"""
import datetime as dt, json, pathlib, sys
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "site")); sys.path.insert(0, str(HERE.parent / "tools"))
import requests, db
import deploy as site

SUPA, HOST, WORKER = "https://zqmeprrvkthidrdeeuik.supabase.co", "app.verocontext.com", "verocontext-app"
# The publishable key is made to be public (it is served to every visitor), so it may live here. Given by Adrian 2026-12-23.
PUBLISHABLE = "sb_publishable_KbXEtU8Uym5Xd25cIj_ctg_OO5m7WK7"


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    cf, h, acct, zid, _ = site.ctx()
    recs, routes = site.state(cf, h, zid)
    key = PUBLISHABLE or db.public_key()
    if step == "check":
        print("publishable key:", "set" if key else "NO: add supabase.publishable_key")
        print("dns at", HOST + ":", [(r["type"], r["content"]) for r in recs if r["name"] == HOST] or "none")
        print("route:", [(r["pattern"], r.get("script")) for r in routes if r["pattern"].startswith(HOST)] or "none")
        return
    if step != "deploy" or "--confirm" not in sys.argv:
        sys.exit(__doc__)
    if not key:
        sys.exit("ABORT: no supabase.publishable_key (or anon_key) in the key file")
    if key.startswith("sb_secret_") or '"service_role"' in key or "service_role" in key:
        sys.exit("ABORT: that is a secret key; only the publishable key may go in a page")
    try:                                       # an old-style key is a token whose middle part names its role
        import base64
        role = json.loads(base64.urlsafe_b64decode(key.split(".")[1] + "==")).get("role") if key.count(".") == 2 else "publishable"
    except Exception:
        role = "unreadable"
    if role not in ("anon", "publishable"):
        sys.exit(f"ABORT: the key's role is {role!r}, not the browser key")
    other = [r for r in recs if r["name"] == HOST and not (r["type"] == "AAAA" and r["content"] == "100::")]
    if other:
        sys.exit(f"ABORT: {HOST} already has {[(r['type'], r['content']) for r in other]}")
    fill = lambda t: t.replace("__SUPABASE_URL__", SUPA).replace("__SUPABASE_KEY__", key)
    secret = db.secret_key()                   # held by the worker only; never printed, never in the page
    if not secret:
        sys.exit("ABORT: no Supabase secret key in the key file; the invite endpoint needs it")
    meta = {"main_module": "worker.js", "compatibility_date": site.COMPAT, "bindings": [{"type": "secret_text", "name": "SUPABASE_SECRET", "text": secret}]}
    import stripe_api                           # the Stripe key and webhook secret, if Adrian has placed them: handed to the worker, never printed
    for name, which in (("STRIPE_KEY", "key"), ("STRIPE_WEBHOOK_SECRET", "webhook_secret")):
        v = stripe_api.secret(which)            # refuses a live key: sandbox only until Adrian says go
        if v:
            meta["bindings"].append({"type": "secret_text", "name": name, "text": v})
    print("stripe:", "key and webhook secret handed to the worker" if len(meta["bindings"]) == 3 else "not switched on (%d of 2 secrets in the key file)" % (len(meta["bindings"]) - 1))
    try:                                        # the Turnstile secret, if Adrian has placed it: {"turnstile": {"secret": "..."}}. Handed to the worker, never printed
        with open(db.KEYS) as f:
            ts = (json.load(f).get("turnstile") or {}).get("secret")
    except Exception:
        ts = None
    if ts and isinstance(ts, str) and not ts.startswith(("1x0000", "2x0000", "3x0000")):      # Cloudflare's published dummy secrets pass everybody: never deployed
        meta["bindings"].append({"type": "secret_text", "name": "TURNSTILE_SECRET", "text": ts})
    print("turnstile:", "secret handed to the worker" if any(b["name"] == "TURNSTILE_SECRET" for b in meta["bindings"]) else "not set: no quick read can start from the form")
    try:                                        # the Google client for YouTube, if Adrian has placed it: {"google_youtube": {"client_id": "...", "client_secret": "..."}}. Never printed
        with open(db.KEYS) as f:
            gy = json.load(f).get("google_youtube") or {}
    except Exception:
        gy = {}
    if gy.get("client_id") and gy.get("client_secret"):
        meta["bindings"] += [{"type": "secret_text", "name": "GOOGLE_CLIENT_ID", "text": gy["client_id"]}, {"type": "secret_text", "name": "GOOGLE_CLIENT_SECRET", "text": gy["client_secret"]}]
    print("youtube:", "Google client handed to the worker" if any(b["name"] == "GOOGLE_CLIENT_ID" for b in meta["bindings"]) else "not set: no channel can be connected")
    files = {"metadata": ("metadata.json", json.dumps(meta), "application/json"),
             "worker.js": ("worker.js", fill((HERE / "worker.js").read_text()), "application/javascript+module"),
             "billing.js": ("billing.js", (HERE / "billing.js").read_text(), "application/javascript+module"),
             "signup.js": ("signup.js", (HERE / "signup.js").read_text(), "application/javascript+module"),
             "youtube.js": ("youtube.js", (HERE / "youtube.js").read_text(), "application/javascript+module"),
             "start.html": ("start.html", (HERE / "start.html").read_text(), "text/plain"),
             "start.js.txt": ("start.js.txt", (HERE / "start.js").read_text(), "text/plain"),
             "icons.js": ("icons.js", (HERE.parent / "site" / "icons.js").read_text(), "application/javascript+module"),
             "app.js.txt": ("app.js.txt", fill((HERE / "app.js").read_text()), "text/plain"),
             "index.html": ("index.html", (HERE / "index.html").read_text(), "text/plain")}
    hh = {k: v for k, v in h.items() if k.lower() != "content-type"}
    r = requests.put(f"{cf.API}/accounts/{acct}/workers/scripts/{WORKER}", headers=hh, files=files, timeout=120).json()
    if not r.get("success"):
        sys.exit(f"ABORT: upload failed: {json.dumps(r.get('errors'))[:400]}")
    print("uploaded worker", WORKER)
    if not any(x["name"] == HOST for x in recs):
        r = requests.post(f"{cf.API}/zones/{zid}/dns_records", headers=h, timeout=30,
                          json={"type": "AAAA", "name": HOST, "content": "100::", "proxied": True, "ttl": 1,
                                "comment": "sign-in worker placeholder (signals/app/deploy.py), added " + dt.date.today().isoformat()}).json()
        print("dns record added:" if r.get("success") else f"DNS FAILED: {r.get('errors')}", HOST)
    if not any(x.get("pattern") == HOST + "/*" for x in routes):
        r = requests.post(f"{cf.API}/zones/{zid}/workers/routes", headers=h, json={"pattern": HOST + "/*", "script": WORKER}, timeout=30).json()
        print("route bound:" if r.get("success") else f"ROUTE FAILED: {r.get('errors')}", HOST + "/*")
    print("DEPLOY SUMMARY:", HOST, "is served by", WORKER)


if __name__ == "__main__":
    main()
