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
out = []
say = lambda n, ok, d="": out.append(ok) or print(("  ok    " if ok else "  FAIL  ") + n + ((" | " + str(d)[:200]) if d and not ok else ""))
try:
    c.execute("update tenant set billed_to='company' where id=%s", (T,))
    p_ = c.execute("insert into billing_payer (kind, tenant_id, stripe_customer_id) values ('company', %s, 'cus_dialogcheck') returning id", (T,)).fetchone()[0]
    c.execute("insert into billing_subscription (tenant_id, payer_id, status, read_at, stripe_subscription_id, current_period_end, items) values (%s,%s,'active',now(),'sub_dialogcheck', now() + interval '30 days', '{\"vc_company_monthly\": 1}')", (T, p_))
    c.execute("update entitlement set deep_lines=0, deep_answers_month=800 where tenant_id=%s", (T,)); c.commit()
    sess = selftest.session(selftest.PEOPLE["admin"]); calls = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
        def stand(route):
            calls.append((route.request.url.split("/api/")[1], route.request.post_data_json))
            if route.request.url.endswith("/upgrade"): route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "op": "00000000-0000-4000-8000-000000000001", "currency": "usd", "due_today": 7896, "monthly": 7900}))
            else: route.fulfill(status=402, content_type="application/json", body=json.dumps({"ok": False, "unpaid": True, "pay_url": "https://invoice.stripe.com/i/test", "message": "The payment did not go through, so nothing has been added. You can complete it on Stripe's invoice page."}))
        pg.route("**/api/billing/**", stand)
        pg.goto(base + "#access_token=%s&refresh_token=%s&expires_in=3600" % (sess["access_token"], sess["refresh_token"])); pg.wait_for_selector(".side-nav .nav-item", timeout=30000)
        items = [" ".join(x.split()) for x in pg.locator(".side-nav .nav-item").all_inner_texts()]
        say("Set-up is second in the menu, under Home", items[:2] == ["Home", "Set-up"], items[:4])
        pg.goto(base + "#/set-up/lines"); pg.wait_for_selector("#vc-line-picker input[type=checkbox]", timeout=20000)
        box = pg.locator("#vc-line-picker input[type=checkbox]").first; box.click(); pg.wait_for_selector("#vc-upgrade-see")
        say("ticking a line beyond the plan buys nothing: it offers to show the price", not calls and not box.is_checked() and "Nothing is bought here" in pg.locator("#vc-line-picker").inner_text())
        pg.locator("#vc-upgrade-see").click(); pg.wait_for_selector("#vc-upgrade-dialog[open]")
        d = pg.locator("#vc-upgrade-dialog"); txt = d.inner_text()
        say("the price opens in a dialog over the page, naming the line, the company and both amounts", all(w in txt for w in ("Hoists", "Testwell", "$79.00 a month", "$78.96", "Nothing has been charged yet")), txt[:300])
        say("the pay button is off until the acknowledgement is ticked, and Cancel has the focus", pg.locator("#vc-upgrade-confirm").is_disabled() and pg.evaluate("document.activeElement.id") == "vc-upgrade-cancel")
        say("the page behind cannot be clicked while it is open", pg.evaluate("(() => { const r = document.querySelector('#vc-line-picker input').getBoundingClientRect(); const e = document.elementFromPoint(r.x + 3, r.y + 3); return !!e && !!e.closest('dialog') || e === document.querySelector('dialog') || (e && e.tagName === 'DIALOG') || !e || !e.closest('#vc-line-picker'); })()"))
        pg.keyboard.press("Enter"); pg.wait_for_timeout(600)
        say("pressing Enter cancels: nothing is sent", len(calls) == 1 and pg.locator("#vc-upgrade-dialog").count() == 0 and "Nothing was added" in pg.locator("#vc-line-picker").inner_text(), calls)
        pg.locator("#vc-line-picker input[type=checkbox]").first.click(); pg.locator("#vc-upgrade-see").click(); pg.wait_for_selector("#vc-upgrade-dialog[open]")
        pg.locator("#vc-upgrade-ack").check(); say("ticking the acknowledgement turns the pay button on, and it names the amount and the line", pg.locator("#vc-upgrade-confirm").is_enabled() and pg.locator("#vc-upgrade-confirm").inner_text() == "Pay $78.96 and add Hoists", pg.locator("#vc-upgrade-confirm").inner_text())
        pg.locator("#vc-upgrade-confirm").click(); pg.wait_for_timeout(2500)
        sent = calls[-1]
        say("confirming sends the acknowledgement and the two amounts shown", sent[0] == "billing/upgrade/confirm" and sent[1].get("ack") is True and sent[1].get("due") == 7896 and sent[1].get("monthly") == 7900, sent)
        say("a failed payment closes the dialog and says nothing was added", pg.locator("#vc-upgrade-dialog").count() == 0 and "did not go through" in pg.locator("#vc-line-picker").inner_text(), pg.locator("#vc-line-picker").inner_text()[-200:])
        say("no error in the browser", not errs, errs)
        b.close()
finally:
    c.rollback(); c.execute("delete from billing_operation where tenant_id=%s", (T,)); c.execute("delete from billing_subscription where tenant_id=%s", (T,)); c.execute("delete from billing_payer where tenant_id=%s", (T,))
    c.execute("update tenant set billed_to='nobody' where id=%s", (T,)); c.execute("update entitlement set deep_lines=0, deep_answers_month=0 where tenant_id=%s", (T,)); c.commit()
print("TEST SUMMARY: %d of %d passed; the test company was put back" % (sum(out), len(out)))
sys.exit(0 if all(out) else 1)
