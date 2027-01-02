#!/usr/bin/env python3
"""test_quick_pages.py -- the three additions on the rendered pages, in a real browser, on the deployed app.
The pages' data is stood in for; the findings drawn are real ones the quick read produced for the test companies
(a care-equipment supplier with a contradiction, a hand-dryer maker without, a structural engineer).
    python3 tools/test_quick_pages.py [--shots DIR]"""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, selftest
from playwright.sync_api import sync_playwright

APP = "https://app.verocontext.com"
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
res = []
def check(name, ok, detail=""):
    res.append(bool(ok)); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)[:400]) if detail and not ok else ""))

c = db.connect()
def found(slug):
    """A real quick read of that test company. The self-test rebuilds vc-test each night, which removes its reads, so one is made when none is there (under a cent)."""
    Q = "select quick_public(q) from free_quick q join tenant t on t.id=q.tenant_id where t.slug=%s and q.state='done' and jsonb_array_length(q.findings->'facts') > 0 order by (q.findings ? 'contradiction') desc, q.submitted_at desc limit 1"
    r = c.execute(Q, (slug,)).fetchone()
    if not r:
        import quick
        quick.measure(c, [slug]); r = c.execute(Q, (slug,)).fetchone()
    return r[0]
CARE, DRYER, ENG = found("vc-test"), found("vc-test-dryers"), found("vc-test-engineers")
LINE = c.execute("select read_line from consent_wording where form='signup' and read_line is not null order by created_at desc limit 1").fetchone()[0]
c.close()
J = lambda r, o: r.fulfill(status=200, content_type="application/json", body=json.dumps(o))
STATE = {"free_open": False, "paid_open": False, "terms": True, "terms_url": None, "privacy_url": None, "pages": 50, "searches": 10, "rows": 3, "keep_days": 60, "quick": True, "turnstile": None,
         "wording": {"version": "su-2", "accept": "I accept the terms and the privacy policy.", "news": "Send me product news by email. Optional.", "read": LINE}}

def fill(pg, site="northflow.example.org"):
    pg.locator("#way-free").click(); pg.fill("#name", "Ann Test"); pg.fill("#company", "Northflow"); pg.fill("#website", site); pg.fill("#email", "ann@" + site); pg.locator("#accept").check()

with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    # ------------------------------------------------------------ the sign-up page
    world = {"state": dict(STATE), "submit": {"ok": True, "next": "email", "quick": {"id": "11111111-1111-4111-8111-111111111111", "key": "a" * 64}, "later": False}, "views": [], "asked": [], "posted": []}
    def page():
        pg = b.new_page(viewport={"width": 1180, "height": 1400}); pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
        pg.route("**/api/signup/state", lambda r: J(r, world["state"]))
        pg.route("**/api/signup", lambda r: (world["posted"].append(json.loads(r.request.post_data)), J(r, world["submit"]))[1])
        pg.route("**/api/signup/quick", lambda r: (world["asked"].append((r.request.url, json.loads(r.request.post_data))), J(r, world["views"].pop(0) if len(world["views"]) > 1 else world["views"][0]))[1])
        pg.route("https://challenges.cloudflare.com/**", lambda r: r.fulfill(status=200, content_type="application/javascript", body="window.turnstile={ready:function(f){f()},render:function(){return 'w1'},getResponse:function(){return window.__tok||''},reset:function(){}};"))
        pg.route("https://northflow.example.org/**", lambda r: r.abort()); pg.route("https://testwell.example.org/**", lambda r: r.abort())
        pg.goto(APP + "/start?test=1"); pg.wait_for_selector("#f", state="visible", timeout=20000); return pg
    world["views"] = [{"state": "working", "website": "testwell.example.org", "pages_read": 0, "full_pages": 50, "facts": [], "contradiction": None, "none_yet": False, "could_not": False}, dict(CARE, website="testwell.example.org")]
    pg = page()
    check("the line under the acceptance box says pressing the button starts a read of the website", pg.locator("#read-line").is_visible() and "button" in pg.locator("#read-line").inner_text().lower() and pg.locator("#read-line").inner_text().strip() == LINE)
    fill(pg, "testwell.example.org"); pg.locator("#go").click(); pg.wait_for_selector("#quick .q-clash", timeout=15000)
    q = pg.locator("#quick")
    check("after the button the first look appears in the same browser, beside the note about the sign-in link", q.is_visible() and "Check your email" in pg.locator("#formcard").inner_text())
    order = pg.evaluate("(() => { const k = document.querySelector('#quick .q-clash'), f = document.querySelector('#quick .q-fact'); return !!(k.compareDocumentPosition(f) & Node.DOCUMENT_POSITION_FOLLOWING); })()")
    check("a contradiction between two pages is shown first, both sentences with the page each came from", order and q.locator(".q-clash blockquote").count() == 2 and q.locator(".q-clash .q-src").count() == 2 and "180 kg" in q.locator(".q-clash").inner_text() and "200 kg" in q.locator(".q-clash").inner_text())
    check("up to three facts, each with the page it came from, each marked checked against its source", 1 <= q.locator(".q-fact").count() <= 3 and all("From " in q.locator(".q-fact .q-src").nth(i).inner_text() and "checked against its source" in q.locator(".q-fact .q-src").nth(i).inner_text() for i in range(q.locator(".q-fact").count())))
    check("the word verified appears nowhere, and it says this is a first look and not the results", "verif" not in q.inner_text().lower() and "first look, not your results" in q.inner_text())
    check("with a contradiction found, the page does not also say none was found", q.locator(".q-none").count() == 0)
    check("the page asks with the id and key in the body, never in the address", all("?" not in u and set(bd) == {"id", "key"} for u, bd in world["asked"]) and len(world["asked"]) >= 2, world["asked"][:1])
    if SHOTS: pg.screenshot(path=SHOTS + "/start-contradiction.png", full_page=False, clip=None) if False else pg.locator("#formcard").screenshot(path=SHOTS + "/start-contradiction.png")
    pg.close()
    for name, data, site in (("hand dryers", DRYER, "northflow.example.org"), ("a consultancy", ENG, "northflow.example.org")):
        world["views"] = [dict(data, website=site, pages_read=8, full_pages=50)]; world["asked"].clear(); pg = page(); fill(pg, site); pg.locator("#go").click(); pg.wait_for_selector("#quick .q-fact", timeout=15000)
        t = pg.locator("#quick").inner_text()
        check(name + ": facts shown, and no contradiction stated plainly with what the full check adds", pg.locator("#quick .q-clash").count() == 0 and "No contradiction in the first 8 pages read" in t and "reads up to 50 pages" in t and "other websites" in t and "forum conversations" in t, t[-400:])
        if SHOTS and name == "hand dryers": pg.locator("#formcard").screenshot(path=SHOTS + "/start-dryers.png")
        pg.close()
    world["views"] = [{"state": "done", "website": "northflow.example.org", "pages_read": 1, "full_pages": 50, "facts": [], "contradiction": None, "none_yet": True, "could_not": True}]; pg = page(); fill(pg); pg.locator("#go").click(); pg.wait_for_selector("#quick", state="visible", timeout=15000)
    t = pg.locator("#quick").inner_text()
    check("nothing worth showing: it says so, with no filler and no made-up finding", pg.locator("#quick blockquote").count() == 0 and "Nothing worth showing" in t and "No contradiction" not in t, t)
    pg.close()
    world["submit"] = {"ok": True, "next": "email", "quick": None, "later": True}; world["asked"].clear(); pg = page(); fill(pg); pg.locator("#go").click(); pg.wait_for_selector("#formcard .shut-note", timeout=15000)
    check("a limit was reached: the sign-up is taken, the person is told results follow by email, and no findings are asked for", "Your results will follow by email" in pg.locator("#formcard").inner_text() and pg.locator("#quick").count() == 0 and world["asked"] == [])
    pg.close()
    world["views"] = [{}]; world["submit"] = {"ok": True, "next": "email", "quick": {"id": "11111111-1111-4111-8111-111111111111", "key": "a" * 64}, "later": False}; pg = page(); fill(pg); pg.locator("#go").click(); pg.wait_for_timeout(2500)
    check("when the server gives the one-time page nothing (the display is off, or the key is wrong), nothing is shown", pg.locator("#quick").count() == 1 and not pg.locator("#quick").is_visible())
    pg.close()
    world["state"] = dict(STATE, turnstile="0x-made-up-site-key"); world["posted"].clear(); pg = page(); pg.wait_for_function("window.turnstile !== undefined", timeout=10000); fill(pg); pg.locator("#go").click(); pg.wait_for_timeout(600)
    check("with Turnstile set and not completed, the form does not submit and says why", world["posted"] == [] and "complete the check" in pg.locator("#msg").inner_text())
    pg.evaluate("window.__tok = 'token-from-the-widget-xxxxxxxxxxxxxxxx'"); pg.locator("#go").click(); pg.wait_for_timeout(800)
    check("once completed, its result is sent with the form for the server to verify", len(world["posted"]) == 1 and world["posted"][0].get("human", "").startswith("token-from-the-widget"), world["posted"])
    pg.close()

    # ------------------------------------------------------------ the free check's own page
    stages = [{"key": k, "label": l, "state": "waiting", "slow": False, "stalled": False, "missing": False, "told": False} for k, l in [("scan", "Reading your website"), ("facts", "Finding the facts it states"), ("check", "Checking each fact against its source, and for contradictions"),
              ("setup", "Working out what you sell and the problems your customers have"), ("forums", "Looking for forum conversations in your field"), ("outside", "Finding other websites that describe what you sell, and comparing them"), ("finish", "Putting the results together")]]
    def mine(**kw):
        st = [dict(s) for s in stages]
        for k, v in (kw.pop("st", {}) or {}).items():
            next(s for s in st if s["key"] == k).update(v)
        return dict({"state": "running", "company": "Northflow", "website": "northflow.example.test", "waiting_until": None, "stages": st, "stopped_early": False, "finished": False, "rows": 3, "pages": 50, "pages_read": 0, "keep_days": 60, "keep_until": None, "paid_open": True, "quick": dict(DRYER, pages_read=8), "results": None}, **kw)
    ans = {"d": mine(st={"scan": {"state": "working"}})}
    sess = selftest.session(selftest.PEOPLE["user"])
    pg = b.new_page(viewport={"width": 1180, "height": 1500}); pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.route("**/rest/v1/tenant?*", lambda r: J(r, [])); pg.route("**/rest/v1/agency_member?*", lambda r: J(r, [])); pg.route("**/rest/v1/rpc/free_check_mine", lambda r: J(r, ans["d"]))
    pg.goto(APP + "/#access_token=%s&refresh_token=%s&expires_in=3600" % (sess["access_token"], sess["refresh_token"])); pg.wait_for_selector("[data-vc=free-stages]", timeout=30000)
    above = pg.evaluate("(() => { const q = document.querySelector('[data-vc=free-quick]'), s = document.querySelector('[data-vc=free-stages]'); return !!q && !!(q.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING); })()")
    li = pg.locator(".fc-stages li")
    check("the progress page shows the quick findings above the seven stages", above and li.count() == 7 and pg.locator("[data-vc=free-quick] blockquote").count() == len(DRYER["facts"]))
    check("each stage shows as waiting, working or done", [li.nth(i).locator(".fc-state").inner_text().strip().lower() for i in range(2)] == ["working", "waiting"])
    check("the quick findings say they are a first look and that the full results replace them", "not your results" in pg.locator("[data-vc=free-quick]").inner_text() and "No contradiction in the first 8 pages read" in pg.locator("[data-vc=free-quick]").inner_text())
    ans["d"] = mine(st={"scan": {"state": "working", "slow": True}}); pg.reload(); pg.wait_for_selector("[data-vc=free-stages]", timeout=20000)
    check("past its expected time a stage says it is taking longer than usual", pg.locator(".fc-stages li").first.locator(".fc-state").inner_text().strip().lower() == "taking longer than usual")
    ans["d"] = mine(st={"scan": {"state": "working", "stalled": True, "told": True}}); pg.reload(); pg.wait_for_selector("[data-vc=free-stages]", timeout=20000)
    t = pg.locator(".fc-stages li").first.inner_text()
    check("past its longest time a stage shows as stopped, not as working, and says we have been told", "STOPPED" in t.upper() and "We have been told" in t and "kept" in t, t)
    ans["d"] = mine(st={"scan": {"state": "failed", "missing": True, "told": True}, "facts": {"state": "working"}}); pg.reload(); pg.wait_for_selector("[data-vc=free-stages]", timeout=20000)
    t = pg.locator(".fc-stages li").first.inner_text()
    check("a failed stage says which part is missing and that we have been told, while the next stage runs", "This part is missing from your results" in t and "We have been told" in t and pg.locator(".fc-stages li").nth(1).locator(".fc-state").inner_text().strip().lower() == "working", t)
    if SHOTS: pg.screenshot(path=SHOTS + "/free-check-missing.png", full_page=True)
    empty = {k: {"count": 0, "rows": []} for k in ("facts", "contradictions_inside", "contradictions_outside", "outside_sources", "conversations", "pain_points", "products")}
    ans["d"] = mine(results=empty, quick=None, st={"scan": {"state": "done"}, "facts": {"state": "done"}, "check": {"state": "done"}}); pg.reload(); pg.wait_for_selector("[data-vc=free-stages]", timeout=20000); pg.wait_for_timeout(500)
    check("once the full results are there the quick findings are gone: they are never the final answer", pg.locator("[data-vc=free-quick]").count() == 0 and pg.locator("[data-vc-kind]").count() > 0)
    pg.close()

    # ------------------------------------------------------------ the System page, as the operator
    watch = {"quick": {"aim": 60, "n": 12, "median": 4.1, "worst": 71.5, "over": 1, "no_finding": 2, "tests": 12, "cost": 0.05, "today": 40, "ceiling": 40, "per_network": 3, "today_cost": 0.0312, "cost_limit": 0.25, "ceiling_reached": True, "show_at_once": True, "turnstile": False},
             "stalls": [{"id": 7, "company": "Harrow & Pike", "free_check": False, "paying": True, "stage": "Reading your website", "kind": "truth.rescan", "what": "not_picked_up", "seconds": 540, "since": "2026-12-31T10:00:00Z", "retried": False, "failed": False, "told": "2026-12-31T10:03:00Z", "person_told": None, "error": ""},
                        {"id": 8, "company": "Northflow", "free_check": True, "paying": False, "stage": "Finding the facts it states", "kind": "free.facts", "what": "no_heartbeat", "seconds": 1500, "since": "2026-12-31T09:00:00Z", "retried": True, "failed": True, "told": "2026-12-31T09:20:00Z", "person_told": None, "error": "stalled twice: its worker stopped part-way"}],
             "returns": {"switch": False, "news_only": True, "reached": 9, "left": 5, "emailed": 4, "came_back": 2, "subscribed": 3, "subscribed_after_email": 1}}
    counts = {"switches": {}, "ready": {"copy": {}}, "people": {}, "sent": {}, "test_addresses": 0}
    retried = []
    tok = selftest.session(selftest.PEOPLE["agency"])
    pg = b.new_page(viewport={"width": 1280, "height": 1600}); pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.route("**/rest/v1/rpc/is_platform_admin", lambda r: r.fulfill(status=200, content_type="application/json", body="true"))
    pg.route("**/rest/v1/rpc/signup_counts", lambda r: J(r, counts)); pg.route("**/rest/v1/rpc/free_checks", lambda r: J(r, [])); pg.route("**/rest/v1/rpc/signup_watch", lambda r: J(r, watch))
    pg.route("**/rest/v1/rpc/stall_retry", lambda r: (retried.append(json.loads(r.request.post_data)), J(r, {"ok": True, "queued": 1}))[1])
    pg.goto(APP + "/#access_token=%s&refresh_token=%s&expires_in=3600" % (tok["access_token"], tok["refresh_token"])); pg.wait_for_timeout(2500)
    pg.evaluate("location.hash = '#/system/signups'"); pg.wait_for_selector("[data-vc=stalls] table", timeout=20000)
    rows = pg.evaluate("Array.from(document.querySelectorAll('[data-vc=stalls] tr')).map(r => r.innerText.replace(/\\s+/g, ' '))")
    check("the list of stalled and failed work shows the paying customer first, marked, with stage, what happened, how long and the last error", "PAYING CUSTOMER" in rows[1] and "Harrow & Pike" in rows[1] and "9 minutes" in rows[1] and "Northflow" in rows[2] and "marked failed" in rows[2] and "stalled twice" in rows[2], rows)
    red = pg.evaluate("getComputedStyle(document.querySelector('[data-vc=stalls] td.bad')).color")
    check("it is in red", red in ("rgb(142, 42, 31)", "rgb(192, 57, 43)") or int(red.split("(")[1].split(",")[0]) > 120, red)
    pg.locator("[data-vc=stalls] button").first.click(); pg.wait_for_timeout(700)
    check("the retry button asks the server to queue that stage again", retried == [{"p_id": 7}] and "Queued again" in pg.locator("[data-vc=stalls] button").first.inner_text(), retried)
    t = pg.locator("[data-vc=signup-watch]").inner_text()
    check("first finding: the median and the worst, with the worst over the aim marked", "4.1 seconds" in t and "71.5 seconds" in t and "60 seconds from the button" in t)
    check("today's quick reads against the ceiling, and today's spend on them", "40 of 40" in t and "CEILING REACHED" in t and "$0.0312" in t)
    check("it says when Turnstile is not set", "Not set: no quick read can start from the form" in t)
    check("after an abandoned Checkout: reached, left, emailed, came back and subscribed", all(x in t.replace("\t", " ") for x in ("Reached Checkout", "Left without paying", "Emailed", "Came back", "Subscribed after an email")) and "Off" in t)
    if SHOTS: pg.locator("[data-vc=signup-watch]").screenshot(path=SHOTS + "/system-watch.png")
    for slug, title in (("stalled-work", "Stalled and failed work"), ("first-finding", "The first finding, and its limits"), ("return-emails", "Return emails after an abandoned Checkout")):
        pg.evaluate("location.hash = '#/help/%s'" % slug); pg.wait_for_timeout(900)
        check("Help has an entry for the operator: " + title, title in pg.inner_text("body"))
    pg.evaluate("location.hash = '#/help/free-check'"); pg.wait_for_timeout(900)
    check("the customer's Help for the free check describes the first look and what happens when a stage stops", "A first look starts at once" in pg.inner_text("body") and "we try it once more" in pg.inner_text("body"))
    pg.close()
    check("no script errors on any of the pages", not errs, errs[:3])
    b.close()
print("\nQUICK PAGES: %d of %d passed" % (sum(res), len(res)))
sys.exit(0 if all(res) else 1)
