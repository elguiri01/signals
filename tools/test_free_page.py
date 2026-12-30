#!/usr/bin/env python3
"""test_free_page.py -- the free check's page in a real browser. The signed-in person is a self-test account; the
answers of the two functions the page calls are stood in for, so nothing is started and nothing is charged. The
stand-in for free_check_mine is built by the real server function from a real company's rows, so what is checked is
the page drawing exactly what the server would send."""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, selftest
from playwright.sync_api import sync_playwright

APP = "https://app.verocontext.com"
SLUG = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "vc-test-dryers"
SHOT = sys.argv[sys.argv.index("--shot") + 1] if "--shot" in sys.argv else None
results = []


def check(name, ok, detail=""):
    results.append(bool(ok)); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)[:300]) if detail and not ok else ""))


c = db.connect()
tid, name, host = c.execute("select id, name, coalesce(nullif(own_domain,''), slug || '.test') from tenant where slug=%s", (SLUG,)).fetchone()
res = c.execute("select free_check_results(%s, 3)", (tid,)).fetchone()[0]
stages = [{"key": k, "label": l, "state": "done"} for k, l in [("scan", "Reading your website"), ("facts", "Finding the facts it states"), ("check", "Checking each fact against its source, and for contradictions"),
          ("setup", "Working out what you sell and the problems your customers have"), ("forums", "Looking for forum conversations in your field"), ("outside", "Finding other websites that describe what you sell, and comparing them"), ("finish", "Putting the results together")]]
done = {"state": "done", "company": name, "website": host, "waiting_until": None, "stages": stages, "stopped_early": False, "finished": True, "rows": 3, "pages": 50, "pages_read": 50, "keep_days": 60,
        "keep_until": "2027-02-28T12:00:00+00:00", "paid_open": True, "results": res}
early = dict(done, state="running", finished=False, results=None, stages=[dict(s, state="done" if i == 0 else "working" if i == 1 else "waiting") for i, s in enumerate(stages)])
sess = selftest.session(selftest.PEOPLE["user"])
c.close()
answer, asked = {"d": early}, []
with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1180, "height": 1500}); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
    pg.route("**/rest/v1/tenant?*", lambda r: r.fulfill(status=200, content_type="application/json", body="[]"))            # this person has no company to open
    pg.route("**/rest/v1/agency_member?*", lambda r: r.fulfill(status=200, content_type="application/json", body="[]"))
    pg.route("**/rest/v1/rpc/free_check_mine", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(answer["d"])))
    pg.route("**/rest/v1/rpc/free_check_subscribe", lambda r: (asked.append(1), r.fulfill(status=200, content_type="application/json", body=json.dumps("11111111-2222-4333-8444-555555555555")))[1])
    pg.route("**/signup/pay/**", lambda r: (asked.append(r.request.url), r.fulfill(status=200, content_type="text/html", body="<p>stand-in for Stripe</p>"))[1])
    pg.goto(APP + "/#access_token=%s&refresh_token=%s&expires_in=3600" % (sess["access_token"], sess["refresh_token"])); pg.wait_for_selector("[data-vc=free-stages]", timeout=30000)
    st = pg.locator(".fc-stages li")
    check("a person with a free check and no company lands on the free check, not on 'No access yet'", pg.locator("#page-title").inner_text().strip().lower() == "your free check" and st.count() == 7)
    check("each stage shows as waiting, working or done", [st.nth(i).locator(".fc-state").inner_text().strip().lower() for i in range(3)] == ["done", "working", "waiting"])
    check("while it runs the page says to come back later and that we will email", "come back later" in pg.locator("p.lead").inner_text() and "email" in pg.locator("p.lead").inner_text())
    check("before there are results, no result is drawn", pg.locator("[data-vc-kind]").count() == 0)
    answer["d"] = done; pg.reload(); pg.wait_for_selector("[data-vc-kind]", timeout=20000)
    kinds = pg.locator("[data-vc-kind]")
    check("seven kinds of result are shown, each with its count", kinds.count() == 7 and all(kinds.nth(i).locator("h2 .count").inner_text().strip() == str(res[kinds.nth(i).get_attribute("data-vc-kind")]["count"]) for i in range(7)))
    check("no kind shows more than three rows", max(kinds.nth(i).locator(".fc-row").count() for i in range(7)) <= 3)
    big = [k for k, v in res.items() if v["count"] > 3]
    hid = pg.locator(".fc-hidden")
    check("a kind with more than three has blurred placeholders with the subscribe button over them", hid.count() == len(big) and (not big or "Subscribe now to see more" in hid.first.inner_text()), (hid.count(), big))
    check("the placeholders carry no words at all", all(hid.nth(i).locator(".fc-bars").inner_text().strip() == "" for i in range(hid.count())))
    small = [k for k, v in res.items() if 0 < v["count"] <= 3]
    check("a kind with three or fewer shows them all and says so", all(("all " in pg.locator("[data-vc-kind=%s]" % k).inner_text().lower() or "only one" in pg.locator("[data-vc-kind=%s]" % k).inner_text().lower()) for k in small), small)
    check("AI answer tracking and written pages are shown as what a subscriber gets", pg.locator(".fc-locked").count() == 2 and "Not part of a free check" in pg.locator(".fc-locked").first.inner_text())
    check("the word 'verified' and a confirmed count appear nowhere", "verified" not in pg.locator("#panels").inner_text().lower() and "confirmed by" not in pg.locator("#panels").inner_text().lower())
    if SHOT:
        pg.screenshot(path=SHOT, full_page=True)
    pg.locator("[data-vc=free-subscribe]").first.click(); pg.wait_for_url("**/signup/pay/**", timeout=10000)
    check("the subscribe button asks for a ticket and goes to the payment step", asked and asked[0] == 1 and "/signup/pay/11111111-2222-4333-8444-555555555555" in pg.url, asked)
    check("no script error on the page", not errs, errs)
    b.close()
print("FREE PAGE SUMMARY: %d of %d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
