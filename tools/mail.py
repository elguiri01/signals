"""Email, through SendGrid. Brought in on 29 December 2026 in place of the portfolio's sendgrid_auth_all.py, which
also loaded a Cloudflare token the product has no use for. The key is read at the moment of use and never printed."""
import json

KEYS = "/home/adrian/orchestrator/config/api_keys.json"
SG_BASE = "https://api.sendgrid.com/v3"


def headers():
    with open(KEYS) as f:
        k = json.load(f).get("sendgrid")
    if not k:
        raise RuntimeError("no SendGrid key in the key file")
    return {"Authorization": "Bearer " + k, "Content-Type": "application/json"}


def domains():
    """The sending domains SendGrid has authenticated, by name. Empty if it did not answer or refused the key."""
    import requests
    r = requests.get(SG_BASE + "/whitelabel/domains", params={"limit": 500}, headers=headers(), timeout=20)
    return {d["domain"]: d for d in r.json()} if r.status_code == 200 else {}


def send(msg):
    import requests
    return requests.post(SG_BASE + "/mail/send", headers=headers(), json=msg, timeout=30)
