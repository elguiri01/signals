#!/usr/bin/env python3
"""Adding product lines to a subscription becomes a cart, apart from choosing which are followed. A button under
the description opens it: how many, Stripe's price for that many, an acknowledgement, pay once. Ticking a product
line never buys anything. The words become "product lines" everywhere a customer reads them.
Idempotent, anchor-checked; nothing is written if any anchor is missing."""
import json, pathlib, re, sys
A = pathlib.Path(__file__).resolve().parents[2] / "app"
js, bj = (A / "app.js").read_text(), (A / "billing.js").read_text()
if "vc-cart-open" in js:
    sys.exit("already applied")

def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written" % (name, s.count(a)))
    return s.replace(a, b)

def between(s, start, end, new, name):
    i, j = s.find(start), s.find(end)
    if i < 0 or j <= i or s.count(start) != 1 or s.count(end) != 1:
        sys.exit("%s: anchors missing, nothing written" % name)
    return s[:i] + new + s[j:]

# ---- worker: a cart of n product lines is packs of three and the rest singly
bj = between(bj, "async function upgradeItem(env, t) {", "async function callerOp(req, env, cfg) {", r'''async function upgradeItems(env, t) {
  const s = await stripe(env, "GET", "/v1/subscriptions/" + t.subscription);
  const pr = await stripe(env, "GET", "/v1/prices?active=true&lookup_keys[]=vc_deep_line&lookup_keys[]=vc_deep_line_3");
  if (!s.ok || !s.data || s.data.id !== t.subscription || s.data.livemode || !pr.ok) return null;
  const by = {}; for (const p of ((pr.data || {}).data || [])) by[p.lookup_key] = p;
  const items = []; let monthly = 0, currency = null;
  for (const [key, n] of [["vc_deep_line_3", t.packs], ["vc_deep_line", t.singles]]) {
    if (!n) continue;
    const price = by[key]; if (!price) return null;
    const have = ((s.data.items || {}).data || []).find((i) => (i.price || {}).id === price.id);
    const item = { price: price.id, quantity: (have ? Number(have.quantity) || 0 : 0) + n };
    if (have) item.id = have.id;
    items.push(item); monthly += (price.unit_amount || 0) * n; currency = price.currency;
  }
  return items.length ? { items, monthly, currency } : null;
}
''', "worker items")
bj = once(bj, '''  if (!/^[0-9a-f-]{36}$/.test(String(c.b.tenant_id || "")) || typeof c.b.key !== "string") return json({ ok: false, message: "Bad request." }, 400);
  const r = await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_begin", { p_tenant: c.b.tenant_id, p_key: c.b.key, p_add: Number(c.b.add) || 1 });''', '''  const n = Number(c.b.add);
  if (!/^[0-9a-f-]{36}$/.test(String(c.b.tenant_id || "")) || !Number.isInteger(n) || n < 1 || n > 99) return json({ ok: false, message: "Bad request." }, 400);
  const r = await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_begin", { p_tenant: c.b.tenant_id, p_key: "deep_lines", p_add: n });''', "worker begin")
bj = once(bj, '''    if (/bought a moment ago/.test(m)) return''', '''    if (/^too many/.test(m)) return json({ ok: false, message: "That is more product lines than you have left to follow in depth. Nothing was charged." }, 409);
    if (/bought a moment ago/.test(m)) return''', "worker too many")
bj = once(bj, '''  const u = await upgradeItem(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const pv = await stripe(env, "POST", "/v1/invoices/create_preview", { subscription: t.subscription, subscription_details: { items: [u.item], proration_behavior: "always_invoice", proration_date: t.proration_date } });''', '''  const u = await upgradeItems(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const pv = await stripe(env, "POST", "/v1/invoices/create_preview", { subscription: t.subscription, subscription_details: { items: u.items, proration_behavior: "always_invoice", proration_date: t.proration_date } });''', "worker preview")
bj = once(bj, '''  const cur = pv.data.currency || u.price.currency, monthly = (u.price.unit_amount || 0) * t.add;
  const kept = await svc(env, cfg, "billing_upgrade_shown", { p_op: t.op, p_due: pv.data.amount_due, p_monthly: monthly, p_currency: cur, p_for: String(c.b.for || "").slice(0, 80) });''', '''  const cur = pv.data.currency || u.currency, monthly = u.monthly;
  const kept = await svc(env, cfg, "billing_upgrade_shown", { p_op: t.op, p_due: pv.data.amount_due, p_monthly: monthly, p_currency: cur, p_for: t.add + " product line" + (t.add === 1 ? "" : "s") });''', "worker shown")
bj = once(bj, '''  return json({ ok: true, op: t.op, currency: cur, due_today: pv.data.amount_due, monthly });''', '''  return json({ ok: true, op: t.op, add: t.add, packs: t.packs, singles: t.singles, currency: cur, due_today: pv.data.amount_due, monthly });''', "worker preview answer")
bj = once(bj, '''  const u = await upgradeItem(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const s = await stripe(env, "POST", "/v1/subscriptions/" + t.subscription, { items: [u.item],''', '''  const u = await upgradeItems(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const s = await stripe(env, "POST", "/v1/subscriptions/" + t.subscription, { items: u.items,''', "worker confirm")
bj = once(bj, '''{ note: "payment not completed", had: u.item.quantity - t.add, ...(pay ? { pay_url: pay } : {}) }''', '''{ note: "payment not completed", ...(pay ? { pay_url: pay } : {}) }''', "worker unpaid")

# ---- the page
PICKER = r'''    function linePicker(host) {
      var rpcL = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var own = function (path, body) { return authed(function (tk) { return call(path, { method: "POST", body: body, own: true }, tk); }); };
      var name = function (k) { var s = String(k).replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };
      var money = function (cents, cur) { return (String(cur).toLowerCase() === "usd" ? "$" : String(cur).toUpperCase() + " ") + (cents / 100).toFixed(2); };
      var day = function (t) { return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long" }); };
      var pl = function (n) { return n + " product line" + (n === 1 ? "" : "s"); };
      var p = el("div", "panel"); p.id = "vc-line-picker"; host.appendChild(p);
      function draw(d, said) {
        p.textContent = ""; p.appendChild(el("h2", null, "Product lines followed in depth"));
        if (said && /^Added and paid/.test(said)) { p.style.pointerEvents = "none"; p.setAttribute("data-vc-picker-settle", "1"); setTimeout(function () { p.style.pointerEvents = ""; p.removeAttribute("data-vc-picker-settle"); }, 2000); }
        var lines = d.lines || [], msg = el("p", "note", said || "");
        p.appendChild(el("p", "hint", "Every company gets the weekly check of what AI assistants say about it. A product line followed in depth gets its own, much larger set of questions" + (d.answers_month ? ", about " + d.answers_month + " answers a month," : "") + " so you can see how that product line is described over time and who is named beside it."));
        if (!lines.length) { p.appendChild(el("p", "empty", "Your product lines appear here once the first step of set-up, what you sell, has been accepted.")); return; }
        p.appendChild(el("p", null, d.limit ? "Your plan follows " + pl(d.limit) + " in depth. " + d.used + " chosen." : "Your plan does not yet include a product line followed in depth."));
        if (d.billed_to !== "nobody" && d.pays && d.room > 0) {
          var add = el("button", "btn small", "Add product lines to your subscription"); add.type = "button"; add.id = "vc-cart-open"; add.disabled = !d.can_buy; p.appendChild(add);
          p.appendChild(el("p", "hint", d.can_buy ? "A paid addition. You choose how many and see the price before anything is charged. You choose which product lines afterwards, below." : "The plan cannot be added to just now: the subscription must be active, paid up and not set to end. See Billing."));
          add.addEventListener("click", function () { cart(d); });
        }
        if (d.unpaid && d.unpaid.pay_url) {
          var up = el("p", "note", "A payment for an addition" + (d.unpaid["for"] ? " (" + d.unpaid["for"] + ")" : "") + " did not go through on " + day(d.unpaid.at) + ". Nothing was added. If you still want it, complete the payment on Stripe's invoice page. If not, there is nothing to do and nothing is owed. "); up.id = "vc-upgrade-unpaid";
          var ua = el("a", "btn small", "Open Stripe's invoice page"); ua.href = d.unpaid.pay_url; ua.rel = "noopener"; ua.target = "_blank"; up.appendChild(ua); p.appendChild(up);
        }
        p.appendChild(el("h2", null, "Which product lines"));
        var list = el("div", "people");
        lines.forEach(function (l) {
          var row = el("label", "sfield"), cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!l.deep; cb.disabled = !d.may; cb.setAttribute("data-line", l.key);
          row.style.display = "table"; row.appendChild(cb); row.appendChild(document.createTextNode(" " + name(l.key)));
          if (l.deep && l.starts_on && new Date(l.starts_on) > new Date()) row.appendChild(el("span", "hint", " Starts at the monthly run on " + day(l.starts_on) + "."));
          else if (!l.deep && l.was) row.appendChild(el("span", "hint", " Followed until " + day(l.was) + ". Its history is kept."));
          cb.addEventListener("change", function () {
            msg.textContent = "";
            if (cb.checked && d.used >= d.limit) {                 // ticking never buys anything
              cb.checked = false;
              var holds = d.limit ? "Your plan follows " + pl(d.limit) + " in depth and " + (d.used === 1 ? "1 is" : d.used + " are") + " already chosen. " : "Your plan does not yet include a product line followed in depth. ";
              msg.textContent = holds + (d.billed_to === "nobody" ? "Ask us to add one." : !d.pays ? "Ask " + (d.billed_to === "agency" ? "your agency" : "an admin of " + c.name) + " to add one to the subscription." : (d.limit ? "Untick one, or use " : "Use ") + "\"Add product lines to your subscription\" above.");
              return; }
            cb.disabled = true;
            rpcL("set_deep_line", { p_tenant: c.id, p_line: l.key, p_on: cb.checked }).then(function (r) {
              if (!r.ok || !r.data) { cb.disabled = false; cb.checked = !cb.checked; msg.textContent = fail(r, "That could not be saved."); return; }
              draw(r.data, cb.checked ? "" : name(l.key) + " is no longer followed in depth. What was gathered is kept. A product line you tick in its place starts at the next monthly run, because a trend needs the same questions asked over time."); });
          });
          list.appendChild(row);
        });
        p.appendChild(list); p.appendChild(msg);
        if (!d.may) p.appendChild(el("p", "hint", "An admin of " + c.name + " chooses the product lines."));
      }
      // The cart: how many, then Stripe's price for that many, then an acknowledgement, then one payment.
      function cart(d) {
        var dlg = document.createElement("dialog"); dlg.className = "vcbuy"; dlg.id = "vc-upgrade-dialog";
        var shut = function () { try { dlg.close(); } catch (e) {} dlg.remove(); };
        dlg.addEventListener("cancel", function () { setTimeout(function () { dlg.remove(); }, 0); });
        function head(t) { dlg.textContent = ""; dlg.appendChild(el("div", "kicker", "A paid addition to your subscription")); dlg.appendChild(el("h2", null, t)); }
        function bar(left, right) { var b = el("div"); b.style.display = "flex"; b.style.justifyContent = "space-between"; b.style.marginTop = "18px"; b.appendChild(left); b.appendChild(right); dlg.appendChild(b); }
        function howMany(n0, note) {
          head("Add product lines to follow in depth");
          dlg.appendChild(el("p", null, "This adds to the subscription of " + c.name + ". Nothing is charged on this screen."));
          var lab = el("label", "sfield"), inp = document.createElement("input"); inp.type = "number"; inp.min = "1"; inp.max = String(d.room); inp.step = "1"; inp.value = String(n0 || 1); inp.id = "vc-cart-n"; inp.style.width = "6em"; inp.style.marginLeft = "10px";
          lab.appendChild(el("b", null, "How many product lines do you want to add?")); lab.appendChild(inp); dlg.appendChild(lab);
          dlg.appendChild(el("p", "hint", "Your plan follows " + pl(d.limit) + " in depth now. You have " + pl(d.room) + " not yet covered, so you can add up to " + d.room + ". You choose which ones after paying."));
          var no = el("button", "btn ghost", "Cancel, add nothing"), next = el("button", "btn", "See the price"), dm = el("p", "note", note || ""); no.type = next.type = "button"; no.id = "vc-upgrade-cancel"; next.id = "vc-upgrade-see";
          no.addEventListener("click", shut);
          next.addEventListener("click", function () {
            var n = Number(inp.value);
            if (!Number.isInteger(n) || n < 1 || n > d.room) { dm.textContent = "Enter a whole number from 1 to " + d.room + "."; return; }
            next.disabled = true; dm.textContent = "Asking Stripe for the price\u2026";
            own("/api/billing/upgrade", { tenant_id: c.id, add: n }).then(function (x) {
              if (!x.ok || !x.data || !x.data.op) { next.disabled = false; dm.textContent = (x.data && x.data.message) || "The price could not be fetched. Nothing was charged."; return; }
              review(x.data); });
          });
          bar(no, next); dlg.appendChild(dm); inp.focus(); inp.select();
        }
        function review(q) {
          head("Add " + pl(q.add) + " to follow in depth?");
          dlg.appendChild(el("p", null, "This adds to the subscription of " + c.name + ". Nothing has been charged yet."));
          var tb = el("table", "spec"), made = []; if (q.packs) made.push(q.packs + " pack" + (q.packs === 1 ? "" : "s") + " of three"); if (q.singles) made.push(q.singles + " single");
          [["You are adding", pl(q.add) + " followed in depth" + (q.packs ? " (" + made.join(" and ") + ")" : "")],
           ["Added to the subscription", money(q.monthly, q.currency) + " a month" + (d.period_end ? ", from the next payment on " + day(d.period_end) : "")],
           ["Charged today, to the card on file", money(q.due_today, q.currency) + ", for the rest of this period"],
           ["What you get", (d.answers_month ? "About " + d.answers_month + " answers a month for each product line" : "A much larger set of questions for each product line") + ", starting when you choose which"],
           ["Product lines followed in depth after this", String(d.limit + q.add)]].forEach(function (r) { var tr = el("tr"); tr.appendChild(el("th", null, r[0])); tr.appendChild(el("td", null, r[1])); tb.appendChild(tr); });
          dlg.appendChild(tb);
          dlg.appendChild(el("p", "hint", "To remove them later, tell us. They then stop at the end of the month you have paid for. A payment already made is not refunded."));
          var lab = el("label", "sfield"), ack = document.createElement("input"); ack.type = "checkbox"; ack.id = "vc-upgrade-ack"; lab.style.display = "table"; lab.appendChild(ack);
          lab.appendChild(document.createTextNode(" I am adding " + money(q.monthly, q.currency) + " a month to this subscription and paying " + money(q.due_today, q.currency) + " today.")); dlg.appendChild(lab);
          var left = el("div"), no = el("button", "btn ghost", "Cancel, add nothing"), back = el("button", "btn ghost", "Change the number"), yes = el("button", "btn", "Pay " + money(q.due_today, q.currency) + " and add " + pl(q.add)), dm = el("p", "note");
          no.type = back.type = yes.type = "button"; yes.id = "vc-upgrade-confirm"; no.id = "vc-upgrade-cancel"; back.id = "vc-cart-back"; back.style.marginLeft = "8px"; yes.disabled = true; left.appendChild(no); left.appendChild(back);
          ack.addEventListener("change", function () { yes.disabled = !ack.checked; });
          no.addEventListener("click", shut); back.addEventListener("click", function () { howMany(q.add); });
          yes.addEventListener("click", function () {
            if (!ack.checked) return;
            yes.disabled = no.disabled = back.disabled = ack.disabled = true; dm.textContent = "Paying\u2026";
            own("/api/billing/upgrade/confirm", { op: q.op, ack: true, due: q.due_today, monthly: q.monthly }).then(function (y) {
              shut();
              var good = y.ok && y.data && y.data.ok;
              rpcL("line_picker", { p_tenant: c.id }).then(function (r) {
                var text = good ? "Added and paid. " + money(q.due_today, q.currency) + " was charged today and " + money(q.monthly, q.currency) + " a month is added to the subscription. It is listed on Billing. Now tick the product lines to follow." : (y.data && y.data.message) || "Nothing was added and nothing was charged.";
                if (r.ok && r.data) draw(r.data, text); });
            });
          });
          bar(left, yes); dlg.appendChild(dm); no.focus();
        }
        document.body.appendChild(dlg); howMany(1); dlg.showModal();
      }
      rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (!p.isConnected) return; if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "The product lines could not be loaded."))); return; } draw(r.data); if (route().sub === "lines") setTimeout(function () { p.scrollIntoView({ block: "start" }); }, 600); });
    }
'''
js = between(js, "    function linePicker(host) {\n", "    function setupPage() {\n", PICKER, "picker")
js = once(js, '["Lines with deep answer tracking", "deep_lines"]', '["Product lines followed in depth", "deep_lines"]', "billing table")
js = once(js, 'var pick = el("a", "btn small", "Choose the lines followed in depth");', 'var pick = el("a", "btn small", "Choose or add product lines followed in depth");', "billing link")
js = once(js, 'if (deep) extra.push("deep answer tracking for " + deep + " line" + (deep > 1 ? "s" : ""));', 'if (deep) extra.push("deep answer tracking for " + deep + " product line" + (deep > 1 ? "s" : ""));', "billing words")
js = once(js, '"A limit is met when something new is made: a line at Set-up,', '"A limit is met when something new is made: a product line at Set-up,', "billing hint")
js = once(js, '"Deep answer tracking" + (x["for"] ? ", " + x["for"] : "")', '"Followed in depth" + (x["for"] ? ": " + x["for"] : "")', "billing changes")
m = re.search(r'var HELP = (\[.*?\n\s*\]);', js, re.S); H = json.loads(m.group(1))
pre = re.search(r'\n( *)\]$', m.group(1)).group(1); dump = lambda L: json.dumps(L, indent=1, ensure_ascii=True).replace("\n", "\n" + pre)
if dump(H) != m.group(1):
    sys.exit("help: the list is not in the form this patch can rewrite safely; nothing written")
su = [h for h in H if h["slug"] == "set-up"][0]; bi = [h for h in H if h["slug"] == "billing"][0]
su["notes"] = [n for n in su["notes"] if not n.startswith(("At the foot of the page, Lines followed", "Ticking one more than your plan holds", "Unticking a line stops"))] + [
    "At the foot of the page, Product lines followed in depth lists every product line. Tick the ones to follow in depth, up to the number your plan holds. Ticking never buys anything.",
    "To follow more than your plan holds, press Add product lines to your subscription. Say how many. You see the monthly price and what is charged today, as Stripe works them out, and you tick a box to agree before anything is charged. Then you choose which.",
    "Unticking a product line stops it and keeps what was gathered. A product line ticked in its place starts at the next monthly run."]
bi["steps"] = [x.replace("product lines, approved product pages, questions tracked each week, and lines with deep answer tracking", "product lines, approved product pages, questions tracked each week, and product lines followed in depth") for x in bi["steps"]] + ["Additions to your plan lists everything added to the subscription, with the date, the amounts and who confirmed it."]
bi["notes"] = [x.replace("A line is counted at Set-up", "A product line is counted at Set-up") for x in bi["notes"]]
js = js[:m.start(1)] + dump(H) + js[m.end(1):]
(A / "app.js").write_text(js); (A / "billing.js").write_text(bj); print("applied")
