#!/usr/bin/env python3
"""test_signup.py -- the record of people, acceptance, and the early-access emails. No email is sent: the mail
service is stood in for. Every row and setting made here lives in one transaction that is rolled back, so the
switches are never on outside this process and nothing is kept."""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, signup
_w = db.connect(); WORDING = _w.execute("select version from consent_wording where form='signup' and current").fetchone()[0]; _w.close()   # the form's current wording, whatever its version

c = db.connect(); results = []; signup.done = lambda c_: None
sent = []


class R:
    status_code = 202


def send(msg):
    sent.append(msg); return R()


def check(name, ok, detail=""):
    results.append(bool(ok)); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)[:300]) if detail and not ok else ""))


def submit(**p):
    p.setdefault("form", "early_access"); p.setdefault("wording", "ea-1")
    return c.execute("select signup_submit(%s)", (json.dumps(p),)).fetchone()[0]


def run():
    del sent[:]
    n, notes = signup.run(c, send=send, bounces=lambda: BOUNCED)
    return n, notes


BOUNCED = []
if "--with" in sys.argv:                                       # a migration not yet live: run it inside this transaction, so it is tested before it is pushed
    c.execute(open(sys.argv[sys.argv.index("--with") + 1]).read()); print("(testing with a migration that is not live yet)")
A, B, U, X, T = ["check-%s@verocontext.com" % x for x in "abux"] + ["someone@company.test"]
try:
    start = c.execute("select early_access_sequence, signup_open, signup_paid_open from signup_settings").fetchone()
    check("every switch is off as shipped", start == (False, False, False), start)
    print("accepting the terms")
    r = submit(email=A, accept=True)
    check("with no published terms, nobody can be recorded", r == {"ok": False, "why": "terms_not_published"}, r)
    c.execute("update signup_settings set terms_version='t-test', privacy_version='p-test'")
    r = submit(email=A)
    check("a submission without the acceptance box is refused", r["why"] == "accept_needed" and not c.execute("select 1 from signup_person where email=%s", (A,)).fetchone(), r)
    r = submit(email=A, accept=True, wording="ea-0")
    check("a form showing old wording is refused", r["why"] == "stale_form", r)
    r = submit(email="not an address", accept=True)
    check("a thing that is not an address is refused", r["why"] == "email", r)
    r = submit(email=A.upper(), accept=True, network="n1")
    row = c.execute("select wording_version, terms_version, privacy_version, accepted_at is not null, sequence, confirmed_at, news from signup_person where email=%s", (A,)).fetchone()
    check("with it, the person is recorded with the version of the wording and of the terms", r["ok"] and r["new"] and row == ("ea-1", "t-test", "p-test", True, True, None, False), (r, row))
    kept = c.execute("select form, wording_version, accepted, news, network from signup_consent where person_id=%s", (r["person"],)).fetchall()
    check("what they saw and ticked is kept as its own line", kept == [("early_access", "ea-1", True, False, "n1")], kept)
    submit(email=A, accept=True, network="n1"); submit(email=A, accept=True, network="n1")
    r = submit(email=A, accept=True, network="n2")
    check("a fourth submission from one address in a day is refused", r["why"] == "too_many", r)
    c.execute("update signup_settings set limit_per_network_day=2")
    r = submit(email=B, accept=True, network="n1")
    check("and so is one more from a network over its limit", r["why"] == "too_many", r)
    c.execute("update signup_settings set limit_per_network_day=10")
    for e in (B, U, X, T):
        submit(email=e, accept=True)
    c.execute("insert into signup_person (email, source, before_terms) values ('check-old@verocontext.com', 'early_access', true)")

    print("what is sent, and to whom")
    for st in signup.STEPS:
        c.execute("insert into email_copy (step, version, subject, body) values (%s, 9001, %s, %s)", (st, "Test " + st, "Body of " + st + "."))
    c.execute("update signup_settings set from_email='hello@verocontext.com', reply_to='replies@verocontext.com'")
    n, notes = run()
    check("with the sequence switched off, nothing is sent", n == 0 and not sent and "switched off" in notes[0], (n, notes))
    c.execute("update signup_settings set early_access_sequence=true")
    n, notes = run()
    check("with the switch on but no email approved, nothing is sent", n == 0 and not sent, (n, len(sent)))
    c.execute("update email_copy set approved_at=now(), approved_by='test' where version=9001")
    c.execute("update signup_settings set reply_to=null"); n, _ = run()
    check("with no reply address set, nothing is sent", n == 0 and not sent, n)
    c.execute("update signup_settings set reply_to='replies@verocontext.com'")
    c.execute("update signup_person set unsubscribed_at=now() where email=%s", (U,))
    BOUNCED.append(X)
    n, notes = run()
    to = sorted(m["personalizations"][0]["to"][0]["email"] for m in sent)
    check("the first email goes to each new person: not the unsubscribed one, the bounced one, or the one from before the terms", to == [A, B], (to, notes))
    check("an address the mail service reports as bounced is marked and left alone", c.execute("select bounced_at is not null from signup_person where email=%s", (X,)).fetchone()[0])
    check("a test address is never handed to the mail service", c.execute("select state, detail from signup_send s join signup_person p on p.id=s.person_id where p.email=%s", (T,)).fetchone()[0] == "refused")
    m = sent[0]; text = m["content"][0]["value"]
    tok = c.execute("select confirm_token, unsub_token from signup_person where email=%s", (m["personalizations"][0]["to"][0]["email"],)).fetchone()
    check("it carries the confirm link, the unsubscribe link, the one-click headers and the company footer",
          "/confirm/" + tok[0] in text and "/unsubscribe/" + tok[1] in text and m["headers"]["List-Unsubscribe"] == "<https://app.verocontext.com/unsubscribe/%s>" % tok[1]
          and m["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click" and "NI637079" in text and "22 Great Victoria Street" in text and m["reply_to"]["email"] == "replies@verocontext.com", text[-400:])
    n, _ = run()
    check("nobody is sent the same email twice", n == 0 and not sent, n)
    c.execute("update signup_person set accepted_at = now() - interval '4 days' where email in (%s,%s,%s)", (A, B, U))
    n, _ = run()
    check("an unconfirmed address gets the first email only, however long it waits", n == 0 and not sent, [m["subject"] for m in sent])
    ok = c.execute("select signup_confirm(%s), signup_confirm('nonsense')", (c.execute("select confirm_token from signup_person where email=%s", (A,)).fetchone()[0],)).fetchone()
    check("the confirm link confirms its own address and nothing else", ok == (True, False) and c.execute("select count(*) from signup_person where confirmed_at is not null").fetchone()[0] == 1, ok)
    n, _ = run()
    check("a confirmed address gets the second email after three days", [(m["personalizations"][0]["to"][0]["email"], m["subject"]) for m in sent] == [(A, "Test problem")], [m["subject"] for m in sent])
    c.execute("update signup_person set accepted_at = now() - interval '8 days' where email=%s", (A,)); n, _ = run()
    check("the third does not follow on the same day as the second", n == 0, n)
    c.execute("update signup_send set at = now() - interval '2 days' where step='problem'"); n, _ = run()
    check("and comes after seven days", [m["subject"] for m in sent] == ["Test offer"], [m["subject"] for m in sent])
    c.execute("update signup_person set confirmed_at=now(), accepted_at = now() - interval '9 days' where email=%s", (U,)); n, _ = run()
    check("an unsubscribed address gets nothing, from any step, even confirmed and long due", n == 0 and not sent, n)
    ok = c.execute("select signup_unsubscribe(%s)", (c.execute("select unsub_token from signup_person where email=%s", (B,)).fetchone()[0],)).fetchone()[0]
    c.execute("update signup_person set confirmed_at=now(), accepted_at = now() - interval '9 days' where email=%s", (B,)); n, _ = run()
    check("the unsubscribe link stops everything for its own address", ok and n == 0 and not sent, (ok, n))
    c.execute("insert into email_copy (step, version, subject, body) values ('problem', 9002, 'Changed', 'Changed body.')")
    c.execute("update signup_person set unsubscribed_at=null where email=%s", (B,)); n, _ = run()
    check("a changed email that has not been approved is not sent: the approved one still is", [m["subject"] for m in sent] == ["Test problem"], [m["subject"] for m in sent])

    print("who can read it")
    for role in ("authenticated", "anon"):
        c.execute("savepoint r"); c.execute("set local role " + role)
        try:
            c.execute("select count(*) from signup_person"); seen = True
        except Exception:
            seen = False
        c.execute("rollback to savepoint r")
        try:
            c.execute("savepoint r2"); c.execute("set local role " + role); c.execute("select signup_submit('{}'::jsonb)"); can = True
        except Exception:
            can = False
        c.execute("rollback to savepoint r2")
        check("a browser signed in as %s can neither read the record of people nor write to it" % role, not seen and not can, (seen, can))
    u = c.execute("select user_id from member m join tenant t on t.id=m.tenant_id where t.slug='vc-test' and m.is_admin limit 1").fetchone()[0]
    c.execute("savepoint r3"); c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(u), "role": "authenticated"}),)); c.execute("set local role authenticated")
    try:
        c.execute("select signup_counts()"); can = True
    except Exception as e:
        can = "operators only" not in str(e)
    c.execute("rollback to savepoint r3")
    check("the counts are for operators only", can is False, can)

    if c.execute("select to_regproc('signup_paid') is not null").fetchone()[0]:
        import time
        print("the sign-up page")
        c.execute("delete from signup_attempt")
        su = lambda **p: submit(**dict({"form": "signup", "wording": WORDING, "accept": True, "name": "Pat Example", "company": "Example Fittings", "website": "https://www.example-fittings.com/about"}, **p))
        F, P, G = "pat@example-fittings.com", "pat@agency-elsewhere.com", "pat@gmail.com"
        check("with both switches off, the free choice is refused", su(email=F, choice="free", check_only=True).get("why") == "closed")
        check("and so is the paid choice", su(email=P, choice="paid", check_only=True).get("why") == "closed")
        c.execute("update signup_settings set test_addresses=%s", ([F, P, G, "sam@example-fittings.com"],))
        r = su(email=F, choice="free", check_only=True)
        check("a named test address gets through while sign-up is closed", r.get("ok") and r.get("host") == "example-fittings.com", r)
        check("nothing is recorded until the website has been looked at", su(email=F, choice="free").get("why") == "site_down" and not c.execute("select 1 from signup_person where email=%s", (F,)).fetchone())
        r = su(email=G, choice="free", check_only=True)
        check("an email whose domain differs from the website's is refused for the free check", r.get("why") == "domain", r)
        r = su(email=G, choice="paid", check_only=True)
        check("and accepted for the paid plan", r.get("ok") is True, r)
        c.execute("insert into signup_exception (email, host, allowed_by) values (%s, 'example-fittings.com', 'test')", (G,))
        check("the operator can allow one address for one website by hand", su(email=G, choice="free", check_only=True).get("ok") is True)
        check("a subdomain either way counts as the same organisation", c.execute("select same_domain('a@mail.acme.co.uk','acme.co.uk'), same_domain('a@acme.co.uk','shop.acme.co.uk'), same_domain('a@notacme.co.uk','acme.co.uk')").fetchone() == (True, True, False))
        for bad, why in (({"name": ""}, "name"), ({"company": " "}, "company"), ({"website": "localhost"}, "website"), ({"website": "http://10.0.0.1/"}, "website"), ({"choice": "both"}, "choice"), ({"accept": False}, "accept_needed"), ({"wording": "ea-1"}, "stale_form")):
            r = su(**dict({"email": F, "choice": "free", "check_only": True}, **bad))
            if r.get("why") != why:
                check("a submission with %s is refused for that reason" % bad, False, r)
        check("a missing name, company, website, choice, acceptance or current wording is each refused", True)
        c.execute("delete from signup_attempt")
        r = su(email=F, choice="free", site_answers=True)
        row = c.execute("select name, company, website, choice, source, news, sequence, wording_version from signup_person where email=%s", (F,)).fetchone()
        check("the free choice is recorded with what was given; no box is ticked for them", r.get("ok") and row == ("Pat Example", "Example Fittings", "example-fittings.com", "free", "signup", False, False, WORDING), row)
        r = su(email="sam@example-fittings.com", choice="free", site_answers=True, news=True)
        check("the product-news box is recorded only when ticked", c.execute("select news, news_at is not null from signup_person where email='sam@example-fittings.com'").fetchone() == (True, True))
        check("a sign-up page person is not put into the early-access emails", not [d for d in signup.due(c) if d["email"] in (F, "sam@example-fittings.com")])

        print("paying first")
        r = su(email=P, choice="paid", site_answers=True); pid = r["person"]
        op = c.execute("select signup_checkout_begin(%s)", (pid,)).fetchone()[0]
        check("asking twice gives the same Checkout, not a second", c.execute("select signup_checkout_begin(%s)", (pid,)).fetchone()[0] == op)
        c.execute("select signup_checkout_save(%s, 'cus_TESTSIGNUP', 'cs_test_x', 'https://checkout.stripe.com/c/pay/cs_test_x', now() + interval '1 day')", (op,))
        tick = c.execute("select signup_checkout_ticket(%s)", (op,)).fetchone()[0]
        check("the ticket carries the saved Checkout and no company", tick["customer"] == "cus_TESTSIGNUP" and tick["has_company"] is False and tick["session_url"].startswith("https://checkout.stripe.com/"), tick)
        sub = lambda status, cus="cus_TESTSIGNUP": json.dumps({"id": "sub_TESTSIGNUP", "status": status, "customer": cus, "livemode": False, "metadata": {"vc_signup": pid},
                                                              "items": {"data": [{"price": {"lookup_key": "vc_company_monthly"}, "quantity": 1, "current_period_end": int(time.time()) + 30 * 86400}]}})
        n_t = lambda: c.execute("select count(*) from tenant where settings->>'signup' = %s", (pid,)).fetchone()[0]
        spent0 = c.execute("select count(*) from spend").fetchone()[0]; jobs0 = c.execute("select count(*) from job").fetchone()[0]
        check("an abandoned Checkout leaves a record and no company", n_t() == 0 and c.execute("select tenant_id from signup_person where id=%s", (pid,)).fetchone()[0] is None)
        r = c.execute("select signup_paid('evt_t1', 'customer.subscription.created', %s)", (sub("incomplete"),)).fetchone()[0]
        check("before the payment succeeds: no company, no job, nothing spent", r["result"] == "not paid yet" and n_t() == 0 and c.execute("select count(*) from spend").fetchone()[0] == spent0 and c.execute("select count(*) from job").fetchone()[0] == jobs0, r)
        r = c.execute("select signup_paid('evt_t2', 'invoice.paid', %s)", (sub("active", "cus_SOMEONE_ELSE"),)).fetchone()[0]
        check("a payment under a Stripe customer we did not send to Checkout makes nothing", r["result"] == "refused" and n_t() == 0, r)
        r = c.execute("select signup_paid('evt_t3', 'checkout.session.completed', %s)", (sub("active"),)).fetchone()[0]
        t = r.get("tenant")
        got = c.execute("select t.billed_to, t.name, t.own_domain, t.agency_id, (select count(*) from invite i where i.tenant_id=t.id and i.email=%s and i.is_admin), (company_standing(t.id)->>'runs')::boolean, (select status from billing_subscription b where b.tenant_id=t.id) from tenant t where t.id=%s", (P, t)).fetchone()
        check("the payment makes the company: billed to itself, the person invited as its admin, active", r["made"] and r["result"] == "applied" and r["send_link"] and got == ("company", "Example Fittings", "example-fittings.com", None, 1, True, "active"), (r, got))
        r2 = c.execute("select signup_paid('evt_t3', 'checkout.session.completed', %s)", (sub("active"),)).fetchone()[0]
        r3 = c.execute("select signup_paid('evt_t4', 'invoice.paid', %s)", (sub("active"),)).fetchone()[0]
        check("the same event again, and a second event for the same payment: still exactly one company", r2["result"] == "duplicate" and not r2["made"] and r3["result"] == "applied" and not r3["made"] and n_t() == 1 and r3["tenant"] == t, (r2, r3, n_t()))
        c.execute("select signup_link_sent(%s)", (pid,))
        check("the sign-in link is asked for once", c.execute("select signup_paid('evt_t5', 'customer.subscription.updated', %s)", (sub("active"),)).fetchone()[0]["send_link"] is False)
        check("a person who already has their company cannot sign up again", su(email=P, choice="paid", site_answers=True).get("why") == "has_account")
        st = c.execute("select signup_state()").fetchone()[0]
        check("the page is told what is open and the free check's numbers, and nothing about people", st["free_open"] is False and st["paid_open"] is False and st["pages"] == 50 and st["rows"] == 3 and "test_addresses" not in st, st)
finally:
    c.rollback()
left = c.execute("select (select count(*) from signup_person where email like 'check-%%'), (select early_access_sequence from signup_settings), (select terms_version from signup_settings)").fetchone()
check("nothing made here was kept, and the switch is off", left == (0, False, None), left)
print("TEST SUMMARY: %d of %d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
