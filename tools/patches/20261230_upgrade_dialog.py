#!/usr/bin/env python3
"""Buying an add-on becomes a deliberate act on its own screen. The price opens in a dialog that sits over the
page: what is being bought, for which company, the monthly amount, today's charge, an acknowledgement that must be
ticked, and a pay button that names the line and the amount. Cancel has the focus. The worker refuses a
confirmation without the acknowledgement or with amounts other than the ones shown. A payment that did not go
through stays in view. Billing lists every change to the plan with who made it. Idempotent, anchor-checked."""
import pathlib, sys
A = pathlib.Path(__file__).resolve().parents[2] / "app"
js, bj, html = (A / "app.js").read_text(), (A / "billing.js").read_text(), (A / "index.html").read_text()
if "vc-upgrade-dialog" in js:
    sys.exit("already applied")

def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written" % (name, s.count(a)))
    return s.replace(a, b)

# ---- worker
bj = once(bj, '''  return json({ ok: true, op: t.op, currency: pv.data.currency || u.price.currency, due_today: pv.data.amount_due, monthly: (u.price.unit_amount || 0) * t.add });   // every amount here is Stripe's''',
'''  const cur = pv.data.currency || u.price.currency, monthly = (u.price.unit_amount || 0) * t.add;
  const kept = await svc(env, cfg, "billing_upgrade_shown", { p_op: t.op, p_due: pv.data.amount_due, p_monthly: monthly, p_currency: cur, p_for: String(c.b.for || "").slice(0, 80) });
  if (!kept.ok) return json({ ok: false, message: "The price could not be recorded, so nothing can be bought just now. Nothing was charged." }, 500);
  return json({ ok: true, op: t.op, currency: cur, due_today: pv.data.amount_due, monthly });   // every amount here is Stripe's, and what was shown is on record''', "preview")
bj = once(bj, '''  if (!t || !t.subscription) return json({ ok: false, message: "That offer has expired. Nothing was charged. Please start again." }, 410);
  const u = await upgradeItem(env, t);''', '''  if (!t || !t.subscription) return json({ ok: false, message: "That offer has expired. Nothing was charged. Please start again." }, 410);
  if (c.b.ack !== true || t.shown_due === null || t.shown_due === undefined || Number(c.b.due) !== Number(t.shown_due) || Number(c.b.monthly) !== Number(t.shown_monthly))
    return json({ ok: false, message: "Nothing was charged. The price must be seen and agreed before anything is added: please look at it again." }, 409);
  const u = await upgradeItem(env, t);''', "confirm check")
bj = once(bj, '''    await svc(env, cfg, "billing_upgrade_done", { p_op: t.op, p_state: "failed", p_note: "payment not completed" });
    const inv = s.data.latest_invoice && typeof s.data.latest_invoice === "object" ? s.data.latest_invoice.hosted_invoice_url : null;
    return json({ ok: false, unpaid: true, pay_url: typeof inv === "string" && inv.startsWith("https://") ? inv : null,''', '''    const inv = s.data.latest_invoice && typeof s.data.latest_invoice === "object" ? s.data.latest_invoice.hosted_invoice_url : null, pay = typeof inv === "string" && inv.startsWith("https://") ? inv : null;
    await svc(env, cfg, "billing_upgrade_close", { p_op: t.op, p_state: "failed", p_extra: { note: "payment not completed", had: u.item.quantity - t.add, ...(pay ? { pay_url: pay } : {}) } });
    return json({ ok: false, unpaid: true, pay_url: pay,''', "confirm unpaid")
bj = once(bj, '''  await svc(env, cfg, "billing_upgrade_done", { p_op: t.op, p_state: "done", p_note: a.ok ? String(a.data) : "paid at Stripe; our copy will follow from the webhook" });''',
'''  await svc(env, cfg, "billing_upgrade_close", { p_op: t.op, p_state: "done", p_extra: { note: a.ok ? String(a.data) : "paid at Stripe; our copy will follow from the webhook", acknowledged: true } });''', "confirm done")

# ---- the picker
i, j = js.find("        function more(l) {\n"), js.find('''      rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (!p.isConnected)''')
if i < 0 or j < i or js.count("        function more(l) {\n") != 1:
    sys.exit("picker: anchors missing, nothing written")
MORE = r'''        if (d.unpaid && d.unpaid.pay_url) {
          var up = el("p", "note", "A payment for an add-on" + (d.unpaid.for ? " (" + d.unpaid.for + ")" : "") + " did not go through on " + day(d.unpaid.at) + ". Nothing was added. If you still want it, complete the payment on Stripe's invoice page; if not, there is nothing to do and nothing is owed. "); up.id = "vc-upgrade-unpaid";
          var ua = el("a", "btn small", "Open Stripe's invoice page"); ua.href = d.unpaid.pay_url; ua.rel = "noopener"; ua.target = "_blank"; up.appendChild(ua); p.appendChild(up);
        }
        function more(l) {
          var holds = "Your plan follows " + d.limit + " line" + (d.limit === 1 ? "" : "s") + " in depth. ";
          if (d.billed_to === "nobody") { msg.textContent = holds + "Untick one first, or ask us to add another."; return; }
          if (!d.pays) { msg.textContent = holds + "Untick one first, or ask " + (d.billed_to === "agency" ? "your agency" : "an admin of " + c.name) + " to add another."; return; }
          if (!d.can_buy) { msg.textContent = holds + "It cannot be added to just now: the subscription must be active, paid up and not set to end. See Billing."; return; }
          offer.appendChild(el("p", null, holds + "Following " + name(l.key) + " as well is a paid addition to your subscription. Nothing is bought here: the next screen shows the price and asks you to confirm."));
          var see = el("button", "btn small", "See the price"); see.type = "button"; see.id = "vc-upgrade-see"; offer.appendChild(see);
          see.addEventListener("click", function () {
            see.disabled = true;
            own("/api/billing/upgrade", { tenant_id: c.id, key: "vc_deep_line", add: 1, "for": name(l.key) }).then(function (x) {
              see.disabled = false;
              if (!x.ok || !x.data || !x.data.op) { msg.textContent = (x.data && x.data.message) || "The price could not be fetched. Nothing was charged."; return; }
              ask(l, x.data); });
          });
        }
        function ask(l, q) {
          var dlg = document.createElement("dialog"); dlg.className = "vcbuy"; dlg.id = "vc-upgrade-dialog";
          dlg.appendChild(el("div", "kicker", "A paid addition to your subscription"));
          dlg.appendChild(el("h2", null, "Add deep answer tracking for " + name(l.key) + "?"));
          dlg.appendChild(el("p", null, "This adds to the subscription of " + c.name + ". Nothing has been charged yet."));
          var tb = el("table", "spec");
          [["Added to the subscription", money(q.monthly, q.currency) + " a month" + (d.period_end ? ", from the next payment on " + day(d.period_end) : "")],
           ["Charged today, to the card on file", money(q.due_today, q.currency) + ", for the rest of this period"],
           ["What you get", (d.answers_month ? "About " + d.answers_month + " answers a month" : "A much larger set of questions") + " about " + name(l.key) + ", starting today"],
           ["Lines followed in depth after this", String(d.limit + 1)]].forEach(function (r) { var tr = el("tr"); tr.appendChild(el("th", null, r[0])); tr.appendChild(el("td", null, r[1])); tb.appendChild(tr); });
          dlg.appendChild(tb);
          dlg.appendChild(el("p", "hint", "To remove it later, tell us. It then stops at the end of the month you have paid for. A payment already made is not refunded."));
          var lab = el("label", "sfield"), ack = document.createElement("input"); ack.type = "checkbox"; ack.id = "vc-upgrade-ack"; lab.style.display = "table"; lab.appendChild(ack);
          lab.appendChild(document.createTextNode(" I am adding " + money(q.monthly, q.currency) + " a month to this subscription and paying " + money(q.due_today, q.currency) + " today.")); dlg.appendChild(lab);
          var bar = el("div"), no = el("button", "btn ghost", "Cancel, add nothing"), yes = el("button", "btn", "Pay " + money(q.due_today, q.currency) + " and add " + name(l.key)), dm = el("p", "note");
          no.type = yes.type = "button"; yes.id = "vc-upgrade-confirm"; no.id = "vc-upgrade-cancel"; yes.disabled = true; bar.style.display = "flex"; bar.style.justifyContent = "space-between"; bar.style.marginTop = "18px";
          ack.addEventListener("change", function () { yes.disabled = !ack.checked; });
          var shut = function () { try { dlg.close(); } catch (e) {} dlg.remove(); };
          no.addEventListener("click", function () { shut(); offer.textContent = ""; msg.textContent = "Nothing was added and nothing was charged."; });
          dlg.addEventListener("cancel", function () { offer.textContent = ""; msg.textContent = "Nothing was added and nothing was charged."; setTimeout(function () { dlg.remove(); }, 0); });
          yes.addEventListener("click", function () {
            if (!ack.checked) return;
            yes.disabled = no.disabled = ack.disabled = true; dm.textContent = "Paying\u2026";
            own("/api/billing/upgrade/confirm", { op: q.op, ack: true, due: q.due_today, monthly: q.monthly }).then(function (y) {
              shut();
              if (y.ok && y.data && y.data.ok) {
                rpcL("set_deep_line", { p_tenant: c.id, p_line: l.key, p_on: true }).then(function (r) {
                  if (r.ok && r.data) draw(r.data, "Added and paid. " + name(l.key) + " is now followed in depth. " + money(q.due_today, q.currency) + " was charged today and " + money(q.monthly, q.currency) + " a month is added to the subscription. It is listed on Billing.");
                  else rpcL("line_picker", { p_tenant: c.id }).then(function (r2) { if (r2.ok && r2.data) draw(r2.data, "Added and paid. Stripe's confirmation is still on its way: tick " + name(l.key) + " again in a moment."); }); });
                return; }
              rpcL("line_picker", { p_tenant: c.id }).then(function (r3) { if (r3.ok && r3.data) draw(r3.data, (y.data && y.data.message) || "Nothing was added and nothing was charged."); else msg.textContent = (y.data && y.data.message) || "Nothing was added and nothing was charged."; });
            });
          });
          bar.appendChild(no); bar.appendChild(yes); dlg.appendChild(bar); dlg.appendChild(dm);
          document.body.appendChild(dlg); dlg.showModal(); no.focus();
        }
      }
'''
js = js[:i] + MORE + js[j:]
# ---- Billing: what was added, by whom
js = once(js, '''        var pick = el("a", "btn small", "Choose the lines followed in depth");''', '''        if (d.payer) rpcB("billing_changes", { p_tenant: c.id }).then(function (rc) {
          var rows = rc.ok && rc.data || []; if (!rows.length || !p.isConnected) return;
          var cash = function (v, cur) { return v === null || v === undefined ? "" : (String(cur).toLowerCase() === "usd" ? "$" : String(cur || "").toUpperCase() + " ") + (Number(v) / 100).toFixed(2); };
          var box2 = el("div"); box2.id = "vc-billing-changes"; box2.appendChild(el("h2", null, "Additions to your plan"));
          var t2 = el("table", "spec"), h2 = el("tr"); ["When", "What", "A month", "Charged then", "Confirmed by", ""].forEach(function (x) { h2.appendChild(el("th", null, x)); }); t2.appendChild(h2);
          rows.forEach(function (x) { var tr = el("tr"); [new Date(x.at).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }), "Deep answer tracking" + (x["for"] ? ", " + x["for"] : ""), cash(x.monthly, x.currency), x.paid ? cash(x.due, x.currency) : "", x.by || "", x.paid ? "Paid" : "Payment did not go through. Nothing was added."].forEach(function (v) { tr.appendChild(el("td", null, v)); }); t2.appendChild(tr); });
          box2.appendChild(t2); p.appendChild(box2); });
        var pick = el("a", "btn small", "Choose the lines followed in depth");''', "billing changes")
html = once(html, "table.spec { border-collapse:collapse;", "dialog.vcbuy { width:min(36em, calc(100vw - 32px)); border:1px solid var(--line); border-top:4px solid var(--amber); padding:26px 28px; background:#fff; color:var(--ink); } dialog.vcbuy::backdrop { background:rgba(16,41,65,.6); } dialog.vcbuy h2 { margin:6px 0 10px; } dialog.vcbuy table.spec th { width:46%; font-weight:600; }\ntable.spec { border-collapse:collapse;", "css")
(A / "app.js").write_text(js); (A / "billing.js").write_text(bj); (A / "index.html").write_text(html); print("applied")
