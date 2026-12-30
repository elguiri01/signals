#!/usr/bin/env python3
"""test_billing.py -- the limits set by plan and by payment, tested on the test company with records set by hand.
No Stripe. Jobs are of kind test.*, which the real worker never touches. Everything set here is put back at the end.
"""
import json, sys, pathlib, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, jobs, billing

c = db.connect()
results = []
T = c.execute("select id from tenant where slug='vc-test'").fetchone()[0]
ADMIN = c.execute("select user_id from member where tenant_id=%s and is_admin limit 1", (T,)).fetchone()[0]
AGENT = c.execute("select a.user_id from agency_member a join tenant t on t.agency_id=a.agency_id where t.id=%s limit 1", (T,)).fetchone()[0]
before_ent = c.execute("select markets, lines, product_pages, questions_week, deep_lines, deep_answers_month, cost_ceiling_usd, source, note from entitlement where tenant_id=%s", (T,)).fetchone()
before_cfg = c.execute("select config from tracker_state where tenant_id=%s", (T,)).fetchone()[0]
paged, told = [], []
jobs.tell_operator = lambda c_, j: paged.append(j)
billing.tell = lambda m: told.append(m)


def check(name, ok, detail=""):
    results.append(bool(ok)); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)[:300]) if detail and not ok else ""))


def paid(ctx):
    ctx.check_cap(0.01); ctx.spend("test", 0.01, "one paid call")
    return 1, "ran and paid", []
jobs.HANDLERS["test.paid"] = paid


def sub(status=None, who="company", **kw):
    """Set the test company's billing by hand. status None: billed, with no subscription at all."""
    c.execute("delete from billing_subscription where tenant_id=%s", (T,)); c.execute("delete from billing_payer where tenant_id=%s", (T,))
    c.execute("update tenant set billed_to=%s where id=%s", (who, T))
    if status and who != "nobody":
        p = c.execute("insert into billing_payer (kind, tenant_id) values ('company', %s) returning id", (T,)).fetchone()[0]
        kw.setdefault("read_at", dt.datetime.now(dt.timezone.utc))
        c.execute("insert into billing_subscription (tenant_id, payer_id, status, items, read_at, first_failed_at, cancel_at) values (%s,%s,%s,%s,%s,%s,%s)",
                  (T, p, status, json.dumps(kw.get("items", {})), kw["read_at"], kw.get("first_failed_at"), kw.get("cancel_at")))
    c.commit()


def run():
    j = jobs.enqueue(c, T, "test.paid", max_attempts=3); c.commit()
    got = jobs.claim(c, test=True)
    st = jobs.run_job(c, got) if got and got["id"] == j else "not claimed"
    r = c.execute("select state, attempts, error, (select coalesce(sum(usd),0) from spend where job_id=%s) from job where id=%s", (j, j)).fetchone()
    return st, r, j


def as_person(u, sql, args=()):
    try:
        c.execute("select set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)", (json.dumps({"sub": str(u), "role": "authenticated"}), str(u)))
        c.execute("set local role authenticated")                         # with a signed-in person's rights, not the worker's
        return c.execute(sql, args).fetchone()[0], None
    except Exception as e:
        return None, str(e).splitlines()[0]
    finally:
        c.rollback()


ago = lambda d: dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=d)
try:
    c.execute("delete from spend where step like 'test.%'"); c.execute("delete from job where kind like 'test.%'"); c.execute("delete from billing_notice where tenant_id=%s", (T,)); c.commit()
    grace, stale = c.execute("select grace_days, stale_days from billing_settings").fetchone()

    print("payment status")
    sub(who="nobody"); st, r, _ = run()
    check("a company billed to nobody runs a paid job exactly as before", st == "done" and float(r[3]) == 0.01, (st, r))
    sub(None); st, r, j = run()
    check("billed, first payment not completed: refused, nothing spent, not retried, says why", st == "failed" and r[1] == 1 and float(r[3]) == 0 and "first payment" in r[2], (st, r))
    check("a job stopped for payment does not page the operator", j not in paged, paged)
    sub("incomplete"); st, r, _ = run()
    check("first payment still incomplete: refused", st == "failed" and float(r[3]) == 0, (st, r))
    sub("active"); st, r, _ = run()
    check("active: runs", st == "done" and float(r[3]) == 0.01, (st, r))
    s = billing.standing(c, T)
    check("active: upgrades allowed, not stale", s["upgrades"] and not s["stale"] and s["state"] == "active", s)
    sub("active", read_at=ago(stale + 3)); st, r, _ = run(); s = billing.standing(c, T)
    check("active but our copy is stale: still runs, and is flagged stale", st == "done" and s["stale"], (st, s))
    sub("active", cancel_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=9)); st, r, _ = run(); s = billing.standing(c, T)
    check("active, set to end on a date: runs until then, no upgrades", st == "done" and s["state"] == "ending" and not s["upgrades"], (st, s))
    sub("active", cancel_at=ago(1)); st, r, _ = run()
    check("the end date has passed: refused", st == "failed" and "ended" in r[2], (st, r))
    sub("past_due", first_failed_at=ago(grace - 2)); st, r, _ = run(); s = billing.standing(c, T)
    check("payment failed %d days ago, inside the %d days of grace: runs, no upgrades" % (grace - 2, grace), st == "done" and s["state"] == "retrying" and not s["upgrades"] and s["grace_until"], (st, s))
    sub("past_due", first_failed_at=ago(grace + 2)); st, r, j = run()
    check("payment failed %d days ago, past the grace: refused, nothing spent" % (grace + 2), st == "failed" and float(r[3]) == 0 and "payment failed" in r[2], (st, r))
    sub("past_due", first_failed_at=ago(grace + 2), read_at=ago(stale + 1)); st, r, _ = run()
    check("past the grace but our copy is stale: NOT cut off", st == "done", (st, r))
    sub("active", cancel_at=ago(1), read_at=ago(stale + 1)); st, r, _ = run()
    check("end date passed but our copy is stale: NOT cut off", st == "done", (st, r))
    for status in ("unpaid", "canceled", "incomplete_expired"):
        sub(status); st, r, _ = run()
        check("%s: refused, nothing spent" % status, st == "failed" and float(r[3]) == 0 and r[1] == 1, (st, r))
    c.execute("update billing_settings set grace_days=30"); c.commit()
    sub("past_due", first_failed_at=ago(grace + 2)); st, r, _ = run()
    check("the days of grace are a setting: raised to 30, the same company runs", st == "done", (st, r))
    c.execute("update billing_settings set grace_days=%s", (grace,)); c.commit()

    print("where work is queued")
    hour = dt.datetime.now(dt.timezone.utc).hour
    sid = c.execute("insert into job_schedule (tenant_id, name, steps, at_hours, enabled, note) values (%s,'billing test', %s, %s, true, 'made by test_billing') returning id",
                    (T, json.dumps([{"kind": "test.paid"}]), [hour])).fetchone()[0]; c.commit()
    sub("unpaid"); jobs.tick(c)
    check("a stopped company's schedule is not queued", c.execute("select count(*) from job where schedule_id=%s", (sid,)).fetchone()[0] == 0)
    import watch
    check("and the watch does not call that quiet schedule a fault", not [f for f in watch.findings(c) if f[0] == T and f[1] == "schedule:billing test"])
    sub("active"); jobs.tick(c)
    check("put right, it is queued at its next time; missed runs are not made up", c.execute("select count(*) from job where schedule_id=%s", (sid,)).fetchone()[0] == 1)
    c.execute("delete from job where schedule_id=%s", (sid,)); c.execute("delete from job_schedule where id=%s", (sid,)); c.commit()

    print("count limits")
    use = billing.standing(c, T)["use"]
    c.execute("update entitlement set lines=%s, product_pages=%s, questions_week=%s where tenant_id=%s", (use["lines"], use["product_pages"], use["questions_week"], T)); c.commit()
    fam = [f for f in before_cfg.get("families", [])]
    try:
        c.execute("update tracker_state set config=%s where tenant_id=%s", (json.dumps({**before_cfg, "families": fam + ["one_more_line"]}), T)); err = ""
    except Exception as e:
        err = str(e).splitlines()[0]
    c.rollback()
    check("one line more than the plan holds is refused, in plain words", "Your plan holds" in err and "lines" in err, err)
    try:
        c.execute("update tracker_state set config=%s where tenant_id=%s", (json.dumps({**before_cfg, "open_months": 11}), T)); err = ""
    except Exception as e:
        err = str(e).splitlines()[0]
    c.rollback()
    check("a change that adds no line still goes through at the limit", err == "", err)
    pg = c.execute("select id from article where tenant_id=%s and slug like 'ctx-product-%%' and approved_version is null limit 1", (T,)).fetchone()
    if pg:
        try:
            c.execute("update article set approved_version=version where id=%s", (pg[0],)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        c.rollback()
        check("one product page more than the plan holds cannot be approved", "approved product pages" in err, err)
    else:
        check("there is an unapproved product page to test with", False)
    co = c.execute("select max(cohort) from answer_question where tenant_id=%s", (T,)).fetchone()[0]
    try:
        c.execute("insert into answer_question (tenant_id, cohort, kind, question) values (%s,%s,'category','test_billing: one question too many')", (T, co)); err = ""
    except Exception as e:
        err = str(e).splitlines()[0]
    c.rollback()
    check("one question more than the plan tracks is refused", "questions a week" in err, err)
    c.execute("update entitlement set lines=1, product_pages=0, questions_week=1 where tenant_id=%s", (T,)); c.commit()
    n0 = (c.execute("select count(*) from article where tenant_id=%s", (T,)).fetchone()[0], c.execute("select count(*) from answer_question where tenant_id=%s", (T,)).fetchone()[0])
    try:
        c.execute("update tracker_state set config=%s where tenant_id=%s", (json.dumps({**before_cfg, "open_months": 11}), T)); err = ""
    except Exception as e:
        err = str(e).splitlines()[0]
    c.rollback()
    n1 = (c.execute("select count(*) from article where tenant_id=%s", (T,)).fetchone()[0], c.execute("select count(*) from answer_question where tenant_id=%s", (T,)).fetchone()[0])
    check("holding more than it now pays for: nothing is deleted and ordinary changes still save", err == "" and n0 == n1, (err, n0, n1))
    e = c.execute("select (entitlement_for_items(%s)).*", (json.dumps({"vc_market": 1, "vc_deep_line": 1, "vc_deep_line_3": 1}),)).fetchone()
    check("items to entitlements: a market, a deep line and a pack of three give 2 markets, 4 deep lines, ceiling $360", e[1] == 2 and e[5] == 4 and float(e[7]) == 360.0 and e[2] == 12 and e[3] == 150 and e[4] == 75, e)

    print("the cost ceiling")
    sub("active"); c.execute("update entitlement set lines=null, product_pages=null, questions_week=null, cost_ceiling_usd=0.01 where tenant_id=%s", (T,)); c.commit()
    st, r, _ = run(); s = billing.standing(c, T)
    check("past its cost ceiling a company keeps running", st == "done" and s["cost_level"] == "over", (st, s.get("cost_level"), s.get("month_cost")))
    c.execute("insert into platform_admin (user_id) values (%s) on conflict do nothing", (ADMIN,))     # the test admin, an operator only inside this transaction: as_person rolls it back
    ov, err = as_person(ADMIN, "select billing_overview()")
    row = next((x for x in (ov or {}).get("companies", []) if x["slug"] == "vc-test"), {})
    check("the operator's view shows it past the ceiling, with the cost and the steps that spent most", row.get("cost_level") == "over" and row.get("month_cost") is not None and isinstance(row.get("top_steps"), list), err or row)
    billing.costs(c); n1 = len([m for m in told if "Testwell" in m]); billing.costs(c); n2 = len([m for m in told if "Testwell" in m])
    check("the operator is told once, not every hour", n1 == 1 and n2 == 1, told)

    print("who may see and change what")
    sub("active", items={"vc_deep_line": 1}); c.execute("select apply_entitlement(%s)", (T,)); c.commit()
    mine, err = as_person(ADMIN, "select my_billing(%s)", (T,))
    check("the company admin of a company that pays sees its plan, limits and use", mine and mine.get("payer") and mine["limits"]["deep_lines"] == 1 and mine["limits"]["lines"] == 12, err or mine)
    check("and never a cost figure", mine is not None and not any(k in json.dumps(mine) for k in ("month_cost", "ceiling", "cost_level")), mine)
    other, err = as_person(AGENT, "select my_billing(%s)", (T,))
    check("an agency person does not see the billing of a company that pays for itself", other is not None and not other.get("payer") and "items" not in other, err or other)
    sub("active", who="agency"); mine, err = as_person(ADMIN, "select my_billing(%s)", (T,))
    check("billed through its agency, the company sees only that it is", mine is not None and mine.get("billed_to") == "agency" and not mine.get("payer") and "limits" not in mine, err or mine)
    _x, err = as_person(ADMIN, "update tenant set billed_to='nobody' where id=%s returning 1", (T,))
    check("a company admin cannot set who is billed", err and "set by VeroContext" in err, (_x, err))
    _x, err = as_person(ADMIN, "select billing_overview()")
    check("the operator's view is for operators only", err and "operators only" in err, (_x, err))
    _x, err = as_person(ADMIN, "select company_standing(%s)", (T,))
    check("and nobody signed in can read a standing, which holds the cost", bool(err) or _x is None, (_x, err))

    print("the line picker")
    sub(who="nobody"); c.execute("update entitlement set deep_lines=1, deep_answers_month=800, lines=null, product_pages=null, questions_week=null where tenant_id=%s", (T,)); c.commit()
    USER = c.execute("select user_id from member where tenant_id=%s and not is_admin limit 1", (T,)).fetchone()[0]

    def acting(u):
        c.execute("select set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)", (json.dumps({"sub": str(u), "role": "authenticated"}), str(u))); c.execute("set local role authenticated")

    def tick(line, on):
        c.execute("savepoint t")
        try:
            return c.execute("select set_deep_line(%s,%s,%s)", (T, line, on)).fetchone()[0], ""
        except Exception as e:
            c.execute("rollback to savepoint t"); return None, str(e).splitlines()[0]
    try:
        acting(ADMIN)
        pk = c.execute("select line_picker(%s)", (T,)).fetchone()[0]
        check("the picker lists the company's own lines, and not 'other' or 'none'", [l["key"] for l in pk["lines"]] == [f for f in before_cfg["families"] if f not in ("other", "none")] and pk["limit"] == 1 and pk["used"] == 0 and pk["may"], pk)
        check("and carries no cost figure of ours", not any(k in json.dumps(pk) for k in ("month_cost", "ceiling", "cost_level")))
        one, two = pk["lines"][0]["key"], pk["lines"][1]["key"]
        d, err = tick(one, True)
        check("an admin ticks a line and it starts today", d and d["used"] == 1 and d["lines"][0]["deep"] and d["lines"][0]["starts_on"] == str(dt.date.today()), err or d)
        d, err = tick(two, True)
        check("one more than the plan holds is refused in plain words", d is None and "Your plan follows 1 product line in depth" in err, err or d)
        d, err = tick("other", True)
        check("something that is not a line cannot be ticked", d is None and "not one of this company's product lines" in err, err)
        d, err = tick(one, False)
        check("unticking stops the line", d and d["used"] == 0 and d["lines"][0]["was"], err or d)
        d, err = tick(two, True)
        nxt = (dt.date.today().replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        check("a line ticked in its place starts at the next monthly run", d and d["used"] == 1 and d["lines"][1]["starts_on"] == str(nxt), err or d)
        c.execute("reset role")
        check("and the stopped line's record is kept", c.execute("select count(*) from deep_line where tenant_id=%s and line=%s and stopped_at is not null", (T, one)).fetchone()[0] == 1)
        acting(USER)
        d, err = tick(one, True)
        check("a user who is not an admin can look but not tick", d is None and "only an admin" in err and c.execute("select (line_picker(%s)->>'may')::boolean", (T,)).fetchone()[0] is False, err)
        c.execute("savepoint u")
        try:
            c.execute("select billing_upgrade_begin(%s,'deep_lines',1)", (T,)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]; c.execute("rollback to savepoint u")
        check("nor start an upgrade", "not yours to change" in err, err)
    finally:
        c.rollback()
    for label, kw in (("a failed payment is being retried", dict(status="past_due", first_failed_at=ago(1))), ("the subscription is set to end", dict(status="active", cancel_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=5)))):
        sub(kw.pop("status"), **kw)
        _x, err = as_person(ADMIN, "select billing_upgrade_begin(%s,'deep_lines',1)", (T,))
        check("the plan cannot be added to while " + label, err and "cannot be added to just now" in err, (_x, err))
    sub("active")
    _x, err = as_person(ADMIN, "select billing_upgrade_begin(%s,'deep_lines',1)", (T,))
    check("an active, paid-up plan can be", _x is not None and not err, err)
    c.execute("update entitlement set deep_lines=0 where tenant_id=%s", (T,)); c.commit()
    _x, err = as_person(ADMIN, "select billing_upgrade_begin(%s,'deep_lines',3)", (T,))
    check("more product lines than the company has left to cover cannot go in the cart", err and err.startswith("too many: 2 of your product lines"), (_x, err))
    try:
        c.execute("update tracker_state set config = jsonb_set(config, '{families}', '[\"a\",\"b\",\"c\",\"d\",\"e\",\"f\",\"other\"]'::jsonb) where tenant_id=%s", (T,))
        acting(ADMIN)
        op = c.execute("select billing_upgrade_begin(%s,'deep_lines',5)", (T,)).fetchone()[0]; mine_ = c.execute("select billing_upgrade_mine(%s)", (op,)).fetchone()[0]
        check("a cart of five is one pack of three and two singles", mine_["packs"] == 1 and mine_["singles"] == 2 and mine_["add"] == 5, mine_)
        c.execute("reset role"); c.execute("update billing_operation set state='done', detail = detail || jsonb_build_object('confirmed_at', now()) where id=%s", (op,)); acting(ADMIN)
        c.execute("savepoint g")
        try:
            c.execute("select billing_upgrade_begin(%s,'deep_lines',1)", (T,)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]; c.execute("rollback to savepoint g")
        check("after a purchase, another cannot be started for two minutes", "bought a moment ago" in err, err)
    finally:
        c.rollback()
    check("no deep line outlived the test", c.execute("select count(*) from deep_line where tenant_id=%s", (T,)).fetchone()[0] == 0)

    print("the catalogue and the nightly re-read, with a stand-in for Stripe")
    import stripe_api
    real_call, S = stripe_api.call, {"prices": [], "posts": [], "confs": [], "acct": stripe_api.SANDBOX_ACCOUNT, "sub": None, "up": True}

    def stand_in(method, path, data=None, idem=None, which="key"):
        if method == "POST":
            S["posts"].append((path, idem))
        if path == "/v1/account":
            return True, {"id": S["acct"]}
        if path == "/v1/prices" and method == "GET":
            return True, {"data": list(S["prices"])}
        if path == "/v1/products":
            return True, {"id": "prod_%d" % len(S["posts"])}
        if path == "/v1/prices":
            S["prices"].append({"id": "price_%d" % len(S["prices"]), "lookup_key": data["lookup_key"], "unit_amount": data["unit_amount"], "currency": "usd", "recurring": data.get("recurring")}); return True, S["prices"][-1]
        if path == "/v1/billing_portal/configurations":
            if method == "POST":
                S["confs"].append({"id": "bpc_standin", "active": True, "metadata": data["metadata"], "features": data["features"]})
            return True, ({"data": list(S["confs"])} if method == "GET" else S["confs"][-1])
        if path.startswith("/v1/subscriptions/"):
            return (True, S["sub"]) if S["up"] else (False, {"error": {"message": "down"}})
        return False, {"error": {"message": "the stand-in does not know " + path}}
    stripe_api.call = stand_in
    portal_before = c.execute("select portal_configuration from billing_settings").fetchone()[0]
    try:
        billing.catalogue(c, False)
        check("the catalogue without --confirm makes nothing", not S["posts"], S["posts"])
        out = billing.catalogue(c, True)
        check("with --confirm it makes five products, five prices and one portal configuration", len(S["posts"]) == 11 and len(S["prices"]) == 5 and len(S["confs"]) == 1, S["posts"])
        got = {p["lookup_key"]: (p["unit_amount"], bool(p["recurring"])) for p in S["prices"]}
        check("at the agreed prices: $197, $79, $199 and $149 a month, and $297 once", got == {"vc_company_monthly": (19700, True), "vc_setup": (29700, False), "vc_deep_line": (7900, True), "vc_deep_line_3": (19900, True), "vc_market": (14900, True)}, got)
        f = S["confs"][0]["features"]
        check("the portal allows a card change, invoices and cancelling at the end of the period, and no plan changes", f["subscription_cancel"]["mode"] == "at_period_end" and f["subscription_update"]["enabled"] is False and f["payment_method_update"]["enabled"] and f["invoice_history"]["enabled"], f)
        check("every call that makes something carries its own stable key", len({k for _p, k in S["posts"]}) == 11 and all(k for _p, k in S["posts"]))
        n = len(S["posts"]); billing.catalogue(c, True)
        check("run a second time it makes nothing", len(S["posts"]) == n, S["posts"][n:])
        S["prices"][0]["unit_amount"] = 100
        out = billing.catalogue(c, True)
        check("a price that differs from the brief is reported and left alone", len(S["posts"]) == n and any("DIFFERENT" in l for l in out), out)
        S["acct"] = "acct_somewhere_else"
        try:
            billing.catalogue(c, True); stopped = False
        except SystemExit as e:
            stopped = "not the sandbox" in str(e)
        check("a key for any account but the sandbox stops it before anything is made", stopped and len(S["posts"]) == n)
        sub("past_due", first_failed_at=ago(grace + 3), read_at=ago(stale + 5))
        c.execute("update billing_subscription set stripe_subscription_id='sub_standin' where tenant_id=%s", (T,)); c.execute("update billing_payer set stripe_customer_id='cus_standin' where tenant_id=%s", (T,)); c.commit()
        S["sub"] = {"id": "sub_standin", "status": "active", "livemode": False, "customer": "cus_standin", "metadata": {}, "items": {"data": [{"quantity": 1, "current_period_end": 1900000000, "price": {"lookup_key": "vc_company_monthly"}}]}}
        mine = lambda ps: [x for x in ps if x.startswith("Testwell")]          # another company may hold a real sandbox subscription, which the stand-in does not know
        S["up"] = False; n_, summary, probs = billing.reread(c); s = billing.standing(c, T)
        check("a nightly re-read that cannot reach Stripe changes nothing, says so, and the company keeps running", n_ == 0 and mine(probs) and s["runs"] and s["stale"] and s["status"] == "past_due", (summary, probs, s))
        S["up"] = True; n_, summary, probs = billing.reread(c); s = billing.standing(c, T)
        check("a missed webhook is put right by the nightly re-read", n_ == 1 and not mine(probs) and s["status"] == "active" and not s["stale"] and s["state"] == "active", (summary, probs, s))
        S["sub"] = dict(S["sub"], livemode=True)
        n_, summary, probs = billing.reread(c)
        check("a live subscription is refused: sandbox only", n_ == 0 and mine(probs) and "sandbox only" in mine(probs)[0], probs)

        def no_key(*a, **k):
            raise stripe_api.NotSet("no key")
        stripe_api.call = no_key
        n_, summary, probs = billing.reread(c)
        check("with no key placed the re-read says so and stops nothing", n_ == 0 and "no Stripe key" in summary and billing.standing(c, T)["runs"], summary)
    finally:
        stripe_api.call = real_call
        c.rollback(); c.execute("update billing_settings set portal_configuration=%s", (portal_before,)); c.commit()
finally:
    c.rollback()
    c.execute("delete from billing_subscription where tenant_id=%s", (T,)); c.execute("delete from billing_payer where tenant_id=%s", (T,))
    c.execute("update tenant set billed_to='nobody' where id=%s", (T,))
    c.execute("update entitlement set markets=%s, lines=%s, product_pages=%s, questions_week=%s, deep_lines=%s, deep_answers_month=%s, cost_ceiling_usd=%s, source=%s, note=%s where tenant_id=%s", before_ent + (T,))
    c.execute("update billing_settings set grace_days=7 where grace_days=30")
    c.execute("delete from job_schedule where tenant_id=%s and name='billing test'", (T,))
    c.execute("delete from spend where step like 'test.%'"); c.execute("delete from job where kind like 'test.%'"); c.execute("delete from billing_notice where tenant_id=%s", (T,)); c.commit()
    left = billing.standing(c, T)
    print("put back: billed to %s, %s" % (left["billed_to"], "runs" if left["runs"] else "STOPPED"))
print("TEST SUMMARY: %d of %d passed; everything set by hand was put back" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
