#!/usr/bin/env python3
"""test_signup.py -- the record of people, acceptance, and the early-access emails. No email is sent: the mail
service is stood in for. Every row and setting made here lives in one transaction that is rolled back, so the
switches are never on outside this process and nothing is kept."""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, signup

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
finally:
    c.rollback()
left = c.execute("select (select count(*) from signup_person where email like 'check-%%'), (select early_access_sequence from signup_settings), (select terms_version from signup_settings)").fetchone()
check("nothing made here was kept, and the switch is off", left == (0, False, None), left)
print("TEST SUMMARY: %d of %d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
