"""Open the picker as the test admin on the test company, with the two billing routes answered by a stand-in, and
look at the confirmation dialog. Nothing is charged and Stripe is not called. Everything set is put back."""
import sys, json, http.server, threading, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, selftest
from playwright.sync_api import sync_playwright
app = pathlib.Path(__file__).resolve().parents[1] / "app"; c = db.connect()
T = c.execute("select id from tenant where slug='vc-test'").fetchone()[0]
js = (app / "app.js").read_text().replace("__SUPABASE_URL__", db.SUPA_URL).replace("__SUPABASE_KEY__", selftest.pub_key())
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]
        body, ct = ((app / "index.html").read_text(), "text/html") if p == "/" else (js, "application/javascript") if p == "/app.js" else ("", "text/plain")
        self.send_response(200 if body else 404); self.send_header("content-type", ct + "; charset=utf-8"); self.end_headers(); self.wfile.write(body.encode())
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d/" % srv.server_address[1]
out = []; SHOT = (sys.argv[1] if len(sys.argv) > 1 else __import__("tempfile").mkdtemp() + "/")
say = lambda n, ok, d="": out.append(ok) or print(("  ok    " if ok else "  FAIL  ") + n + ((" | " + str(d)[:200]) if d and not ok else ""))
try:
    c.execute("update tenant set billed_to='company' where id=%s", (T,))
    p_ = c.execute("insert into billing_payer (kind, tenant_id, stripe_customer_id) values ('company', %s, 'cus_dialogcheck') returning id", (T,)).fetchone()[0]
    c.execute("insert into billing_subscription (tenant_id, payer_id, status, read_at, stripe_subscription_id, current_period_end, items) values (%s,%s,'active',now(),'sub_dialogcheck', now() + interval '30 days', '{\"vc_company_monthly\": 1}')", (T, p_))
    c.execute("update entitlement set deep_lines=0, deep_answers_month=800 where tenant_id=%s", (T,)); c.commit()
    sess = selftest.session(selftest.PEOPLE["admin"]); calls = []; mode = {"paid": False}; held = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
        def stand(route):
            calls.append((route.request.url.split("/api/")[1], route.request.post_data_json))
            if route.request.url.endswith("/upgrade"): route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "op": "00000000-0000-4000-8000-000000000001", "currency": "usd", "due_today": 7896, "monthly": 7900, "add": 1, "packs": 0, "singles": 1}))
            elif mode["paid"]: held.append(route)          # answered later, so the Processing screen can be looked at
            elif False: route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "applied": True}))
            else: route.fulfill(status=402, content_type="application/json", body=json.dumps({"ok": False, "unpaid": True, "pay_url": "https://invoice.stripe.com/i/test", "message": "The payment did not go through, so nothing has been added. You can complete it on Stripe's invoice page."}))
        pg.route("**/api/billing/**", stand)
        pg.goto(base + "#access_token=%s&refresh_token=%s&expires_in=3600" % (sess["access_token"], sess["refresh_token"])); pg.wait_for_selector(".side-nav .nav-item", timeout=30000)
        items = [" ".join(x.split()) for x in pg.locator(".side-nav .nav-item").all_inner_texts()]
        say("Set-up is second in the menu, under Home", items[:2] == ["Home", "Set-up"], items[:4])
        pg.goto(base + "#/prompt-tracking/lines"); pg.wait_for_selector("#vc-line-picker input[type=checkbox]", timeout=20000)
        pk = pg.locator("#vc-line-picker")
        say("the picker says product lines, and has a button to add them to the subscription", "Product lines followed in depth" in pk.inner_text() and pg.locator("#vc-cart-open").inner_text() == "Add product lines to your subscription", pk.inner_text()[:200])
        box = pg.locator("#vc-line-picker input[type=checkbox]").first; box.click(); pg.wait_for_timeout(500)
        say("ticking a product line beyond the plan buys nothing and offers nothing to click: it points to the button", not calls and not box.is_checked() and pg.locator("#vc-upgrade-dialog").count() == 0 and "Add product lines to your subscription" in pk.locator("p.note").last.inner_text(), pk.inner_text()[-200:])
        pg.locator("#vc-cart-open").click(); pg.wait_for_selector("#vc-upgrade-dialog[open]"); d = pg.locator("#vc-upgrade-dialog")
        say("the cart opens over the page and first asks how many, charging nothing", "How many product lines" in d.inner_text() and "Nothing is charged on this screen" in d.inner_text() and not calls, d.inner_text()[:200])
        pg.locator("#vc-cart-n").fill("9"); pg.locator("#vc-upgrade-see").click(); pg.wait_for_timeout(400)
        say("it will not take more than the company has left to cover", not calls and "from 1 to 2" in d.inner_text(), d.inner_text()[-120:])
        pg.locator("#vc-cart-n").fill("1"); pg.locator("#vc-upgrade-see").click(); pg.wait_for_selector("#vc-upgrade-ack")
        txt = d.inner_text()
        say("then the price: how many, the company and both amounts, as Stripe gave them", all(w in txt for w in ("1 product line", "Testwell", "$79.00 a month", "$78.96", "Nothing has been charged yet")), txt[:300])
        say("the pay button is off until the acknowledgement is ticked, and Cancel has the focus", pg.locator("#vc-upgrade-confirm").is_disabled() and pg.evaluate("document.activeElement.id") == "vc-upgrade-cancel")
        pg.keyboard.press("Enter"); pg.wait_for_timeout(600)
        say("pressing Enter cancels: nothing is bought", len(calls) == 1 and pg.locator("#vc-upgrade-dialog").count() == 0, calls)
        pg.locator("#vc-cart-open").click(); pg.locator("#vc-upgrade-see").click(); pg.wait_for_selector("#vc-upgrade-ack")
        pg.locator("#vc-cart-back").click(); pg.wait_for_selector("#vc-cart-n"); say("the number can be changed before paying", pg.locator("#vc-cart-n").input_value() == "1")
        pg.locator("#vc-upgrade-see").click(); pg.wait_for_selector("#vc-upgrade-ack")
        pg.locator("#vc-upgrade-ack").check(); say("ticking the acknowledgement turns the pay button on, and it names the amount and how many", pg.locator("#vc-upgrade-confirm").is_enabled() and pg.locator("#vc-upgrade-confirm").inner_text() == "Pay $78.96 and add 1 product line", pg.locator("#vc-upgrade-confirm").inner_text())
        pg.locator("#vc-upgrade-confirm").click(); pg.wait_for_selector("#vc-upgrade-dialog[data-vc-pay-state=failed]", timeout=8000)
        sent = calls[-1]; d = pg.locator("#vc-upgrade-dialog")
        say("a failed payment shows a red circle with an X, says so, and links to Stripe's invoice page", "did not go through" in d.inner_text() and pg.locator("#vc-pay-invoice").get_attribute("href") == "https://invoice.stripe.com/i/test" and "192, 57, 43" in pg.evaluate("getComputedStyle(document.querySelector('#vc-pay-state > div')).backgroundColor") and "\u2715" in pg.locator("#vc-pay-state > div").inner_text(), d.inner_text()[:200])
        pg.screenshot(path=SHOT + "failed.png")
        pg.locator("#vc-pay-close").click(); pg.wait_for_timeout(1500)
        say("confirming sends the acknowledgement and the two amounts shown", sent[0] == "billing/upgrade/confirm" and sent[1].get("ack") is True and sent[1].get("due") == 7896 and sent[1].get("monthly") == 7900, sent)
        say("a failed payment closes the cart and says nothing was added", pg.locator("#vc-upgrade-dialog").count() == 0 and "did not go through" in pg.locator("#vc-line-picker").inner_text(), pg.locator("#vc-line-picker").inner_text()[-200:])
        mode["paid"] = True
        pg.locator("#vc-cart-open").click(); pg.locator("#vc-upgrade-see").click(); pg.wait_for_selector("#vc-upgrade-ack"); pg.locator("#vc-upgrade-ack").check(); pg.locator("#vc-upgrade-confirm").click()
        pg.wait_for_selector("#vc-upgrade-dialog[data-vc-pay-state=processing]", timeout=3000)
        seen = pg.locator("#vc-upgrade-dialog").inner_text(); pg.keyboard.press("Escape"); pg.keyboard.press("Escape"); still = pg.locator("#vc-upgrade-dialog[open]").count()
        say("while the payment is taken the cart says Processing, and Escape does not close it", "Processing" in seen and still == 1, (seen[:80], still))
        import time; held[0].fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "applied": True}))
        pg.wait_for_selector("#vc-upgrade-dialog[data-vc-pay-state=paid]", timeout=8000); t0 = time.time()
        say("a payment that goes through shows a green circle with a white tick", "30, 142, 78" in pg.evaluate("getComputedStyle(document.querySelector('#vc-pay-state > div')).backgroundColor") and "\u2713" in pg.locator("#vc-pay-state > div").inner_text() and "255, 255, 255" in pg.evaluate("getComputedStyle(document.querySelector('#vc-pay-state > div')).color"))
        pg.screenshot(path=SHOT + "paid.png")
        pg.wait_for_selector("#vc-upgrade-dialog", state="detached", timeout=6000); held = time.time() - t0
        say("it holds for two seconds, then returns to the refreshed page", 1.7 <= held <= 3.2 and "Added and paid" in pg.locator("#vc-line-picker").inner_text(), "%.1fs" % held)
        say("no error in the browser", not errs, errs)
        b.close()
finally:
    c.rollback(); c.execute("delete from billing_operation where tenant_id=%s", (T,)); c.execute("delete from billing_subscription where tenant_id=%s", (T,)); c.execute("delete from billing_payer where tenant_id=%s", (T,))
    c.execute("update tenant set billed_to='nobody' where id=%s", (T,)); c.execute("update entitlement set deep_lines=0, deep_answers_month=0 where tenant_id=%s", (T,)); c.commit()
print("TEST SUMMARY: %d of %d passed; the test company was put back" % (sum(out), len(out)))
sys.exit(0 if all(out) else 1)
