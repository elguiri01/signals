#!/usr/bin/env python3
"""balances.py -- what is left with each outside service the product runs on. Job kind system.balances, queued by the
worker once an hour.  By hand:  python3 tools/balances.py

A short balance at one provider stops the product for every company at once. For each service this asks the
provider's own account page (through the same runtime key loaders the paying code uses; no key is ever printed),
works out how many days the balance lasts at our recent rate of spend, and tells the operator when a balance is
below its line, has under 14 days left, or the service has stopped answering twice in a row. It tells them again
once a day while that is true. Where a provider has no way to ask for the balance, we say so and test that it still
answers with a call costing a small fraction of a cent. Nothing here ever adds money: that is a person's job.
"""
import sqlite3, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from jobs import handler

RUNWAY_MIN = 14
SERVICES = {   # service: (label, what stops without it, tell the operator below, where a person tops it up)
    "dataforseo": ("DataForSEO", "Every search: finding forum conversations and external sources. The balance is shared with the other Galena Hall sites.", 15.0, "app.dataforseo.com, Billing"),
    "anthropic": ("Anthropic (Claude)", "Reading documents, the fact check, sorting and reading conversations, support answers.", None, "console.anthropic.com, Billing. Turn on auto-reload there."),
    "deepseek": ("DeepSeek", "Writing every context page. Reached through the local model proxy, which holds the key.", None, "platform.deepseek.com, Top up"),
    "openrouter": ("OpenRouter", "The second reader of every sentence on a context page, and screening conversations for relevance. If it is down, pages are checked by one reader and say so.", 10.0, "openrouter.ai, Credits"),
    "redditapis": ("Reddit data service", "The daily Reddit scan and subreddit rules.", 3.0, "redditapis.com account"),
    "sendgrid": ("SendGrid (email)", "Sign-in links and support alerts.", None, "app.sendgrid.com"),
    "stripe": ("Stripe (payments)", "Starting a subscription, and hearing that one was paid, failed or cancelled. Companies already paying keep running without it.", None, "dashboard.stripe.com. There is no balance: check the key and the webhook endpoint."),
}


def dataforseo():
    import requests, dfs as D
    j = requests.get(D.API + "/appendix/user_data", headers=D.headers(), timeout=60).json()
    m = ((j.get("tasks") or [{}])[0].get("result") or [{}])[0].get("money") or {}
    if m.get("balance") is None:
        raise RuntimeError(str(j.get("status_message", "no balance in the reply"))[:120])
    led = sqlite3.connect(D.DB)
    daily = led.execute("select coalesce(sum(cost_usd), 0) / 14.0 from dfs_spend where ran_at >= datetime('now', '-14 days')").fetchone()[0]
    led.close()
    return float(m["balance"]), "Balance as DataForSEO reports it.", float(daily)


def stripe():
    """The key answers and the webhook endpoint is enabled. Nothing to spend: Stripe's calls are free."""
    import stripe_api as S, db
    c = db.connect()
    try:
        billed = c.execute("select count(*) from tenant where billed_to <> 'nobody'").fetchone()[0]
    finally:
        c.close()
    try:
        ok, j = S.call("GET", "/v1/prices", {"lookup_keys": ["vc_company_monthly"], "limit": 1})
    except S.NotSet:
        if billed:
            raise RuntimeError("no Stripe key in the key file, and %d compan%s billed" % (billed, "y is" if billed == 1 else "ies are"))
        return None, "Not switched on: no Stripe key has been placed and no company is billed.", None
    if not ok:
        raise RuntimeError("the key does not answer: " + S.why(j))
    if not j.get("data"):
        raise RuntimeError("the key answers but the plan is not in Stripe: run billing.py catalogue")
    ok, w = S.call("GET", "/v1/webhook_endpoints", {"limit": 100}, which="catalogue_key")
    if not ok:
        return None, "The key answers and the plan is there. The webhook endpoint could not be checked with this key (%s)." % S.why(w), None
    mine = [x for x in w.get("data", []) if str(x.get("url", "")).rstrip("/").endswith("app.verocontext.com/api/billing/webhook")]
    if not mine:
        raise RuntimeError("no webhook endpoint points at app.verocontext.com/api/billing/webhook")
    if not any(x.get("status") == "enabled" for x in mine):
        raise RuntimeError("the webhook endpoint is switched off in Stripe")
    return None, "The key answers, the plan is there and the webhook endpoint is enabled. Sandbox.", None


def anthropic():
    import providers as orc
    txt, cost = orc.call_claude("Reply with the single word OK.", model="claude-haiku-4-5-20251001", system=None, max_tokens=5)
    if not txt:
        raise RuntimeError("an empty reply")
    return None, "Answering. Anthropic gives no way to read the balance from here, so this cannot warn before it runs out: turn on auto-reload in their console.", None, cost


def deepseek():
    import providers as lr
    txt, cost = lr.call_deepseek("Reply with the single word OK.", max_tokens=5)
    if not txt:
        raise RuntimeError("an empty reply")
    return None, "Answering. The key is held by the local model proxy, so the balance cannot be read from here: check it at DeepSeek.", None, cost


def openrouter():
    import requests, providers as lr
    h = {"Authorization": "Bearer " + lr.openrouter_key()}
    cr = requests.get("https://openrouter.ai/api/v1/credits", headers=h, timeout=30).json().get("data") or {}
    ky = requests.get("https://openrouter.ai/api/v1/key", headers=h, timeout=30).json().get("data") or {}
    left = [x for x in (float(cr["total_credits"]) - float(cr["total_usage"]) if "total_credits" in cr else None, ky.get("limit_remaining")) if x is not None]
    if not left:
        raise RuntimeError("no balance in the reply")
    return float(min(left)), "The smaller of the credits left on the account and the limit left on our key.", float(ky.get("usage_weekly") or 0) / 7.0


def redditapis():
    import reddit_api as ra
    code, a = ra.Client(0).account()
    if code != 200:
        raise RuntimeError("HTTP %s" % code)
    free = (a.get("read_plan") or {}).get("free_reads_remaining")
    return float(a.get("credits_remaining") or 0), "Credits left. %s free reads also remain this month." % (free if free is not None else "No"), None


def sendgrid():
    import mail
    d = mail.domains()
    if not d:
        raise RuntimeError("SendGrid did not answer, or refused the key")
    ours = [v for k, v in d.items() if "verocontext.com" in k]
    if not ours or not ours[0].get("valid"):
        raise RuntimeError("the sending domain verocontext.com is not showing as authenticated")
    return None, "Answering, and verocontext.com is authenticated for sending. Sending limits depend on the plan and are not read here.", None


CHECKS = {"dataforseo": dataforseo, "anthropic": anthropic, "deepseek": deepseek, "openrouter": openrouter, "redditapis": redditapis, "sendgrid": sendgrid, "stripe": stripe}


def dataforseo_can_afford(usd):
    """Used by a paid search before it posts: (enough, balance)."""
    bal = dataforseo()[0]
    return bal >= usd * 1.1, bal


@handler("system.balances")
def check(ctx):
    c, bad, said = ctx.c, [], []
    for svc, (label, used_for, low_default, top_up) in SERVICES.items():
        prev = c.execute("select status, low_at, alerted_at < now() - interval '24 hours' or alerted_at is null from service_balance where service=%s", (svc,)).fetchone()
        low_at = prev[1] if prev and prev[1] is not None else low_default
        try:
            r = CHECKS[svc]()
            bal, detail, daily = r[0], r[1], r[2]
            if len(r) > 3 and r[3]:
                ctx.spend(svc, r[3], "a test that it still answers")
            if daily is None and bal is not None:
                daily = float(c.execute("select coalesce(sum(usd), 0) / 14.0 from spend where provider=%s and at > now() - interval '14 days'", (svc,)).fetchone()[0])
            runway = int(bal / daily) if bal is not None and daily and daily > 0.0001 else None
            status = "low" if bal is not None and ((low_at is not None and bal < low_at) or (runway is not None and runway < RUNWAY_MIN)) else "ok"
        except Exception as e:
            bal, daily, runway, status = None, None, None, "failed"
            detail = "The check failed: %s %s" % (type(e).__name__, str(e)[:160])
        c.execute("""insert into service_balance (service, label, used_for, balance, low_at, status, detail, daily_usd, runway_days, top_up, checked_at, ok_at)
                     values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(), case when %s <> 'failed' then now() end)
                     on conflict (service) do update set label=excluded.label, used_for=excluded.used_for, top_up=excluded.top_up, status=excluded.status, detail=excluded.detail,
                       balance=case when excluded.status='failed' then service_balance.balance else excluded.balance end, daily_usd=coalesce(excluded.daily_usd, service_balance.daily_usd),
                       runway_days=excluded.runway_days, low_at=coalesce(service_balance.low_at, excluded.low_at), checked_at=now(), ok_at=coalesce(excluded.ok_at, service_balance.ok_at)""",
                  (svc, label, used_for, bal, low_at, status, detail, daily, runway, top_up, status))
        tell = (status == "low" or (status == "failed" and prev and prev[0] == "failed")) and (not prev or prev[2])
        if status != "ok":
            bad.append("%s: %s" % (label, "$%.2f left%s" % (bal, ", about %d days" % runway if runway is not None else "") if status == "low" else detail))
        if tell:
            said.append((svc, bad[-1], top_up, used_for))
        c.commit()
    if said:
        try:
            import alert as notify
            notify.send("VeroContext: a service the product depends on needs attention.\n" + "\n".join("- %s\n  Stops without it: %s\n  Top up: %s" % (b, u, t) for _s, b, t, u in said), "warning")
            c.execute("update service_balance set alerted_at=now() where service = any(%s)", ([s[0] for s in said],))
        except Exception as e:
            bad.append("the operator could not be told: " + type(e).__name__)
    return len(SERVICES), "%d services checked, %d need attention%s" % (len(SERVICES), len(bad), "; operator told about %d" % len(said) if said else ""), bad


if __name__ == "__main__":
    import subprocess
    sys.exit(subprocess.call([sys.executable, str(pathlib.Path(__file__).resolve().parent / "jobs.py"), "run-system", "system.balances"]))
