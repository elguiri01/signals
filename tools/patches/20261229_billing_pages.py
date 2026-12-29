#!/usr/bin/env python3
"""The Billing page (in the account menu, for admins and the agency), the Billing tab on the System page, and the
Help entry. This is the page as it stands before Stripe: the plan's state and use against limits. The buttons to
start, to manage payment and to add to the plan arrive with Checkout and the portal.
Idempotent, anchor-checked; nothing is written if any anchor is missing."""
import json, pathlib, re, sys
A = pathlib.Path(__file__).resolve().parents[2] / "app"
js, html = (A / "app.js").read_text(), (A / "index.html").read_text()
if "function billingPage" in js:
    sys.exit("already applied")

PAGE = r'''
    function billingPage() {
      var rpcB = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var day = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : ""; };
      var p = el("div", "panel"); pane.appendChild(p); p.appendChild(el("p", "empty", "Loading\u2026"));
      rpcB("my_billing", { p_tenant: c.id }).then(function (r) {
        if (!p.isConnected) return; p.textContent = "";
        if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "Billing could not be loaded."))); return; }
        var d = r.data, lim = d.limits || {}, use = d.use || {};
        p.appendChild(el("h2", null, "Your plan"));
        if (d.billed_to === "nobody") {
          p.appendChild(el("p", null, c.name + " is not billed. Nothing is owed, and nothing here stops for a payment reason."));
        } else if (!d.payer) {
          p.appendChild(el("p", null, d.billed_to === "agency" ? c.name + " is billed through your agency. Ask them about the plan and what it holds." : c.name + " pays for itself. Its billing is shown to its own admins."));
          if (d.runs === false) p.appendChild(el("p", "note", "Scheduled work is paused for a payment reason. Everything already here can still be read."));
          return;
        } else {
          var says = { active: "Active." + (d.period_end ? " The next payment is on " + day(d.period_end) + "." : ""),
            ending: "Active until " + day(d.ends_on) + ". It will not renew after that.",
            retrying: "A payment failed and is being tried again. Everything keeps running until " + day(d.grace_until) + ". Updating the card puts it right.",
            overdue: "Payment is overdue, so scheduled work is paused. You can still sign in and read everything. Nothing has been deleted, and work starts again once payment is made.",
            ended: "The subscription has ended, so scheduled work has stopped. You can still sign in and read everything. Nothing has been deleted.",
            not_started: "Not started. Set-up begins when the first payment is completed." }[d.state] || "";
          var st = el("p", d.runs ? null : "note", says); p.appendChild(st);
          var it = d.items || {}, extra = [];
          if (it.vc_market) extra.push(it.vc_market + " extra market" + (it.vc_market > 1 ? "s" : ""));
          var deep = (Number(it.vc_deep_line) || 0) + 3 * (Number(it.vc_deep_line_3) || 0);
          if (deep) extra.push("deep answer tracking for " + deep + " line" + (deep > 1 ? "s" : ""));
          if (d.state !== "not_started") p.appendChild(el("p", "hint", "VeroContext, monthly" + (extra.length ? ", with " + extra.join(" and ") : "") + "."));
        }
        var h = el("h2", null, "What you use"); p.appendChild(h);
        var tb = el("table", "spec"), hr = el("tr"); ["", "You have", "Your plan holds"].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
        [["Markets", "markets"], ["Product lines", "lines"], ["Approved product pages", "product_pages"], ["Questions tracked each week", "questions_week"], ["Lines with deep answer tracking", "deep_lines"]].forEach(function (x) {
          var tr = el("tr"), cap = lim[x[1]], n = Number(use[x[1]]) || 0;
          tr.appendChild(el("td", null, x[0])); tr.appendChild(el("td", null, String(n)));
          var td = el("td", null, cap === null || cap === undefined ? "No limit" : String(cap)); if (cap !== null && cap !== undefined && n > cap) td.className = "bad"; tr.appendChild(td); tb.appendChild(tr); });
        p.appendChild(tb);
        p.appendChild(el("p", "hint", "A limit is met when something new is made: a line at Set-up, a product page when it is approved, a question when it is added. Nothing you already hold is ever removed because of a limit."));
      });
    }
'''
TAB = r'''
      function billingTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("billing_overview", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "Billing could not be loaded."))); return; }
          var d = r.data, s = d.settings || {}, rows = d.companies || [], usd = function (x) { return x === null || x === undefined ? "none" : "$" + Number(x).toFixed(2); };
          tabs3.billing.n.textContent = rows.filter(function (x) { return !x.runs || x.cost_level === "over"; }).length || "";
          list.appendChild(el("p", "hint", "Who pays for each company, what its plan holds, and what it has cost us this month against its ceiling. The ceiling never stops a company: past it the row turns red and you are told once. Only payment status and the daily cap stop paid work."));
          var p1 = el("div", "panel"); list.appendChild(p1);
          p1.appendChild(el("h2", null, d.paying + " paying, " + d.free + " billed to nobody, " + d.overdue + " overdue or retrying, " + d.stopped + " stopped"));
          var tb = el("table", "spec"), hr = el("tr"); ["Company", "Billed to", "State", "Use against limits", "Cost this month", "Ceiling", "Most spent on"].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
          var words = { free: "Not billed", active: "Active", ending: "Ending", retrying: "Payment retrying", overdue: "Overdue", ended: "Ended", not_started: "First payment not made" };
          rows.forEach(function (x) {
            var tr = el("tr"), lim = x.limits || {}, use = x.use || {}, of = function (k, w) { return w + " " + (use[k] || 0) + " of " + (lim[k] === null || lim[k] === undefined ? "no limit" : lim[k]); };
            var state = (words[x.state] || x.state) + (x.runs ? "" : ". PAUSED: " + x.why) + (x.state === "retrying" && x.grace_until ? ", runs until " + dt(x.grace_until) : "") + (x.state === "ending" && x.ends_on ? " on " + dt(x.ends_on) : "") + (x.stale ? ". Our copy is stale; kept running" : "");
            var cells = [x.name, x.billed_to === "nobody" ? "nobody" : x.payer + (x.billed_to === "agency" ? " (agency)" : ""), state, [of("lines", "lines"), of("product_pages", "pages"), of("questions_week", "questions"), of("deep_lines", "deep lines"), of("markets", "markets")].join(" \u00b7 "),
              usd(x.month_cost) + (x.cost_level === "warn" ? " (nearing the ceiling)" : x.cost_level === "over" ? " (past the ceiling)" : ""), usd(x.ceiling), (x.top_steps || []).map(function (z) { return z.step + " " + usd(z.usd); }).join(", ")];
            cells.forEach(function (v, i) { var td = el("td", null, v); if ((i === 2 && !x.runs) || (x.cost_level === "over" && (i === 0 || i === 4))) td.className = "bad"; tr.appendChild(td); });
            tb.appendChild(tr); });
          p1.appendChild(tb);
          p1.appendChild(el("p", "hint", "Settings: " + s.grace_days + " days of grace after a failed payment. A subscription copy is stale after " + s.stale_days + " days without a read from Stripe, and a stale copy never stops a company. Monthly cost ceilings: " + usd(s.ceiling_base_usd) + " base, " + usd(s.ceiling_deep_line_usd) + " a deep line, " + usd(s.ceiling_market_usd) + " a market. You are told at " + Math.round(100 * s.warn_at) + "% and again past the ceiling."));
        });
      }
'''
HELP = {"slug": "billing", "group": "Your account", "title": "Billing", "go": "billing", "goLabel": "Open Billing",
        "intro": "What your plan holds, how much of it you use, and whether payment is in order. Shown to admins, and to your agency when the agency pays.",
        "steps": ["Open your name, top right, and choose Billing.",
                  "Your plan shows whether the subscription is active and when the next payment is due.",
                  "What you use shows each limit beside what you hold now: markets, product lines, approved product pages, questions tracked each week, and lines with deep answer tracking."],
        "notes": ["A limit is met when something new is made. A line is counted at Set-up, a product page when it is approved, a question when it is added.",
                  "Nothing you already hold is removed because of a limit or a missed payment.",
                  "If a payment fails we try it again, and everything keeps running for seven days while you put it right.",
                  "After that, scheduled work pauses. You can still sign in and read everything. Work starts again when payment is made.",
                  "If your agency pays, the plan is theirs to change. Ask them."],
        "why": ["See what you are paying for and how much of it you use.",
                "Know before you reach a limit, not after.",
                "A missed payment pauses new work. It never costs you what is already there."]}

def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written: %r" % (name, s.count(a), a[:80]))
    return s.replace(a, b)

html = once(html, '<button type="button" id="go-settings">Verification settings</button>', '<button type="button" id="go-settings">Verification settings</button><button type="button" id="go-billing">Billing</button>', "index.html")
js = once(js, '''  $("go-system").addEventListener("click", function () { closeMenu(); acctGo("System"); });''', '''  $("go-billing").addEventListener("click", function () { closeMenu(); acctGo("Billing"); });
  $("go-system").addEventListener("click", function () { closeMenu(); acctGo("System"); });''', "menu listener")
js = once(js, '''$("go-people").hidden = $("go-settings").hidden = $("go-system").hidden = true;''', '''$("go-people").hidden = $("go-settings").hidden = $("go-billing").hidden = $("go-system").hidden = true;''', "menu reset")
js = once(js, '''    $("go-people").hidden = $("go-settings").hidden = !manage;''', '''    $("go-people").hidden = $("go-settings").hidden = $("go-billing").hidden = !manage;''', "menu show")
js = once(js, '''tabs.push({ label: "Settings", title: "Verification settings", account: true, open: settings }); }''', '''tabs.push({ label: "Settings", title: "Verification settings", account: true, open: settings }); tabs.push({ label: "Billing", account: true, open: billingPage }); }''', "page list")
js = once(js, '''    function settings() {
      var p = el("div", "panel"), msg = el("p", "note"), adv = el("div", "adv")''', PAGE.strip("\n") + '''
    function settings() {
      var p = el("div", "panel"), msg = el("p", "note"), adv = el("div", "adv")''', "page")
js = once(js, '''jobs: "jobs", services: "services", watch: "watch", check: "check" })[route().sub]''', '''jobs: "jobs", services: "services", billing: "billing", watch: "watch", check: "check" })[route().sub]''', "system route")
js = once(js, '''["services", "Services and balances"], ["watch", "Watch"]''', '''["services", "Services and balances"], ["billing", "Billing"], ["watch", "Watch"]''', "system tabs")
js = once(js, '''if (k !== "jobs" && k !== "services" && k !== "watch" && k !== "check") tabs3[k].n.textContent''', '''if (k !== "jobs" && k !== "services" && k !== "billing" && k !== "watch" && k !== "check") tabs3[k].n.textContent''', "system counts")
js = once(js, '''else if (k === "services") services(); else if (k === "watch") watchTab();''', '''else if (k === "services") services(); else if (k === "billing") billingTab(); else if (k === "watch") watchTab();''', "system show")
js = once(js, '''      function watchTab() {
        var mine = cur; counts3();''', TAB.strip("\n") + '''
      function watchTab() {
        var mine = cur; counts3();''', "system tab")
m = re.search(r'\n( *)\{\n *"slug": "forum-list"', js)
if not m or len(re.findall(r'"slug": "forum-list"', js)) != 1:
    sys.exit("help: anchor missing, nothing written")
ind = m.group(1)
entry = "\n".join(ind + l for l in json.dumps(HELP, indent=1, ensure_ascii=True).split("\n")) + ","
js = js[:m.start()] + "\n" + entry + js[m.start():]
H = json.loads(re.search(r'var HELP = (\[.*?\n\s*\]);', js, re.S).group(1))
if [h["slug"] for h in H].count("billing") != 1:
    sys.exit("help: the entry did not parse, nothing written")
(A / "app.js").write_text(js); (A / "index.html").write_text(html)
print("applied: Billing page, System tab, Help entry (%d Help entries)" % len(H))
