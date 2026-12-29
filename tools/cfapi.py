"""Cloudflare, for deploying the product's own site and app. Brought in from the portfolio's cf_ai_control.py on
29 December 2026: only the address and the request headers. The credential is read at the moment of use and is
never returned to anything that prints it."""
import json, sys

KEYS = "/home/adrian/orchestrator/config/api_keys.json"
API = "https://api.cloudflare.com/client/v4"


def headers():
    """An API token, or the older email-and-key pair, whichever the key file holds."""
    try:
        with open(KEYS) as f:
            val = json.load(f).get("cloudflare")
    except Exception as e:
        sys.exit("ABORT: the key file could not be read (%s)" % type(e).__name__)
    if isinstance(val, dict):
        if val.get("email") and val.get("key"):
            return {"X-Auth-Email": val["email"], "X-Auth-Key": val["key"], "Content-Type": "application/json"}
        val = val.get("token") or val.get("api_token") or val.get("key") or ""
    if not val:
        sys.exit("ABORT: no usable Cloudflare entry in the key file")
    return {"Authorization": "Bearer " + val, "Content-Type": "application/json"}
