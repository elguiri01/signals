#!/usr/bin/env python3
"""test_quick.py -- the quick first stage and the return link: every rule, on made-up companies in more than one trade.

    python3 tools/test_quick.py            rules (in transactions that are rolled back), the reader against a made-up
                                           website served from this machine, and the worker's routes
Nothing here costs money: the model is stood in for. Nothing is sent: the mail service is stood in for.
"""
import datetime as dt, hashlib, http.server, json, subprocess, sys, threading, uuid
import db, quick, signup

PASS = N = 0
def check(name, ok, detail=None):
    global PASS, N
    N += 1; PASS += bool(ok)
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or detail is None else " | " + str(detail)[:300]))


# ---------------------------------------------------------------- made-up pages, two trades
DRYER = [("https://northflow.example.test/", "Northflow hand dryers", "Northflow makes hand dryers for washrooms in offices, schools and stations. " * 4 + "Northflow was founded in 1998 in Leeds."),
         ("https://northflow.example.test/products/tank-5/", "Tank 5", "The Tank 5 is our steel hand dryer for busy washrooms. " * 3 + "The Tank 5 dries hands in 12 seconds. The Tank 5 has a 7 year warranty."),
         ("https://northflow.example.test/warranty/", "Warranty", "Every dryer is covered from the day it is fitted. " * 3 + "The Tank 5 has a 5 year warranty. Parts are sent within two working days.")]
ENGINEER = [("https://harrowpike.example.test/", "Harrow & Pike structural engineers", "Harrow & Pike are structural engineers for homeowners and small builders. " * 4),
            ("https://harrowpike.example.test/services/survey/", "Pre-purchase structural survey", "A survey before you buy tells you what the building needs. " * 3 + "The pre-purchase structural survey costs from 650 pounds for a house of up to four bedrooms. The report is sent within 5 working days of the visit.")]


def model(answer, confirm=None, calls=None):
    def llm(prompt, system, max_tokens):
        if calls is not None:
            calls.append(system[:20])
        return (json.dumps(confirm) if system is quick.CONFIRM else json.dumps(answer)), 0.001
    return llm


def person(c, email, site, choice="free", news=False):
    return c.execute("""insert into signup_person (email, name, company, website, source, choice, accepted_at, terms_version, privacy_version, wording_version, news)
                        values (%s, 'Test Person', 'Test Co', %s, 'signup', %s, now(), 't', 'p', 'su-1', %s) returning id""", (email, site, choice, news)).fetchone()[0]


def rules():
    c = db.connect(); now = dt.datetime.now(dt.timezone.utc)
    B = lambda p, net="net-a", human=True: c.execute("select quick_begin(%s,%s,%s,%s)", (p, net, now, human)).fetchone()[0]
    try:
        c.execute("update signup_settings set signup_open = true, quick_show_at_once = true")           # inside this transaction only
        before = c.execute("select count(*) from free_quick").fetchone()[0]
        p1 = person(c, "ann@dryers-one.example.org", "dryers-one.example.org")
        r = B(p1, human=False)
        check("no valid Turnstile result: refused, and no quick read is recorded", r == {"ok": False, "why": "not_checked"} and c.execute("select count(*) from free_quick").fetchone()[0] == before, r)
        r = B(p1)
        check("a free sign-up that passed the form's checks: the quick read is recorded, with a key for the one-time page", r.get("ok") and len(r.get("key", "")) == 64 and r.get("show") is True, r)
        q1 = (r["id"], r["key"])
        check("asked again for the same person: the same read, not a second", B(p1).get("id") == q1[0] and B(p1).get("again") is True)
        p2 = person(c, "bob@dryers-one.example.org", "dryers-one.example.org")
        check("a second quick read of the same website is refused", B(p2, net="net-b") == {"ok": False, "why": "already_read"})
        p3 = person(c, "eve@elsewhere.example.org", "dryers-two.example.org")
        check("an address that is not at the website's domain is refused", B(p3, net="net-c") == {"ok": False, "why": "domain"})
        p4 = person(c, "pat@paid.example.org", "paid.example.org", choice="paid")
        check("a paid sign-up starts no quick read", B(p4, net="net-d").get("why") == "not_a_free_signup")
        # a quick read is not the website's full check
        made = c.execute("select free_check_create(%s)", (p1,)).fetchone()[0]
        fc = c.execute("select tenant_id, first_finding_seconds from free_check where person_id=%s", (p1,)).fetchone()
        check("a quick read does not use up the website's one full check: the full check is still made", made.get("ok") is True and fc is not None, made)
        check("and the quick read is joined to that check's company, so its cost counts toward the cost stop", c.execute("select tenant_id from free_quick where id=%s", (q1[0],)).fetchone()[0] == fc[0])
        c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (%s, 'free.quick', 'anthropic', 'quick test', 1, 0.2)", (fc[0],))
        check("the check's cost includes the quick stage's spend", float(c.execute("select free_check_cost(%s)", (fc[0],)).fetchone()[0]) >= 0.2)
        # the one-time page
        v = c.execute("select quick_view(%s,%s)", q1).fetchone()[0]
        check("the one-time page gets the state and the findings and nothing else", v and set(v) == {"state", "website", "pages_read", "full_pages", "facts", "contradiction", "none_yet", "could_not"}, v and sorted(v))
        check("no name, email, key or cost is in it", not any(x in json.dumps(v) for x in ("ann@", "Test Person", q1[1], "cost")))
        check("a wrong key gets nothing", c.execute("select quick_view(%s,%s)", (q1[0], "0" * 64)).fetchone()[0] is None)
        p5 = person(c, "cat@engineers-one.example.org", "engineers-one.example.org"); r5 = B(p5, net="net-e")
        check("another read's id with this read's key gets nothing: the page shows nothing from any other check", c.execute("select quick_view(%s,%s)", (r5["id"], q1[1])).fetchone()[0] is None)
        c.execute("update signup_settings set quick_show_at_once = false")
        p6 = person(c, "dan@engineers-two.example.org", "engineers-two.example.org"); r6 = B(p6, net="net-f")
        check("with the at-once display off: the read still starts, the form is told not to show it", r6.get("ok") and r6.get("show") is False, r6)
        check("and the one-time page gets nothing, for any read", c.execute("select quick_view(%s,%s)", q1).fetchone()[0] is None and c.execute("select quick_view(%s,%s)", (r6["id"], r6["key"])).fetchone()[0] is None)
        c.execute("update signup_settings set quick_show_at_once = true")
        # three a day from one visitor address
        for i in range(3):
            last = B(person(c, "u%d@net-%d.example.org" % (i, i), "net-%d.example.org" % i), net="one-address")
        r = B(person(c, "u9@net-9.example.org", "net-9.example.org"), net="one-address")
        check("three quick reads from one visitor address are taken", last.get("ok") is True)
        check("the fourth from that address in a day is refused", r == {"ok": False, "why": "network"}, r)
        check("the same person from another address is not held by it", B(person(c, "u8@net-8.example.org", "net-8.example.org"), net="another").get("ok") is True)
        # forty a day across everyone
        have = c.execute("select count(*) from free_quick where not test and (submitted_at at time zone 'utc')::date = (now() at time zone 'utc')::date").fetchone()[0]
        for i in range(40 - have):
            last = B(person(c, "d%d@day-%d.example.org" % (i, i), "day-%d.example.org" % i), net="n%d" % i)
        check("the fortieth quick read of the day is taken", last.get("ok") is True and c.execute("select count(*) from quick_day").fetchone()[0] == 0, last)
        p41 = person(c, "late@day-41.example.org", "day-41.example.org"); r = B(p41, net="n41")
        check("the forty-first is refused", r == {"ok": False, "why": "day"}, r)
        check("the sign-up itself is still on record, ready for its link", c.execute("select accepted_at is not null from signup_person where id=%s", (p41,)).fetchone()[0])
        check("a refused quick read leaves the website free for its full check", c.execute("select free_check_create(%s)", (p41,)).fetchone()[0].get("ok") is True)
        told = []
        first, again = quick.ceiling_notice(c, send=lambda m, l: told.append(m)), quick.ceiling_notice(c, send=lambda m, l: told.append(m))
        B(person(c, "late2@day-42.example.org", "day-42.example.org"), net="n42"); third = quick.ceiling_notice(c, send=lambda m, l: told.append(m))
        check("the operator is told once when the day's ceiling is reached, not once a refusal", first and not again and not third and len(told) == 1 and "40 of 40" in told[0], told)
        c.execute("update signup_settings set signup_open = false")
        check("with sign-up closed nothing starts for an address that is not a test address", B(person(c, "x@closed.example.org", "closed.example.org"), net="zz").get("why") == "closed")
        check("no signed-in person can start or read a quick read directly", not c.execute("select has_function_privilege('authenticated', 'quick_begin(uuid,text,timestamptz,boolean)', 'execute') or has_function_privilege('anon', 'quick_view(uuid,text)', 'execute') or has_table_privilege('authenticated', 'free_quick', 'select')").fetchone()[0])
    finally:
        c.rollback(); c.close()


def reader():
    """The reader itself, with the model stood in for, on pages from two trades."""
    c = db.connect()
    def one(pages, answer, confirm=None, cap=None, calls=None):
        if cap is not None:
            c.execute("update signup_settings set quick_cost_usd=%s", (cap,))
        qid = c.execute("insert into free_quick (host, company, test, state, started_at) values (%s, 'Made up', true, 'working', now()) returning id", ("t-%s.example.test" % uuid.uuid4().hex[:8],)).fetchone()[0]
        st = quick.run(c, qid, llm=model(answer, confirm, calls), pages=pages)
        return st, c.execute("select findings, seconds, cost_usd, state from free_quick where id=%s", (qid,)).fetchone(), qid
    real_commit = c.commit; c.commit = lambda: None                    # nothing this makes is kept
    try:
        ans = {"facts": [{"page": 1, "quote": "The Tank 5 dries hands in 12 seconds.", "about": "Tank 5", "weight": "high"},
                         {"page": 1, "quote": "The Tank 5 dries hands in 9 seconds.", "weight": "high"},                   # not on the page: the model made it up
                         {"page": 0, "quote": "Northflow was founded in 1998 in Leeds.", "weight": "low"},
                         {"page": 2, "quote": "Parts are sent within two working days.", "weight": "medium"}],
               "contradiction": {"a": {"page": 1, "quote": "The Tank 5 has a 7 year warranty."}, "b": {"page": 2, "quote": "The Tank 5 has a 5 year warranty."}}}
        st, row, qid = one(DRYER, ans, {"lines": [True, True, True], "same_thing": True, "disagree": True})
        f = row[0]; texts = [x["text"] for x in f["facts"]]
        check("hand dryers: a sentence that is not on the page is never shown", "The Tank 5 dries hands in 9 seconds." not in texts, texts)
        check("each fact shown is word for word on the page it names, and is marked checked against its source, never verified", all(x["text"] in dict((p[0], p[2]) for p in DRYER)[x["page_url"]] and x["state"] == "checked against its source" for x in f["facts"]) and "verif" not in json.dumps(f).lower())
        check("the company's age is left out when product facts were found", "Northflow was founded in 1998 in Leeds." not in texts and len(texts) == 2, texts)
        check("the fact with a figure comes first", texts[0] == "The Tank 5 dries hands in 12 seconds.")
        check("a contradiction between two pages is kept when both sentences are on their pages and the second look agrees", f.get("contradiction", {}).get("b", {}).get("page_url") == DRYER[2][0])
        check("the seconds from the button to the first finding are recorded", row[1] is not None and row[3] == "done")
        check("the model's calls are in the spend log as free.quick", c.execute("select count(*), sum(usd) from spend where step='free.quick' and what like %s", ("quick %s%%" % qid,)).fetchone() in ((2, 0.002), (2, __import__("decimal").Decimal("0.002"))) or [float(x) for x in c.execute("select count(*), sum(usd) from spend where step='free.quick' and what like %s", ("quick %s%%" % qid,)).fetchone()] == [2.0, 0.002])
        st, row, _ = one(DRYER, ans, {"lines": [True, True, True], "same_thing": True, "disagree": False})
        check("the second look does not agree: no contradiction is shown, and none is implied", "contradiction" not in row[0] and len(row[0]["facts"]) == 2)
        same = dict(ans, contradiction={"a": {"page": 1, "quote": "The Tank 5 has a 7 year warranty."}, "b": {"page": 1, "quote": "The Tank 5 dries hands in 12 seconds."}})
        st, row, _ = one(DRYER, same, {"lines": [True, True, True], "same_thing": True, "disagree": True})
        check("two sentences from one page are not a contradiction between pages", "contradiction" not in row[0])
        st, row, _ = one(DRYER, ans, {"lines": [False, False, False], "same_thing": False, "disagree": False})
        check("the second look passes nothing: nothing is shown, no filler, and no time to first finding is claimed", row[0] == {"facts": []} and row[1] is None and row[3] == "done", row)
        only_low = {"facts": [{"page": 0, "quote": "Northflow was founded in 1998 in Leeds.", "weight": "low"}], "contradiction": None}
        st, row, _ = one(DRYER, only_low, {"lines": [True]})
        check("the company's history is shown only when nothing else was found", [x["text"] for x in row[0]["facts"]] == ["Northflow was founded in 1998 in Leeds."])
        e = {"facts": [{"page": 1, "quote": "The pre-purchase structural survey costs from 650 pounds for a house of up to four bedrooms.", "weight": "high"}, {"page": 1, "quote": "The report is sent within 5 working days of the visit.", "about": "Pre-purchase structural survey", "weight": "high"}], "contradiction": None}
        st, row, _ = one(ENGINEER, e, {"lines": [True, True]})
        check("a consultancy: the same rules, no trade assumed", len(row[0]["facts"]) == 2 and row[0]["facts"][1]["about"] == "Pre-purchase structural survey" and "contradiction" not in row[0], row[0])
        calls = []
        st, row, qid = one(DRYER, ans, {"lines": [True] * 3}, cap=0.0001, calls=calls)
        check("over its own cost limit: the model is not asked and nothing is spent", calls == [] and row[3] == "failed" and float(row[2]) == 0 and "cost limit" in st[2], st)
        st, row, _ = one([], ans)
        check("a home page that cannot be read: failed plainly, nothing shown", row[3] == "failed" and row[0] == {})
    finally:
        c.rollback(); c.commit = real_commit; c.close()


def website():
    """The reader against a made-up website on this machine: the page limit, robots.txt, and the name it reads under."""
    seen = []
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            seen.append((self.path, self.headers.get("user-agent")))
            if self.path == "/robots.txt":
                body = "User-agent: *\nDisallow: /private/\n"
            elif self.path == "/":
                body = "<html><title>Home</title><body><p>%s</p>%s<a href='/private/prices/'>x</a><a href='https://elsewhere.example/'>y</a></body></html>" % ("Welcome to the made-up shop. " * 20, "".join("<a href='/products/p%d/'>p</a>" % i for i in range(14)))
            else:
                body = "<html><title>%s</title><body><p>%s</p></body></html>" % (self.path, "A page of the made-up shop about one product. " * 12)
            b = body.encode(); self.send_response(200); self.send_header("content-type", "text/plain" if self.path == "/robots.txt" else "text/html; charset=utf-8"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        import scan
        check("a name that points at this machine or a private network is never read", quick.read_site("127.0.0.1:%d" % srv.server_port, 8) == [] and seen == [] and not quick.public_host("localhost") and not quick.public_host("169.254.169.254") and not quick.public_host("10.0.0.5") and quick.public_host("verocontext.com"))
        quick.ALLOW_PRIVATE = True                                  # from here on the made-up website on this machine may be read
        pages = quick.read_site("127.0.0.1:%d" % srv.server_port, 8)
        paths = [p for p, _ in seen]
        check("the page limit holds: the home page and seven more, of fourteen linked", len(pages) == 8 and len([p for p in paths if p.startswith("/products/")]) == 7, paths)
        check("robots.txt is read first and obeyed: the disallowed page is never asked for", "/robots.txt" in paths and not any(p.startswith("/private/") for p in paths))
        check("it reads under the same name as the full check", {u for _, u in seen} == {scan.UA} and "VeroContextBot" in scan.UA, {u for _, u in seen})
        check("it stays on the website named", all(p[0].startswith("http://127.0.0.1") for p in pages))
        # with the job worker out of the picture: a quick read is not a job, and its own reader takes it at once
        c = db.connect()
        qid = c.execute("insert into free_quick (host, company, test) values (%s, 'Made up', true) returning id", ("127.0.0.1:%d" % srv.server_port,)).fetchone()[0]; c.commit()
        try:
            jobs_before = c.execute("select count(*) from job").fetchone()[0]
            ans = {"facts": [{"page": 1, "quote": "A page of the made-up shop about one product.", "weight": "medium"}], "contradiction": None}
            t0 = dt.datetime.now()
            quick.loop(seconds=3, llm=model(ans, {"lines": [True]}), only=qid)
            r = c.execute("select state, seconds, pages_read from free_quick where id=%s", (qid,)).fetchone(); c.commit()
            check("with no job worker involved the quick read still starts: its own reader took it and finished it", r[0] == "done" and r[2] == 8 and not c.execute("select 1 from job where kind like 'free.quick%%' or args::text like %s", ("%%" + str(qid) + "%%",)).fetchone(), r)
            check("from the record being made to the first finding, on this machine: under 5 seconds", r[1] is not None and float(r[1]) < 5, r)
            c.execute("update free_quick set state='working', started_at=now() - interval '5 minutes', attempts=1, first_finding_at=null where id=%s", (qid,)); c.commit()
            quick.loop(seconds=2, llm=model(ans, {"lines": [True]}), only=qid)
            check("a quick read whose reader died part-way is taken again, once", c.execute("select state, attempts from free_quick where id=%s", (qid,)).fetchone() == ("done", 2))
            c.execute("update free_quick set state='working', started_at=now() - interval '5 minutes', attempts=2 where id=%s", (qid,)); c.commit()
            quick.loop(seconds=2, llm=model(ans, {"lines": [True]}), only=qid)
            check("and after a second stop it is marked failed, not left spinning", c.execute("select state from free_quick where id=%s", (qid,)).fetchone()[0] == "failed")
        finally:
            c.rollback(); c.execute("delete from spend where step='free.quick' and what like %s", ("quick %s%%" % qid,)); c.execute("delete from free_quick where id=%s", (qid,)); c.commit(); c.close()
    finally:
        srv.shutdown()


def returns():
    c = db.connect(); sent = []
    class R:  status_code = 202
    send = lambda m: (sent.append(m), R())[1]
    real_done = signup.done; signup.done = lambda _c: None
    try:
        for st in signup.RETURNS:
            c.execute("insert into email_copy (step, version, subject, body, facts, approved_at, approved_by) values (%s, 99, %s, 'Made-up body for the test.', '[]'::jsonb, now(), 'test')", (st, "Subject " + st))
        c.execute("update signup_settings set checkout_return_emails = true, return_news_only = true, from_email = coalesce(from_email, 'hello@verocontext.example'), reply_to = coalesce(reply_to, 'reply@verocontext.example')")
        due = lambda p: [(r[2], r[3]) for r in c.execute("select * from return_due(%s)", (p,)).fetchall()]
        def reach(p, mins, state="sent"):
            return c.execute("insert into signup_checkout (person_id, state, created_at) values (%s, %s, now() - make_interval(mins => %s)) returning id", (p, state, mins)).fetchone()[0]
        a = person(c, "amy@return-a.example.org", "return-a.example.org", choice="paid", news=True); op_a = reach(a, 30)
        check("left 30 minutes ago: nothing is due yet", due(a) == [])
        c.execute("update signup_checkout set created_at = now() - interval '61 minutes' where id=%s", (op_a,))
        check("an hour after reaching Checkout without paying: the first email is due, of the kind for a person with no company", due(a) == [(1, "paid")], due(a))
        b = person(c, "ben@return-b.example.org", "return-b.example.org", choice="paid", news=False); reach(b, 90)
        check("someone who did not tick product news is not written to, as the setting stands", due(b) == [])
        c.execute("update signup_settings set return_news_only = false")
        check("with the setting changed, accepting the terms is enough", due(b) == [(1, "paid")])
        c.execute("update signup_settings set return_news_only = true")
        s0 = person(c, "sue@return-s.example.org", "return-s.example.org", choice="paid", news=True); reach(s0, 90, "started")
        check("someone who never reached Checkout is not written to", due(s0) == [])
        u = person(c, "una@return-u.example.org", "return-u.example.org", choice="paid", news=True); reach(u, 90); c.execute("update signup_person set unsubscribed_at = now() where id=%s", (u,))
        check("nor someone who has unsubscribed", due(u) == [])
        pd = person(c, "pam@return-p.example.org", "return-p.example.org", choice="paid", news=True); reach(pd, 200); reach(pd, 90, "paid")
        check("nor someone who has subscribed", due(pd) == [])
        t = person(c, "tom@return-t.example.test", "return-t.example.test", choice="paid", news=True); reach(t, 90)
        n, notes = signup.run_returns(c, send=send)
        mine = [m for m in sent if m["personalizations"][0]["to"][0]["email"] == "amy@return-a.example.org"]
        check("the run sends one email to the person who is due", len(mine) == 1, [m["personalizations"] for m in sent])
        text = mine[0]["content"][0]["value"] if mine else ""
        import re
        tok = (re.search(r"/return/([0-9a-f]{64})", text) or [None, ""])[1]
        check("it carries a link of its own, one-click unsubscribe and the company footer", bool(tok) and "List-Unsubscribe" in mine[0]["headers"] and "/unsubscribe/" in text and "Galena Hall Consulting Ltd" in text)
        check("only the link's hash is kept", c.execute("select count(*) from signup_return where token_hash=%s", (hashlib.sha256(tok.encode()).hexdigest(),)).fetchone()[0] == 1 and c.execute("select count(*) from signup_return where token_hash=%s", (tok,)).fetchone()[0] == 0)
        check("a made-up test address is never handed to the mail service", not any(".example.test" in m["personalizations"][0]["to"][0]["email"] for m in sent) and c.execute("select state from signup_return where person_id=%s", (t,)).fetchone()[0] == "refused")
        check("nothing more is due the same hour", due(a) == [])
        c.execute("update signup_checkout set created_at = now() - interval '25 hours' where id=%s", (op_a,)); c.execute("update signup_return set sent_at = now() - interval '24 hours' where person_id=%s", (a,))
        check("the next day the second is due", due(a) == [(2, "paid")], due(a))
        signup.run_returns(c, send=send); c.execute("update signup_return set sent_at = now() - interval '30 hours' where person_id=%s and n=2", (a,))
        check("two emails at most: after the second nothing is ever due", due(a) == [] and c.execute("select count(*) from signup_return where person_id=%s", (a,)).fetchone()[0] == 2)
        # opening the link
        c.execute("update signup_settings set signup_open = true")
        o = c.execute("select return_open(%s)", (tok,)).fetchone()[0]
        check("the link opens a fresh Checkout on the same sign-up record, never the old one", o.get("ok") and o.get("kind") == "paid" and o.get("op") != str(op_a) and c.execute("select person_id from signup_checkout where id=%s", (o["op"],)).fetchone()[0] == a, o)
        check("their email matches the website, so the free check is offered too", o.get("offer_free") is True)
        check("the link works once", c.execute("select return_open(%s)", (tok,)).fetchone()[0] == {"ok": False, "why": "used"})
        check("a link nobody was sent opens nothing", c.execute("select return_open(%s)", ("f" * 64,)).fetchone()[0] == {"ok": False, "why": "bad"})
        fr = c.execute("select return_choose_free(%s)", (tok,)).fetchone()[0]
        check("choosing the free check from that page turns the sign-up into a free one, for that person only", fr.get("ok") and fr.get("person") == str(a) and c.execute("select choice from signup_person where id=%s", (a,)).fetchone()[0] == "free", fr)
        e = person(c, "eli@return-e.example.org", "return-e.example.org", choice="paid", news=True); reach(e, 90); sent.clear(); signup.run_returns(c, send=send)
        tok_e = re.search(r"/return/([0-9a-f]{64})", sent[-1]["content"][0]["value"])[1]
        c.execute("update signup_return set expires_at = now() - interval '1 minute' where person_id=%s", (e,))
        check("after 7 days the link has expired", c.execute("select return_open(%s)", (tok_e,)).fetchone()[0] == {"ok": False, "why": "expired"} and c.execute("select return_link_days from signup_settings").fetchone()[0] == 7)
        g = person(c, "gus@return-g.example.org", "return-g.example.org", choice="paid", news=True); og = reach(g, 300); c.execute("select return_issue(%s,%s,1,'paid',%s,99)", (g, og, "a" * 64)); c.execute("update signup_return set sent_at = now() - interval '3 hours' where person_id=%s", (g,)); reach(g, 60 * 26 - 60 * 25)
        check("someone who came back and reached Checkout again after the first email is not sent the second", due(g) == [])
        # a free-check person
        h = person(c, "hal@return-h.example.org", "return-h.example.org", news=True)
        c.execute("update signup_settings set signup_open = true"); c.execute("select free_check_create(%s)", (h,)); reach(h, 90)
        check("a person with a finished free check who left Checkout is due the email of their own kind", due(h) == [(1, "free")], due(h))
        sent.clear(); signup.run_returns(c, send=send); tok_h = re.search(r"/return/([0-9a-f]{64})", sent[-1]["content"][0]["value"])[1]
        jobs_before = c.execute("select count(*) from job where tenant_id=(select tenant_id from signup_person where id=%s)", (h,)).fetchone()[0]
        oh = c.execute("select return_open(%s)", (tok_h,)).fetchone()[0]
        check("their link signs them in to their own results and runs nothing again", oh == {"ok": True, "kind": "free", "email": "hal@return-h.example.org"} and c.execute("select count(*) from job where tenant_id=(select tenant_id from signup_person where id=%s)", (h,)).fetchone()[0] == jobs_before, oh)
        c.execute("update signup_settings set checkout_return_emails = false"); sent.clear()
        k = person(c, "kim@return-k.example.org", "return-k.example.org", choice="paid", news=True); reach(k, 90)
        check("with the switch off nothing is sent", signup.run_returns(c, send=send)[0] == 0 and sent == [])
        check("no browser can read a return link or issue one", not c.execute("select has_table_privilege('authenticated', 'signup_return', 'select') or has_function_privilege('authenticated', 'return_open(text)', 'execute') or has_function_privilege('anon', 'return_due(uuid)', 'execute')").fetchone()[0])
    finally:
        c.rollback(); c.close(); signup.done = real_done


def main():
    print("QUICK READ: the rules"); rules()
    print("QUICK READ: what it shows"); reader()
    print("QUICK READ: reading a website"); website()
    print("RETURN LINK: the rules"); returns()
    print("ROUTES")
    r = subprocess.run(["node", "app/test_quick_routes.mjs"], capture_output=True, text=True, cwd=str(__import__("pathlib").Path(__file__).resolve().parents[1]))
    print(r.stdout.rstrip()); routes_ok = r.returncode == 0
    print("\nQUICK AND RETURN: %d of %d passed%s" % (PASS, N, "" if routes_ok else "; THE ROUTE TESTS FAILED"))
    sys.exit(0 if PASS == N and routes_ok else 1)


if __name__ == "__main__":
    main()
