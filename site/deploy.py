#!/usr/bin/env python3
"""deploy.py -- put the homepage on verocontext.com as a Cloudflare Worker, and read the early-access list.

    python3 site/deploy.py check             what exists at the zone now; changes nothing
    python3 site/deploy.py deploy --confirm  build, upload the worker, add the DNS placeholders and routes
    python3 site/deploy.py list              how many addresses are on the early-access list (count only)

The Cloudflare token is read at runtime by cf_ai_control; this file never sees it printed.
DNS: adds one proxied AAAA 100:: placeholder at verocontext.com and at www, which a Worker route needs. If any
other record already sits at either name it stops and touches nothing.
"""
import datetime as dt, json, pathlib, subprocess, sys
sys.path.insert(0, "/home/adrian/orchestrator")
import requests

HERE = pathlib.Path(__file__).parent
ZONE, WORKER, KV_TITLE, COMPAT = "verocontext.com", "verocontext-site", "verocontext_early_access", "2026-01-01"
HOSTS = ("verocontext.com", "www.verocontext.com")
FORMER = "fontavera.com"          # the earlier name: its routes are pointed at this worker, which redirects them


def ctx(zone=None):
    import cf_ai_control as cf
    h = cf.headers()
    z = requests.get(f"{cf.API}/zones", headers=h, params={"name": zone or ZONE}, timeout=30).json()
    if not z.get("result"):
        sys.exit(f"ABORT: the token cannot see a zone named {zone or ZONE}: {z.get('errors')}")
    return cf, h, z["result"][0]["account"]["id"], z["result"][0]["id"], z["result"][0]["status"]


def state(cf, h, zid):
    recs = requests.get(f"{cf.API}/zones/{zid}/dns_records", headers=h, params={"per_page": 100}, timeout=30).json().get("result") or []
    routes = requests.get(f"{cf.API}/zones/{zid}/workers/routes", headers=h, timeout=30).json().get("result") or []
    return recs, routes


def namespace(cf, h, acct, create):
    ns = requests.get(f"{cf.API}/accounts/{acct}/storage/kv/namespaces", headers=h, params={"per_page": 100}, timeout=60).json()
    nid = next((n["id"] for n in ns.get("result", []) if n["title"] == KV_TITLE), None)
    if not nid and create:
        r = requests.post(f"{cf.API}/accounts/{acct}/storage/kv/namespaces", headers=h, json={"title": KV_TITLE}, timeout=60).json()
        if not r.get("success"):
            sys.exit(f"ABORT: KV create failed: {r.get('errors')}")
        nid = r["result"]["id"]; print("created KV namespace", KV_TITLE)
    return nid


def main():
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    cf, h, acct, zid, zstatus = ctx()
    recs, routes = state(cf, h, zid)
    if step == "check":
        print("zone status:", zstatus)
        print("dns records:", [(r["type"], r["name"], r["content"][:40], r.get("proxied")) for r in recs] or "none")
        print("routes:", [(r["pattern"], r.get("script")) for r in routes] or "none")
        print("early-access namespace:", "exists" if namespace(cf, h, acct, False) else "not yet")
        return
    if step == "list":
        nid = namespace(cf, h, acct, False)
        n = len(requests.get(f"{cf.API}/accounts/{acct}/storage/kv/namespaces/{nid}/keys", headers=h, params={"prefix": "ea:", "limit": 1000}, timeout=60).json().get("result") or []) if nid else 0
        print("addresses on the early-access list:", n)
        return
    if step != "deploy" or "--confirm" not in sys.argv:
        sys.exit(__doc__)
    for host in HOSTS:
        other = [r for r in recs if r["name"] == host and r["type"] in ("A", "AAAA", "CNAME") and not (r["type"] == "AAAA" and r["content"] == "100::")]
        if other:
            sys.exit(f"ABORT: {host} already has {[(r['type'], r['content']) for r in other]}; not touching it")
    subprocess.run([sys.executable, str(HERE / "build.py")], check=True)
    nid = namespace(cf, h, acct, True)
    meta = {"main_module": "worker.js", "compatibility_date": COMPAT, "bindings": [{"type": "kv_namespace", "name": "LIST", "namespace_id": nid}]}
    files = {"metadata": ("metadata.json", json.dumps(meta), "application/json"),
             "worker.js": ("worker.js", (HERE / "worker.js").read_text(), "application/javascript+module"),
             "icons.js": ("icons.js", (HERE / "icons.js").read_text(), "application/javascript+module"),
             "index.html": ("index.html", (HERE / "index.html").read_text(), "text/plain")}
    hh = {k: v for k, v in h.items() if k.lower() != "content-type"}
    r = requests.put(f"{cf.API}/accounts/{acct}/workers/scripts/{WORKER}", headers=hh, files=files, timeout=120).json()
    if not r.get("success"):
        sys.exit(f"ABORT: upload failed: {json.dumps(r.get('errors'))[:400]}")
    print("uploaded worker", WORKER)
    for host in HOSTS:
        if not any(x["name"] == host and x["type"] == "AAAA" for x in recs):
            r = requests.post(f"{cf.API}/zones/{zid}/dns_records", headers=h, timeout=30,
                              json={"type": "AAAA", "name": host, "content": "100::", "proxied": True, "ttl": 1,
                                    "comment": "homepage worker placeholder (signals/site/deploy.py), added " + dt.date.today().isoformat()}).json()
            if not r.get("success"):
                sys.exit(f"ABORT: DNS failed for {host}: {r.get('errors')}")
            print("dns record added:", host)
        pat = host + "/*"
        if not any(x.get("pattern") == pat for x in routes):
            r = requests.post(f"{cf.API}/zones/{zid}/workers/routes", headers=h, json={"pattern": pat, "script": WORKER}, timeout=30).json()
            if not r.get("success"):
                sys.exit(f"ABORT: route failed for {pat}: {r.get('errors')}")
            print("route bound:", pat)
    _, _, _, fzid, _ = ctx(FORMER)
    for x in requests.get(f"{cf.API}/zones/{fzid}/workers/routes", headers=h, timeout=30).json().get("result") or []:
        if x.get("script") != WORKER:
            r = requests.put(f"{cf.API}/zones/{fzid}/workers/routes/{x['id']}", headers=h, json={"pattern": x["pattern"], "script": WORKER}, timeout=30).json()
            print("former name route", x["pattern"], "now redirects" if r.get("success") else f"NOT changed: {r.get('errors')}")
    print(f"DEPLOY SUMMARY: {ZONE} is served by", WORKER)


if __name__ == "__main__":
    main()
