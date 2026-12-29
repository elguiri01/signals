#!/usr/bin/env python3
"""The line picker on the Set-up page, and the two worker routes behind "add to the plan": Stripe's own preview of
the charge, then the change itself. The change is sent so that it is NOT applied if the card fails. Nothing is
switched on until Stripe says paid. Idempotent, anchor-checked; nothing is written if any anchor is missing."""
import json, pathlib, re, sys
A = pathlib.Path(__file__).resolve().parents[2] / "app"
js, bj = (A / "app.js").read_text(), (A / "billing.js").read_text()
if "function linePicker" in js:
    sys.exit("already applied")

def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written" % (name, s.count(a)))
    return s.replace(a, b)

ROUTES = r'''// Adding to the plan. Two steps, both read back from the database AS THE CALLER, so only the person who started
// an upgrade, and only while they are still the payer of a plan that can be added to, can see its price or confirm it.
async function upgradeItem(env, t) {
  const s = await stripe(env, "GET", "/v1/subscriptions/" + t.subscription);
  const pr = await stripe(env, "GET", "/v1/prices?active=true&lookup_keys[]=" + encodeURIComponent(t.key));
  const price = ((pr.data || {}).data || [])[0];
  if (!s.ok || !s.data || s.data.id !== t.subscription || s.data.livemode || !pr.ok || !price) return null;
  const have = ((s.data.items || {}).data || []).find((i) => (i.price || {}).id === price.id);
  const item = { price: price.id, quantity: (have ? Number(have.quantity) || 0 : 0) + t.add };
  if (have) item.id = have.id;
  return { item, price };
}
async function callerOp(req, env, cfg) {
  if ((req.headers.get("origin") || "") !== cfg.ORIGIN) return { no: json({ ok: false }, 403) };
  if (!sandbox(env)) return { no: json({ ok: false, message: "Billing is not switched on yet." }, 503) };
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return { no: json({ ok: false, message: "Please sign in again." }, 401) };
  let b;
  try { b = await req.json(); } catch { return { no: json({ ok: false, message: "Bad request." }, 400) }; }
  return { token, b };
}
async function upgradePreview(req, env, cfg) {
  const c = await callerOp(req, env, cfg); if (c.no) return c.no;
  if (!/^[0-9a-f-]{36}$/.test(String(c.b.tenant_id || "")) || typeof c.b.key !== "string") return json({ ok: false, message: "Bad request." }, 400);
  const r = await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_begin", { p_tenant: c.b.tenant_id, p_key: c.b.key, p_add: Number(c.b.add) || 1 });
  if (!r.ok || typeof r.data !== "string") {
    const m = String((r.data || {}).message || "");
    return json({ ok: false, message: /cannot be added to just now/.test(m) ? "The plan cannot be added to just now. The subscription must be active, paid up and not set to end." : "Adding to this company's plan is not yours to do." }, /just now/.test(m) ? 409 : 403);
  }
  const t = (await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_mine", { p_op: r.data })).data;
  if (!t || !t.subscription) return json({ ok: false, message: "The plan cannot be added to just now." }, 409);
  const u = await upgradeItem(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const pv = await stripe(env, "POST", "/v1/invoices/create_preview", { subscription: t.subscription, subscription_details: { items: [u.item], proration_behavior: "always_invoice", proration_date: t.proration_date } });
  if (!pv.ok || !pv.data || typeof pv.data.amount_due !== "number") return json({ ok: false, message: "Stripe could not work out the charge. Nothing was charged." }, 502);
  return json({ ok: true, op: t.op, currency: pv.data.currency || u.price.currency, due_today: pv.data.amount_due, monthly: (u.price.unit_amount || 0) * t.add });   // every amount here is Stripe's
}
async function upgradeConfirm(req, env, cfg) {
  const c = await callerOp(req, env, cfg); if (c.no) return c.no;
  if (!/^[0-9a-f-]{36}$/.test(String(c.b.op || ""))) return json({ ok: false, message: "Bad request." }, 400);
  const t = (await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_mine", { p_op: c.b.op })).data;
  if (!t || !t.subscription) return json({ ok: false, message: "That offer has expired. Nothing was charged. Please start again." }, 410);
  const u = await upgradeItem(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const s = await stripe(env, "POST", "/v1/subscriptions/" + t.subscription, { items: [u.item], proration_behavior: "always_invoice", payment_behavior: "pending_if_incomplete", proration_date: t.proration_date, expand: ["latest_invoice"] }, "vc-upgrade-" + t.op);
  if (!s.ok || !s.data || s.data.id !== t.subscription) return json({ ok: false, message: "Stripe did not make the change. Nothing was charged." }, 502);
  if (s.data.pending_update) {                       // the card failed or the bank wants a confirmation: the change is NOT applied
    await svc(env, cfg, "billing_upgrade_done", { p_op: t.op, p_state: "failed", p_note: "payment not completed" });
    const inv = s.data.latest_invoice && typeof s.data.latest_invoice === "object" ? s.data.latest_invoice.hosted_invoice_url : null;
    return json({ ok: false, unpaid: true, pay_url: typeof inv === "string" && inv.startsWith("https://") ? inv : null, message: "The payment did not go through, so nothing has been added. You can complete it on Stripe's invoice page." }, 402);
  }
  const a = await svc(env, cfg, "billing_apply", { p_event: null, p_type: "upgrade", p_sub: s.data });
  await svc(env, cfg, "billing_upgrade_done", { p_op: t.op, p_state: "done", p_note: a.ok ? String(a.data) : "paid at Stripe; our copy will follow from the webhook" });
  return json({ ok: true, applied: a.ok && a.data === "applied" });
}

// 3. Hearing from Stripe.'''
bj = once(bj, "// 3. Hearing from Stripe.", ROUTES, "billing.js routes")
bj = once(bj, '''  if (p === "/api/billing/portal" && req.method === "POST") return portalBegin(req, env, cfg);''', '''  if (p === "/api/billing/portal" && req.method === "POST") return portalBegin(req, env, cfg);
  if (p === "/api/billing/upgrade" && req.method === "POST") return upgradePreview(req, env, cfg);
  if (p === "/api/billing/upgrade/confirm" && req.method === "POST") return upgradeConfirm(req, env, cfg);''', "billing.js table")

PICKER = r'''
    function linePicker(host) {
      var rpcL = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var own = function (path, body) { return authed(function (tk) { return call(path, { method: "POST", body: body, own: true }, tk); }); };
      var name = function (k) { var s = String(k).replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };
      var money = function (cents, cur) { return (String(cur).toLowerCase() === "usd" ? "$" : String(cur).toUpperCase() + " ") + (cents / 100).toFixed(2); };
      var day = function (t) { return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long" }); };
      var p = el("div", "panel"); p.id = "vc-line-picker"; host.appendChild(p);
      function draw(d, said) {
        p.textContent = ""; p.appendChild(el("h2", null, "Lines followed in depth"));
        var lines = d.lines || [], msg = el("p", "note", said || ""), offer = el("div");
        p.appendChild(el("p", "hint", "Every company gets the weekly check of what AI assistants say about it. A line followed in depth gets its own, much larger set of questions" + (d.answers_month ? ", about " + d.answers_month + " answers a month," : "") + " so you can see how that line is described over time and who is named beside it."));
        if (!lines.length) { p.appendChild(el("p", "empty", "Your lines appear here once the first step of set-up, what you sell, has been accepted.")); return; }
        p.appendChild(el("p", null, d.limit ? "Your plan follows " + d.limit + " line" + (d.limit === 1 ? "" : "s") + " in depth. " + d.used + " chosen." : "Your plan does not yet include a line followed in depth."));
        var list = el("div", "people");
        lines.forEach(function (l) {
          var row = el("label", "sfield"), cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!l.deep; cb.disabled = !d.may; cb.setAttribute("data-line", l.key);
          row.style.display = "block"; row.appendChild(cb); row.appendChild(document.createTextNode(" " + name(l.key)));
          if (l.deep && l.starts_on && new Date(l.starts_on) > new Date()) row.appendChild(el("span", "hint", " Starts at the monthly run on " + day(l.starts_on) + "."));
          else if (!l.deep && l.was) row.appendChild(el("span", "hint", " Followed until " + day(l.was) + ". Its history is kept."));
          cb.addEventListener("change", function () {
            msg.textContent = ""; offer.textContent = "";
            if (cb.checked && d.used >= d.limit) { cb.checked = false; more(l); return; }
            cb.disabled = true;
            rpcL("set_deep_line", { p_tenant: c.id, p_line: l.key, p_on: cb.checked }).then(function (r) {
              if (!r.ok || !r.data) { cb.disabled = false; cb.checked = !cb.checked; msg.textContent = fail(r, "That could not be saved."); return; }
              draw(r.data, cb.checked ? "" : name(l.key) + " is no longer followed in depth. What was gathered is kept. A line you tick in its place starts at the next monthly run, because a trend needs the same questions asked over time."); });
          });
          list.appendChild(row);
        });
        p.appendChild(list); p.appendChild(offer); p.appendChild(msg);
        if (!d.may) p.appendChild(el("p", "hint", "An admin of " + c.name + " chooses the lines."));
        function more(l) {
          if (d.billed_to === "nobody") { msg.textContent = "Your plan follows " + d.limit + " line" + (d.limit === 1 ? "" : "s") + " in depth. Untick one first, or ask us to add another."; return; }
          if (!d.pays) { msg.textContent = "Your plan follows " + d.limit + " line" + (d.limit === 1 ? "" : "s") + " in depth. Untick one first, or ask " + (d.billed_to === "agency" ? "your agency" : "an admin of " + c.name) + " to add another."; return; }
          if (!d.can_buy) { msg.textContent = "Your plan follows " + d.limit + " line" + (d.limit === 1 ? "" : "s") + " in depth. It cannot be added to just now: the subscription must be active, paid up and not set to end. See Billing."; return; }
          offer.appendChild(el("p", null, "Your plan follows " + d.limit + " line" + (d.limit === 1 ? "" : "s") + " in depth. To follow " + name(l.key) + " as well, add deep answer tracking for one more line. Nothing is charged until you have seen the price and confirmed."));
          var see = el("button", "btn small", "See the price"); see.type = "button"; see.id = "vc-upgrade-see"; offer.appendChild(see);
          see.addEventListener("click", function () {
            see.disabled = true;
            own("/api/billing/upgrade", { tenant_id: c.id, key: "vc_deep_line", add: 1 }).then(function (x) {
              if (!x.ok || !x.data || !x.data.op) { see.disabled = false; msg.textContent = (x.data && x.data.message) || "The price could not be fetched. Nothing was charged."; return; }
              var q = x.data; offer.textContent = "";
              offer.appendChild(el("p", null, "Deep answer tracking for " + name(l.key) + ": " + money(q.monthly, q.currency) + " a month, added to your subscription. Charged to your card today for the rest of this period: " + money(q.due_today, q.currency) + ". The first full run starts today and its results arrive over the following days."));
              var yes = el("button", "btn", "Confirm and pay " + money(q.due_today, q.currency)), no = el("button", "btn ghost", "Cancel"); yes.type = no.type = "button"; yes.id = "vc-upgrade-confirm";
              no.addEventListener("click", function () { offer.textContent = ""; });
              yes.addEventListener("click", function () {
                yes.disabled = no.disabled = true;
                own("/api/billing/upgrade/confirm", { op: q.op }).then(function (y) {
                  if (y.ok && y.data && y.data.ok) {
                    rpcL("set_deep_line", { p_tenant: c.id, p_line: l.key, p_on: true }).then(function (r) {
                      if (r.ok && r.data) draw(r.data, "Added and paid. " + name(l.key) + " is now followed in depth.");
                      else rpcL("line_picker", { p_tenant: c.id }).then(function (r2) { if (r2.ok && r2.data) draw(r2.data, "Paid. Stripe's confirmation is still on its way: tick " + name(l.key) + " again in a moment."); }); });
                    return; }
                  offer.textContent = ""; msg.textContent = (y.data && y.data.message) || "Nothing was added and nothing was charged.";
                  if (y.data && y.data.pay_url) { var a = el("a", "btn small", "Open Stripe's invoice page"); a.href = y.data.pay_url; a.rel = "noopener"; a.target = "_blank"; offer.appendChild(a); }
                });
              });
              offer.appendChild(yes); offer.appendChild(no);
            });
          });
        }
      }
      rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (!p.isConnected) return; if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "The lines could not be loaded."))); return; } draw(r.data); });
    }
'''
js = once(js, "    function setupPage() {\n", PICKER.strip("\n") + "\n    function setupPage() {\n", "picker")
js = once(js, '''      var box = el("div"); pane.appendChild(box); box.appendChild(el("p", "empty", "Loading\\u2026")); var timer = null;
      var rpc = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var CN = {''', '''      var box = el("div"); pane.appendChild(box); box.appendChild(el("p", "empty", "Loading\\u2026")); var timer = null;
      var deepHost = el("div"); pane.appendChild(deepHost); linePicker(deepHost);
      var rpc = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var CN = {''', "set-up page")
m = re.search(r'var HELP = (\[.*?\n\s*\]);', js, re.S)
H = json.loads(m.group(1)); e = [h for h in H if h["slug"] == "set-up"]
if len(e) != 1:
    sys.exit("help: no set-up entry, nothing written")
last = e[0]["notes"][-1]
add = ["At the foot of the page, Lines followed in depth lists every line. Tick the ones to follow in depth, up to the number your plan holds.",
       "Ticking one more than your plan holds offers to add it. You see the monthly price and what is charged today, as Stripe works them out, before anything is charged.",
       "Unticking a line stops it and keeps what was gathered. A line ticked in its place starts at the next monthly run."]
old = json.dumps(last, ensure_ascii=True)
if js.count(old) != 1:
    sys.exit("help: the last note of Set-up is not unique, nothing written")
ind = re.search(r'\n( *)' + re.escape(old), js).group(1)
js = js.replace(old, old + "".join(",\n" + ind + json.dumps(a, ensure_ascii=True) for a in add))
json.loads(re.search(r'var HELP = (\[.*?\n\s*\]);', js, re.S).group(1))
(A / "app.js").write_text(js); (A / "billing.js").write_text(bj); print("applied")
