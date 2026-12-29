#!/usr/bin/env python3
"""test_billing_routes.py -- the Checkout and webhook routes, called as the worker calls them, with Stripe replaced
by a stand-in. The database is the real one and only the test company is touched: it is set to pay for itself for
the length of the test and put back at the end. Nothing reaches Stripe and no key is needed.

The secrets the routes need (the database's, and three test people's sessions) are read here at run time and
handed to the test process in its environment. They are never printed.
"""
import json, os, pathlib, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / "app"))
import db, selftest, billing

c = db.connect()
T = c.execute("select id from tenant where slug='vc-test'").fetchone()[0]
OTHER = c.execute("select id from tenant where slug='vc-test-dryers'").fetchone()[0]
before = c.execute("select markets, lines, product_pages, questions_week, deep_lines, deep_answers_month, cost_ceiling_usd, source, note from entitlement where tenant_id=%s", (T,)).fetchone()


def clear():
    c.execute("delete from billing_operation where tenant_id=%s", (T,)); c.execute("delete from billing_subscription where tenant_id=%s", (T,))
    c.execute("delete from billing_payer where tenant_id=%s", (T,)); c.execute("delete from billing_event where id like 'evt_vctest_%%'"); c.commit()


code = 1
try:
    clear()
    c.execute("update tenant set billed_to='company' where id=%s", (T,)); c.commit()
    link = c.execute("select billing_link_token(%s)", (T,)).fetchone()[0]
    c.execute("delete from billing_subscription where tenant_id=%s", (T,)); c.execute("delete from billing_payer where tenant_id=%s", (T,)); c.commit()   # the first checks expect no record yet
    tokens = {w: selftest.session(e)["access_token"] for w, e in selftest.PEOPLE.items()}
    import importlib.util
    spec = importlib.util.spec_from_file_location("appdeploy", HERE.parent / "app" / "deploy.py"); pub = selftest.pub_key()
    env = dict(os.environ, VC_SUPA=db.SUPA_URL, VC_KEY=pub, VC_SECRET=db.secret_key(), VC_TENANT=str(T), VC_OTHER=str(OTHER), VC_TOKENS=json.dumps(tokens), VC_LINK=link)
    # the link token belongs to a record the first checks need absent: it is put back just before the link is used
    p = subprocess.Popen(["node", str(HERE.parent / "app" / "test_billing_routes.mjs")], env=env, stdout=subprocess.PIPE, text=True)
    for line in p.stdout:
        if line.startswith("starting"):
            pass
        sys.stdout.write(line); sys.stdout.flush()
        if "our record exists before Stripe is called" in line:
            c.execute("update billing_subscription set link_token=%s where tenant_id=%s", (link, T)); c.commit()
    code = p.wait()
    st = billing.standing(c, T)
    ok = (not st["runs"]) and st["state"] == "ended"
    print(("  ok    " if ok else "  FAIL  ") + "and the gate now refuses the cancelled company's paid work" + ("" if ok else " | %s" % st))
    code = code or (0 if ok else 1)
finally:
    c.rollback(); clear()
    c.execute("update tenant set billed_to='nobody' where id=%s", (T,))
    c.execute("update entitlement set markets=%s, lines=%s, product_pages=%s, questions_week=%s, deep_lines=%s, deep_answers_month=%s, cost_ceiling_usd=%s, source=%s, note=%s where tenant_id=%s", before + (T,))
    c.commit()
    left = billing.standing(c, T)
    print("put back: billed to %s, %s, limits from %s" % (left["billed_to"], "runs" if left["runs"] else "STOPPED", left["limits_from"]))
print("TEST SUMMARY: the route tests %s; the test company was put back" % ("passed" if code == 0 else "FAILED"))
sys.exit(code)
