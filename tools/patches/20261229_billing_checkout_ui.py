#!/usr/bin/env python3
"""The Billing page gains its start button and the "waiting for confirmation" state. Coming back from Checkout is
not proof of payment: the page waits until the webhook has landed and our record says so.
Idempotent, anchor-checked; nothing is written if the anchor is missing."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = P.read_text()
if "vc-billing-start" in s:
    sys.exit("already applied")
A = '''          var st = el("p", d.runs ? null : "note", says); p.appendChild(st);
'''
B = '''          var st = el("p", d.runs ? null : "note", says); p.appendChild(st);
          if (d.state === "not_started") {
            if (route().sub === "waiting") {
              st.textContent = "Waiting for confirmation from Stripe. This usually takes a few seconds, and this page updates by itself. Nothing starts until Stripe confirms the payment.";
              var tries = (billingPage.tries = (billingPage.tries || 0) + 1);
              if (tries < 40) setTimeout(function () { if (p.isConnected && route().page === "billing" && route().sub === "waiting") { pane.textContent = ""; billingPage(); } }, 4000);
              else st.textContent = "Stripe has not confirmed a payment yet. If you paid, this page will show it once the confirmation arrives; you do not need to pay again. If you left the checkout before paying, start again below.";
              if (tries < 40) return;
            }
            p.appendChild(el("p", null, "VeroContext is $197 a month for one company in one market" + (d.setup_fee ? ", with a one-off set-up charge of $297" : "") + ". Payment is taken on Stripe's own page. You can cancel at any time and keep what you have paid for until the end of the month."));
            var start = el("button", "btn", d.checkout_sent ? "Open the checkout again" : "Start the subscription"), sm = el("p", "note"); start.type = "button"; start.id = "vc-billing-start";
            start.addEventListener("click", function () {
              start.disabled = true; sm.textContent = "";
              authed(function (t) { return call("/api/billing/checkout", { method: "POST", body: { tenant_id: c.id }, own: true }, t); }).then(function (x) {
                if (x.ok && x.data && x.data.go) { location.href = x.data.go; return; }
                start.disabled = false; sm.textContent = (x.data && x.data.message) || "The checkout could not be started. Nothing was charged."; });
            });
            p.appendChild(start); p.appendChild(sm);
          } else if (route().sub === "waiting") { billingPage.tries = 0; setRoute("billing", "", true); }
'''
if s.count(A) != 1:
    sys.exit("anchor found %d times, nothing written" % s.count(A))
P.write_text(s.replace(A, B)); print("applied")
