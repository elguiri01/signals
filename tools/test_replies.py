#!/usr/bin/env python3
"""test_replies.py -- draft forum replies: who may ask, the per-forum product rule, the disclosure line, and the page.

    python3 tools/test_replies.py            the rules, inside one transaction that is rolled back; nothing written, nothing spent
    python3 tools/test_replies.py --browser  also the page on the self-test company: one real draft, under one cent, not posted"""
import json, sys, time, pathlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import db, selftest, replies

RES = []
def ok(name, good, got=None):
    RES.append(bool(good)); print("  %s  %s%s" % ("ok  " if good else "FAIL", name, "" if good else "   got: %r" % (got,)))


def rules():
    c = db.connect()
    tid = c.execute("select id from tenant where slug = %s", (selftest.SLUG,)).fetchone()[0]
    uid = lambda k: c.execute("select id from auth.users where email = %s", (selftest.PEOPLE[k],)).fetchone()[0]
    admin, user, agency = uid("admin"), uid("user"), uid("agency")
    th, cm = c.execute("select id, community_id from thread where tenant_id = %s and listed order by title limit 1", (tid,)).fetchone()
    off = c.execute("select id from thread where tenant_id = %s and not listed limit 1", (tid,)).fetchone()[0]
    def as_(u):
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(u), "role": "authenticated"}) if u else "",))
    def call(sql, args):
        c.execute("savepoint s")
        try:
            r = c.execute(sql, args).fetchone()[0]; c.execute("release savepoint s"); return r
        except Exception as e:
            c.execute("rollback to savepoint s"); return "ERR " + str(e).splitlines()[0]
    try:
        c.execute("delete from draft_reply where tenant_id = %s", (tid,)); c.execute("delete from mark where tenant_id = %s and thread_id = %s", (tid, th))
        c.execute("update member set can_engage = false, is_admin = false where tenant_id = %s and user_id = %s", (tid, user))
        ok("the product rule ships off for every forum", c.execute("select bool_or(reply_names_products) from community").fetchone()[0] is False)
        as_(None); ok("nobody signed in cannot ask for a draft", str(call("select reply_request(%s)", (th,))).startswith("ERR"))
        as_(user); ok("a person at the company who may not engage cannot ask", str(call("select reply_request(%s)", (th,))).startswith("ERR"))
        as_(admin); v = call("select reply_view(%s)", (th,))
        ok("the standard opening line names the company and no role", v["disclosure"] == "I work for %s." % c.execute("select name from tenant where id=%s", (tid,)).fetchone()[0], v.get("disclosure"))
        ok("a conversation nobody replied to is a first reply", v["first"] is True and v["names_products"] is False)
        ok("a conversation that is not on the list gets no draft", str(call("select reply_request(%s)", (off,))).startswith("ERR"))
        jobs0 = c.execute("select count(*) from job where tenant_id=%s and kind='replies.draft'", (tid,)).fetchone()[0]
        r = call("select reply_request(%s)", (th,)); d = c.execute("select state, names_products, with_disclosure, requested_by from draft_reply where id=%s", (r["draft"],)).fetchone()
        ok("a person who may engage asks, and one job is queued", r.get("ok") and c.execute("select count(*) from job where tenant_id=%s and kind='replies.draft'", (tid,)).fetchone()[0] == jobs0 + 1, r)
        ok("the draft is being written, names no product, carries the opening line", d[:3] == ("writing", False, True) and d[3] == admin, d)
        r2 = call("select reply_request(%s)", (th,)); ok("asking again while one is being written queues nothing more", r2.get("already") and r2["draft"] == r["draft"], r2)
        c.execute("update draft_reply set state='written', body='A first draft of the reply, long enough.' where id=%s", (r["draft"],))
        as_(agency); r3 = call("select reply_request(%s, true, false)", (th,))
        ok("the agency can ask, and can allow product names for the one draft", r3.get("ok") and c.execute("select names_products from draft_reply where id=%s", (r3["draft"],)).fetchone()[0] is True, r3)
        ok("which leaves the forum's rule as it was", c.execute("select reply_names_products from community where id=%s", (cm,)).fetchone()[0] is False)
        c.execute("update draft_reply set state='written', body='Another draft of the reply, long enough.' where id=%s", (r3["draft"],))
        r4 = call("select reply_request(%s, true, true)", (th,)); ok("ticking 'every draft on this forum' changes the rule for this company's forum", c.execute("select reply_names_products from community where id=%s", (cm,)).fetchone()[0] is True)
        ok("the agency can edit a draft", call("select reply_save(%s, %s)", (r3["draft"], "Edited by the agency for the client to post.")) == {"ok": True})
        ok("the agency cannot record a reply as posted", str(call("select reply_posted(%s)", (r3["draft"],))).startswith("ERR"))
        ok("the agency cannot change the company's opening line", str(call("select reply_disclosure_set(%s, %s)", (tid, "We are the agency for this company."))).startswith("ERR"))
        as_(admin); ok("the company can change its opening line", call("select reply_disclosure_set(%s, %s)", (tid, "I am part of the team at Testwell.")) == "I am part of the team at Testwell.")
        ok("an empty line goes back to the standard one", str(call("select reply_disclosure_set(%s, '')", (tid,))).startswith("I work for"))
        ok("a person at the company records it as posted, under their own name", call("select reply_posted(%s)", (r3["draft"],)) == {"ok": True} and c.execute("select status::text, posted_by from draft_reply where id=%s", (r3["draft"],)).fetchone() == ("posted", admin))
        ok("which marks the conversation as replied", c.execute("select status::text from mark where tenant_id=%s and thread_id=%s", (tid, th)).fetchone() == ("commented",))
        ok("a posted reply cannot be edited or discarded", str(call("select reply_save(%s, %s)", (r3["draft"], "Changed after posting, which is refused."))).startswith("ERR") and str(call("select reply_discard(%s)", (r3["draft"],))).startswith("ERR"))
        c.execute("update draft_reply set state='written' where id=%s", (r4["draft"],))
        r5 = call("select reply_request(%s)", (th,)); ok("the next draft in that conversation leaves the opening line out", c.execute("select with_disclosure from draft_reply where id=%s", (r5["draft"],)).fetchone()[0] is False)
        c.execute("update community set rules = jsonb_build_object('stance','prohibited') where id=%s", (cm,)); c.execute("update draft_reply set state='written' where id=%s", (r5["draft"],))
        r6 = call("select reply_request(%s)", (th,)); ok("a forum that prohibits company posts gets no draft", r6.get("ok") is False and r6.get("why") == "prohibited", r6)
        # the writer: only accepted public facts are offered, and a draft that names a product when it may not is thrown away
        t = replies.threads(c, tid, 1, str(th))[0]; fs = replies.facts_for(c, tid, t)
        bad = c.execute("select count(*) from fact where id = any(%s) and (status <> 'accepted' or coalesce(internal, false))", ([f[0] for f in fs],)).fetchone()[0]
        ok("the writer is offered accepted, public facts only", fs and bad == 0, (len(fs), bad))
    finally:
        c.rollback(); c.close()


def browser():
    from playwright.sync_api import sync_playwright
    c = db.connect(); tid = c.execute("select id from tenant where slug = %s", (selftest.SLUG,)).fetchone()[0]
    sess = selftest.session(selftest.PEOPLE["admin"]); base = "https://app.verocontext.com/"; errs = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + "#access_token=%s&refresh_token=%s&expires_in=3600" % (sess["access_token"], sess["refresh_token"])); pg.wait_for_selector(".side-nav .nav-item", timeout=30000)
        pg.goto(base + "#/forum-list"); pg.wait_for_selector("[data-vc=reply-open]", timeout=30000)
        ok("each conversation to look at has Draft a reply", pg.locator("[data-vc=reply-open]").count() >= 1)
        pg.locator("[data-vc=reply-open]").first.click(); pg.wait_for_selector("[data-vc=reply-go]", timeout=20000)
        ok("the product box is unticked on arrival", not pg.is_checked("[data-vc=reply-names]") and not pg.is_checked("[data-vc=reply-keep]"))
        ok("the opening line is shown before asking", "I work for" in pg.inner_text("dialog[data-vc=reply]"))
        pg.click("[data-vc=reply-go]"); pg.wait_for_selector("dialog[data-vc=reply] .notice", timeout=20000)
        ok("it says the draft is being written", "Writing the draft" in pg.inner_text("dialog[data-vc=reply]"))
        t0 = time.time(); state = None
        while time.time() - t0 < 240:
            r = c.execute("select state, body, reason, names_products, cardinality(fact_ids) from draft_reply where tenant_id=%s order by created_at desc limit 1", (tid,)).fetchone(); c.commit()
            if r and r[0] != "writing":
                state = r; break
            time.sleep(5)
        ok("the job wrote a draft or said why not, within four minutes", state is not None, state)
        pg.wait_for_timeout(6000); txt = pg.inner_text("dialog[data-vc=reply]")
        if state and state[0] == "written":
            ok("the draft is in the box, opening with who is writing", pg.input_value("[data-vc=reply-body]").startswith("I work for"), pg.input_value("[data-vc=reply-body]")[:80])
            ok("it names no product", "Testwell " not in pg.input_value("[data-vc=reply-body]").split("\n\n", 1)[-1] and state[3] is False)
            ok("the facts it rests on are listed", "The facts it rests on" in txt and state[4] > 0)
            print("\n--- the draft ---\n" + pg.input_value("[data-vc=reply-body]") + "\n---")
        elif state:
            ok("the page says why no draft was written", "did not write a draft" in txt or "was not written" in txt, txt[-300:]); print("   reason: " + state[2])
        if "--shot" in sys.argv:
            pg.screenshot(path=sys.argv[sys.argv.index("--shot") + 1])
        ok("no script error on the page", not errs, errs); b.close()
    print("   spent: $%.4f" % c.execute("select coalesce(sum(usd),0) from spend where tenant_id=%s and step='replies.draft' and at > now() - interval '10 minutes'", (tid,)).fetchone()[0])


if __name__ == "__main__":
    rules()
    if "--browser" in sys.argv:
        browser()
    print("TEST SUMMARY: %d of %d passed" % (sum(RES), len(RES))); sys.exit(0 if all(RES) else 1)
