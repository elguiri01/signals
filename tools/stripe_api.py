#!/usr/bin/env python3
"""stripe_api.py -- the product's own small Stripe client, for the droplet's scripts (the catalogue, the nightly
re-read, the services check). The worker has its own in app/billing.js.

The secrets are read from the key file at run time and are never printed, logged or returned to a caller that
prints. Adrian places them himself, under "stripe" in the key file:

    "stripe": {"key": "rk_test_...",             the restricted key the worker uses
               "webhook_secret": "whsec_...",    the signing secret of the webhook endpoint he made in Stripe
               "catalogue_key": "rk_test_..."}   optional: a second key, used only here, that may write products,
                                                 prices and portal configurations and read webhook endpoints

SANDBOX ONLY. A key that is not a test key is refused here, whoever asks. Live mode needs Adrian's explicit go
and a change to this file.
"""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db

API = "https://api.stripe.com"
VERSION = "2026-12-16.endive"          # the same version app/billing.js is written against
SANDBOX_ACCOUNT = "acct_1UrTNuDWP0yQTraQ"


class NotSet(Exception):
    """No Stripe key has been placed in the key file."""


def secret(which="key"):
    """One of the secrets, or None if it is not there. Raises on a live key. Never print what this returns."""
    try:
        with open(db.KEYS) as f:
            e = json.load(f).get("stripe")
    except Exception:
        return None
    v = (e if isinstance(e, dict) else {}).get(which)
    if not v or not isinstance(v, str):
        return None
    if which != "webhook_secret" and "_test_" not in v[:10]:
        raise RuntimeError("the Stripe %s in the key file is not a test key. Sandbox only until Adrian says go; nothing was sent." % which)
    return v


def flat(o, pre="", out=None):
    out = [] if out is None else out
    for k, v in (o.items() if isinstance(o, dict) else enumerate(o)):
        key = "%s[%s]" % (pre, k) if pre else str(k)
        if v is None:
            continue
        if isinstance(v, (dict, list)):
            flat(v, key, out)
        else:
            out.append((key, "true" if v is True else "false" if v is False else str(v)))
    return out


def call(method, path, data=None, idem=None, which="key"):
    """One Stripe call. Returns (ok, body). Raises NotSet when no key has been placed."""
    import requests
    k = secret(which) or (secret("key") if which == "catalogue_key" else None)
    if not k:
        raise NotSet("no Stripe key in the key file")
    h = {"Authorization": "Bearer " + k, "Stripe-Version": VERSION}
    if idem:
        h["Idempotency-Key"] = idem
    kw = {"params": flat(data)} if method == "GET" and data else {"data": flat(data)} if data else {}
    try:
        r = requests.request(method, API + path, headers=h, timeout=40, **kw)
    except requests.RequestException as e:
        return False, {"error": {"message": type(e).__name__}}          # never str(e): keep request details out of logs
    try:
        j = r.json()
    except Exception:
        j = {"error": {"message": "HTTP %d" % r.status_code}}
    if isinstance(j, dict) and j.get("livemode") is True:
        raise RuntimeError("Stripe answered in live mode. Sandbox only: stopping.")
    return r.ok, j


def why(j):
    e = (j or {}).get("error") or {}
    return ("%s %s" % (e.get("code") or e.get("type") or "", e.get("message") or "no reason given")).strip()[:200]
