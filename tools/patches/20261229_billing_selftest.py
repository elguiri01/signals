#!/usr/bin/env python3
"""A billing group in the nightly self-test, and the Billing page among the screens it opens. Everything the group
sets is set inside one transaction on its own connection and rolled back, so the company under test is never
really stopped. The billing tests use a test person made an operator inside a rolled-back transaction, never a
real person's identity. Idempotent, anchor-checked; nothing is written if any anchor is missing."""
import pathlib, sys
T = pathlib.Path(__file__).resolve().parents[1]
st, tb = (T / "selftest.py").read_text(), (T / "test_billing.py").read_text()
if "def billing_checks" in st:
    sys.exit("already applied")
GROUP = r'''def billing_checks(tid, ok):
    """Who pays, the limits and the gate, on the test company. Its own connection; everything is rolled back."""
    import billing, datetime as dt
    c = db.connect()
    try:
        ok("billing", "every company says who pays and has a record of what it may hold",
           c.execute("select count(*) from tenant t where not exists (select 1 from entitlement e where e.tenant_id=t.id)").fetchone()[0] == 0)
        s = billing.standing(c, tid)
        ok("billing", "the test company is billed to nobody and runs", s["billed_to"] == "nobody" and s["runs"], s)
        grace, stale = c.execute("select grace_days, stale_days from billing_settings").fetchone()
        ok("billing", "the settings are there: days of grace, days until stale, and the cost ceilings", grace > 0 and stale > 0)
        ago = lambda d: dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=d)
        c.execute("update tenant set billed_to='company' where id=%s", (tid,))
        ok("billing", "billed with no payment made: paid work may not run", not billing.standing(c, tid)["runs"])
        p = c.execute("insert into billing_payer (kind, tenant_id) values ('company', %s) returning id", (tid,)).fetchone()[0]
        c.execute("insert into billing_subscription (tenant_id, payer_id, status, read_at) values (%s,%s,'active',now())", (tid, p))
        ok("billing", "active: runs", billing.standing(c, tid)["runs"])
        c.execute("update billing_subscription set status='past_due', first_failed_at=%s where tenant_id=%s", (ago(grace - 1), tid))
        ok("billing", "a failed payment inside the days of grace: still runs", billing.standing(c, tid)["runs"])
        c.execute("update billing_subscription set first_failed_at=%s where tenant_id=%s", (ago(grace + 1), tid))
        s = billing.standing(c, tid)
        ok("billing", "past the days of grace: stopped, with the reason", not s["runs"] and "payment failed" in s["why"], s)
        try:
            billing.gate(c, tid); stopped = False
        except billing.Stopped:
            stopped = True
        ok("billing", "the gate the job runner asks refuses it", stopped)
        c.execute("update billing_subscription set read_at=%s where tenant_id=%s", (ago(stale + 1), tid))
        s = billing.standing(c, tid)
        ok("billing", "but a stale copy of the subscription never cuts a company off", s["runs"] and s["stale"], s)
        use = s["use"]
        c.execute("update entitlement set lines=%s where tenant_id=%s", (use["lines"], tid))
        c.execute("savepoint lim")
        try:
            c.execute("update tracker_state set config = jsonb_set(config, '{families}', coalesce(config->'families', '[]'::jsonb) || '[\"selftest_extra_line\"]'::jsonb) where tenant_id=%s", (tid,)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        c.execute("rollback to savepoint lim")
        ok("billing", "a line more than the plan holds is refused in plain words", "Your plan holds" in err, err)
        admin = user_id(c, PEOPLE["admin"])
        c.execute("select set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)", (json.dumps({"sub": str(admin), "role": "authenticated"}), str(admin)))
        c.execute("set local role authenticated")
        mine = c.execute("select my_billing(%s)", (tid,)).fetchone()[0]
        ok("billing", "the company's own view never carries a cost figure", mine.get("payer") and not any(k in json.dumps(mine) for k in ("month_cost", "ceiling", "cost_level")), mine)
        c.execute("savepoint who")
        try:
            c.execute("update tenant set billed_to='nobody' where id=%s", (tid,)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        c.execute("rollback to savepoint who")
        ok("billing", "a company admin cannot change who is billed", "set by VeroContext" in err, err)
        try:
            c.execute("select billing_overview()"); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        ok("billing", "the operator's billing view refuses anyone who is not an operator", "operators only" in err, err)
    finally:
        c.rollback(); c.close()
    c = db.connect()
    try:
        s = billing.standing(c, tid)
        ok("billing", "and all of that was rolled back: the test company is as it was", s["billed_to"] == "nobody" and s["runs"], s)
    finally:
        c.close()


def signed_in(c, tid, ok):
'''
def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written: %r" % (name, s.count(a), a[:70]))
    return s.replace(a, b)
st = once(st, "def signed_in(c, tid, ok):\n", GROUP, "selftest group")
st = once(st, '''    try:                                                    # the loop a client lives in:''', '''    try:
        billing_checks(ctx.tid, ok)
    except Exception as e:
        ok("billing", "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    try:                                                    # the loop a client lives in:''', "selftest call")
st = once(st, '''for extra in ("#/help", "#/people", "#/settings"):''', '''for extra in ("#/help", "#/people", "#/settings", "#/billing"):''', "selftest screens")
tb = once(tb, '''    ov, err = as_person(c.execute("select user_id from platform_admin limit 1").fetchone()[0], "select billing_overview()")''',
          '''    c.execute("insert into platform_admin (user_id) values (%s) on conflict do nothing", (ADMIN,))     # the test admin, an operator only inside this transaction: as_person rolls it back
    ov, err = as_person(ADMIN, "select billing_overview()")''', "test_billing operator")
(T / "selftest.py").write_text(st); (T / "test_billing.py").write_text(tb)
print("applied")
