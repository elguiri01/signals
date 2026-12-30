#!/usr/bin/env python3
"""While a payment for added product lines is being taken the cart shows "Processing...". On success: a large green
circle with a white tick, held for two seconds, then back to the refreshed page. On failure: a red circle with an
X, what happened, a link to Stripe's invoice page, and a small X in the top right corner to close.
Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = P.read_text()
if "vc-pay-state" in s:
    sys.exit("already applied")
E = [('''        dlg.addEventListener("cancel", function () { setTimeout(function () { dlg.remove(); }, 0); });
        function head(t) {''', '''        var busy = false, after = null;                      // after: what to do when a result screen is closed
        dlg.addEventListener("cancel", function (e) { if (busy) { e.preventDefault(); return; } setTimeout(function () { dlg.remove(); if (after) after(); }, 0); });
        dlg.addEventListener("close", function () { if (busy && dlg.isConnected) dlg.showModal(); });   // a browser may close on Escape without asking: while a payment is in hand, open again
        function stage(kind, title, text, link) {
          dlg.textContent = ""; dlg.style.textAlign = "center"; dlg.style.outline = "none"; dlg.setAttribute("data-vc-pay-state", kind);
          var box = el("div"); box.id = "vc-pay-state"; box.setAttribute("role", "status"); box.setAttribute("aria-live", "assertive");
          if (kind !== "processing") {
            var ring = el("div", null, kind === "paid" ? "\\u2713" : "\\u2715"); ring.setAttribute("aria-hidden", "true");
            ring.style.cssText = "width:112px;height:112px;border-radius:50%;margin:10px auto 18px;display:grid;place-items:center;color:#fff;font:700 62px/1 system-ui,sans-serif;background:" + (kind === "paid" ? "#1E8E4E" : "#C0392B");
            box.appendChild(ring);
          }
          box.appendChild(el("h2", null, title)); if (text) box.appendChild(el("p", null, text));
          if (link) { var a = el("a", "btn", "Open Stripe's invoice page"); a.href = link; a.rel = "noopener"; a.target = "_blank"; a.id = "vc-pay-invoice"; box.appendChild(a); }
          dlg.appendChild(box);
          if (kind === "failed") {
            var x = el("button", null, "\\u2715"); x.type = "button"; x.id = "vc-pay-close"; x.setAttribute("aria-label", "Close"); x.title = "Close";
            x.style.cssText = "position:absolute;top:8px;right:10px;border:0;background:none;font:400 18px/1 system-ui,sans-serif;color:#607287;cursor:pointer;padding:6px";
            x.addEventListener("click", function () { shut(); if (after) after(); }); dlg.appendChild(x); x.focus();
          }
        }
        function head(t) {'''),
     ('''            yes.disabled = no.disabled = back.disabled = ack.disabled = true; dm.textContent = "Paying\\u2026";
            own("/api/billing/upgrade/confirm", { op: q.op, ack: true, due: q.due_today, monthly: q.monthly }).then(function (y) {
              shut();
              var good = y.ok && y.data && y.data.ok;
              rpcL("line_picker", { p_tenant: c.id }).then(function (r) {
                var text = good ? "Added and paid. " + money(q.due_today, q.currency) + " was charged today and " + money(q.monthly, q.currency) + " a month is added to the subscription. It is listed on Billing. Now tick the product lines to follow." : (y.data && y.data.message) || "Nothing was added and nothing was charged.";
                if (r.ok && r.data) draw(r.data, text); });
            });''', '''            yes.disabled = no.disabled = back.disabled = ack.disabled = true; busy = true;
            stage("processing", "Processing\\u2026", "Taking the payment. Please keep this page open.");
            own("/api/billing/upgrade/confirm", { op: q.op, ack: true, due: q.due_today, monthly: q.monthly }).then(function (y) {
              var good = !!(y.ok && y.data && y.data.ok), fresh = null;
              var text = good ? "Added and paid. " + money(q.due_today, q.currency) + " was charged today and " + money(q.monthly, q.currency) + " a month is added to the subscription. It is listed on Billing. Now tick the product lines to follow." : (y.data && y.data.message) || "Nothing was added and nothing was charged.";
              var back2 = function () { after = null; if (fresh) draw(fresh, text); else rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (r.ok && r.data) draw(r.data, text); }); };
              rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (r.ok && r.data) fresh = r.data; });
              busy = false;
              if (good) { stage("paid", "Paid", pl(q.add) + " added to your subscription."); busy = true; setTimeout(function () { busy = false; shut(); back2(); }, 2000); }
              else { after = back2; var un = !!(y.data && y.data.unpaid); stage("failed", un ? "The payment did not go through" : "Nothing was added", un ? "Nothing has been added. If you still want it, complete the payment on Stripe's invoice page." : text, y.data && y.data.pay_url); }
            });''')]
for a, b in E:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:60]))
    s = s.replace(a, b)
P.write_text(s); print("applied")
