#!/usr/bin/env python3
"""The free check's page in the app, the System list of free checks, and their Help entry.
Idempotent, anchor-checked: on any mismatch nothing is written."""
import json, pathlib, sys
A = pathlib.Path(__file__).resolve().parent.parent.parent / "app"
js, html = (A / "app.js").read_text(), (A / "index.html").read_text()
if "function freeCheck(" in js:
    sys.exit("PATCH SUMMARY: already applied")


def once(s, a, b):
    if s.count(a) != 1:
        sys.exit("anchor not found exactly once, nothing written: " + a[:90])
    return s.replace(a, b)


PAGE = r'''
  // ---- The free check. The person is not a member of the company, so none of its tables answers them. Everything
  // here comes from one function, free_check_mine(), which sends each kind's true count and at most three rows.
  // The blurred rows are drawn here from nothing: there is no hidden row in this page or in any answer it gets.
  var FREE_KINDS = [
    ["facts_checked", "Facts checked against their source", "Each of these was found on your website, then read a second time against the passage it came from. The two readings agree. Nobody at your company has confirmed them yet."],
    ["facts_unchecked", "Facts not yet checked", "Found on your website and not yet read a second time against the page."],
    ["contradictions_inside", "Contradictions inside your own website", "Places where two of your own pages cannot both be right as written."],
    ["contradictions_outside", "Contradictions between your website and other sites", "Places where another website says something about what you sell that cannot be true if your own page is."],
    ["outside_sources", "Other websites that describe what you sell", "Found by searching for your products and services. The ones AI answers cite are listed first."],
    ["conversations", "Forum conversations in your field", "Public conversations about the problems your customers have, from one pass of searching."],
    ["pain_points", "Pain points", "The problems your customers have, as we worked them out from your website. Nobody at your company has reviewed these yet."]
  ];
  function freeCheck(box, email) {
    function rpc(fn) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: {} }, tk); }); }
    function link(url, text) { var a = el("a", null, text); if (/^https?:\/\//.test(url || "")) { a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; } return a; }
    function subscribe(label, can) {
      var w = el("div", "fc-sub"), b = el("button", "btn", label || "Subscribe now to see more"), said = el("span", "hint", ""); b.type = "button"; b.setAttribute("data-vc", "free-subscribe");
      if (!can) { b.disabled = true; said.textContent = " Subscribing is not open yet. We will write to you when it is."; }
      b.addEventListener("click", function () { b.disabled = true; said.textContent = " Taking you to Stripe\u2026";
        rpc("free_check_subscribe").then(function (r) { if (!r.ok || typeof r.data !== "string") { b.disabled = false; said.textContent = " " + ((r.data && r.data.message) || "That did not work. Please try again."); return; } location.assign("/signup/pay/" + r.data); }); });
      w.appendChild(b); w.appendChild(said); return w;
    }
    function row(kind, x) {
      var d = el("div", "fc-row");
      if (kind === "facts_checked" || kind === "facts_unchecked") { d.appendChild(el("p", "fc-main", x.statement)); var m = el("p", "fc-meta", (x.about ? x.about + " \u00b7 " : "") + "from "); m.appendChild(link(x.url, x.page || "your website")); d.appendChild(m); if (x.quote && x.quote !== x.statement) d.appendChild(el("p", "fc-quote", "\u201c" + x.quote + "\u201d")); }
      else if (kind === "contradictions_inside") { d.appendChild(el("p", "fc-main", x.what)); [x.one, x.other].forEach(function (s) { if (!s) return; var m = el("p", "fc-meta", ""); m.appendChild(link(s.url, s.page || "A page")); m.appendChild(document.createTextNode(" says: " + s.statement)); d.appendChild(m); }); }
      else if (kind === "contradictions_outside") { d.appendChild(el("p", "fc-main", x.what)); d.appendChild(el("p", "fc-meta", "You say: " + x.you_say)); var m2 = el("p", "fc-meta", ""); m2.appendChild(link(x.url, x.site)); m2.appendChild(document.createTextNode(" says: " + x.they_say)); d.appendChild(m2); if (x.their_words) d.appendChild(el("p", "fc-quote", "\u201c" + x.their_words + "\u201d")); }
      else if (kind === "outside_sources") { d.appendChild(el("p", "fc-main", x.site)); d.appendChild(el("p", "fc-meta", "Cited in " + x.cited_in_ai_answers + " AI answer" + (x.cited_in_ai_answers === 1 ? "" : "s") + " \u00b7 found in " + x.found_in_searches + " search" + (x.found_in_searches === 1 ? "" : "es") + " \u00b7 " + x.pages + " page" + (x.pages === 1 ? "" : "s") + " about what you sell")); }
      else if (kind === "conversations") { var t = el("p", "fc-main", ""); t.appendChild(link(x.url, x.title || x.url)); d.appendChild(t); d.appendChild(el("p", "fc-meta", (x.where || "") + (x.last_post ? " \u00b7 last post " + x.last_post : ""))); if (x.about) d.appendChild(el("p", "fc-quote", x.about)); }
      else { d.appendChild(el("p", "fc-main", x.name)); if (x.description) d.appendChild(el("p", "fc-meta", x.description)); }
      return d;
    }
    function hidden(n, can) {                                   // placeholders only: bars of no text, with the button over them
      var w = el("div", "fc-hidden"), bars = el("div", "fc-bars"); bars.setAttribute("aria-hidden", "true");
      for (var i = 0; i < Math.min(n, 4); i++) { var b = el("div", "fc-bar"); b.appendChild(el("span")); b.appendChild(el("span")); bars.appendChild(b); }
      var over = el("div", "fc-over"); over.appendChild(el("p", null, n + " more " + (n === 1 ? "is" : "are") + " hidden.")); over.appendChild(subscribe(null, can));
      w.appendChild(bars); w.appendChild(over); return w;
    }
    function draw(d) {
      box.textContent = ""; $("page-title").textContent = "Your free check";
      if (!d || d.state === "refused") {
        var p0 = el("div", "panel"); p0.appendChild(el("h2", null, "We could not start a free check"));
        p0.appendChild(el("p", null, d && d.why === "already_checked" ? "A free check has already been run for " + d.host + ". There is one for each website. If you work there, ask the person who ran it, or subscribe to see everything."
          : d && d.why === "already_customer" ? "The company at " + d.host + " already has an account. Ask its admin to invite " + email + "."
          : "Please write to support@verocontext.com and we will look into it.")); box.appendChild(p0); return true;
      }
      if (d.state === "subscribed") { var p9 = el("div", "panel"); p9.appendChild(el("h2", null, "You have subscribed")); p9.appendChild(el("p", null, "Reload this page to open " + (d.company || "your company") + ".")); box.appendChild(p9); return true; }
      box.appendChild(el("p", "lead", d.finished ? "We read " + d.pages_read + " page" + (d.pages_read === 1 ? "" : "s") + " of " + d.website + ", once. Below is what we found: the true count of each kind, and the best " + d.rows + " in full."
        : "We are reading " + d.website + ". This takes a while, so there is no need to wait here: come back later. We will email you when the first results are ready and again when everything is done."));
      var ps = el("div", "panel"); ps.setAttribute("data-vc", "free-stages"); ps.appendChild(el("h2", null, d.finished ? "What we did" : d.waiting_until ? "Your check is in the queue" : "Where it has got to"));
      if (d.waiting_until) ps.appendChild(el("p", "hint", "We start a fixed number of free checks each day and today's are taken. Yours starts on " + new Date(d.waiting_until).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }) + "."));
      var ul = el("ul", "fc-stages"); (d.stages || []).forEach(function (s) { var li = el("li", "fc-" + s.state), st = { waiting: "Waiting", working: "Working", done: "Done", skipped: "Not run", failed: "Could not be done" }[s.state] || s.state; li.appendChild(el("span", "fc-dot")); li.appendChild(el("span", "fc-label", s.label)); li.appendChild(el("span", "fc-state", st)); ul.appendChild(li); });
      ps.appendChild(ul);
      if (d.stopped_early) ps.appendChild(el("p", "hint", "We stopped before the end: a free check has a fixed budget and this website used it. What we found up to then is below."));
      box.appendChild(ps);
      if (d.results) {
        FREE_KINDS.forEach(function (k) {
          var r = d.results[k[0]] || { count: 0, rows: [] }, p = el("div", "panel"); p.setAttribute("data-vc-kind", k[0]);
          var h = el("h2", null, k[1] + " "); h.appendChild(el("span", "count", String(r.count))); p.appendChild(h); p.appendChild(el("p", "hint", k[2]));
          if (!r.count) p.appendChild(el("p", "empty", d.finished ? "None found in this check." : "Nothing yet."));
          r.rows.forEach(function (x) { p.appendChild(row(k[0], x)); });
          if (r.count > r.rows.length) p.appendChild(hidden(r.count - r.rows.length, d.paid_open));
          else if (r.count) p.appendChild(el("p", "hint", r.count === 1 ? "That is the only one." : "Those are all " + r.count + "."));
          box.appendChild(p);
        });
        [["AI answer tracking", "Not part of a free check. A subscriber's questions are put to four AI assistants again and again, and each answer is scored against the company's own facts: who is named, what is said, and whether it is right."],
         ["Pages written from your facts", "Not part of a free check. A subscriber gets pages built from the facts their own people have confirmed, to put on their own website. We host and publish nothing."]].forEach(function (x) {
          var p = el("div", "panel fc-locked"); p.appendChild(el("h2", null, x[0])); p.appendChild(el("p", null, x[1])); p.appendChild(subscribe("Subscribe to get this", d.paid_open)); box.appendChild(p); });
        if (d.finished) box.appendChild(el("p", "hint", "A subscription is $197 a month for one company. The free check becomes your account and nothing is read a second time. If you do not subscribe, these results are kept for " + d.keep_days + " days" + (d.keep_until ? ", until " + new Date(d.keep_until).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "") + ", and then deleted."));
      }
      return !!d.finished;
    }
    function load() { rpc("free_check_mine").then(function (r) { if (!box.isConnected) return; var done = draw(r.ok ? r.data : null); if (!done) setTimeout(load, 20000); }); }
    load();
  }
'''

js = once(js, "\n  function home(s) {\n", PAGE + "\n  function home(s) {\n")
js = once(js, '''        if (!companies.length) {
          $("page-title").textContent = "Welcome";
          var p = el("div", "panel"); p.appendChild(el("h2", null, "No access yet"));''',
          '''        if (!companies.length) {
          $("page-title").textContent = "Welcome";
          var p = el("div", "panel"); p.appendChild(el("h2", null, "No access yet"));
          if (!ag.length) call("/rest/v1/rpc/free_check_mine", { method: "POST", body: {} }, t).then(function (fr) { if (fr.ok && fr.data) freeCheck(box, email); });   // a person on a free check has no company to open''')

# the System page: free checks, under Sign-ups
js = once(js, '''          tbl("Emails sent", [["First: confirm the address", se.confirm || 0], ["Second: the problem", se.problem || 0], ["Third: the product and the offer", se.offer || 0]]);
''', '''          tbl("Emails sent", [["First: confirm the address", se.confirm || 0], ["Second: the problem", se.problem || 0], ["Third: the product and the offer", se.offer || 0]]);
          var fp = el("div", "panel"); fp.setAttribute("data-vc", "free-checks"); list.appendChild(fp); fp.appendChild(el("h2", null, "Free checks")); fp.appendChild(el("p", "hint", "Each company read once from a sign-up. A free check stops at its cost stop: it finishes the stage in hand and shows what it has. Came back is how many separate times the person has looked."));
          rpc("free_checks", {}).then(function (fr) {
            var rows = fr.ok && fr.data || []; if (!rows.length) { fp.appendChild(el("p", "empty", "None yet.")); return; }
            var tb = el("table", "spec"), hr = el("tr"); ["Company", "State", "Cost against its stop", "Found", "Came back", "Kept until"].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
            rows.forEach(function (x) { var tr = el("tr"), k = x.counts || {}, day = function (v) { return v ? new Date(v).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : ""; };
              tr.appendChild(el("td", null, x.company + " (" + x.host + ")" + (x.test ? " \u00b7 test" : "")));
              tr.appendChild(el("td", x.state === "stopped" || x.state === "failed" ? "bad" : null, (x.subscribed_at ? "Subscribed " + day(x.subscribed_at) : x.state === "queued" ? "Queued for " + day(x.start_after) : x.state === "running" ? "Running: " + (x.stage || "") : x.state === "stopped" ? "Stopped at its cost stop" : x.state === "done" ? "Done " + day(x.finished_at) : x.state)));
              tr.appendChild(el("td", Number(x.cost) >= Number(x.stop) ? "bad" : null, "$" + Number(x.cost).toFixed(2) + " of $" + Number(x.stop).toFixed(2)));
              tr.appendChild(el("td", null, k.facts === undefined ? "" : k.facts + " facts, " + (k.contradictions_inside + k.contradictions_outside) + " contradictions, " + k.outside_sources + " outside sources, " + k.conversations + " conversations, " + k.pain_points + " pain points"));
              tr.appendChild(el("td", null, x.visits ? x.visits + (x.visits === 1 ? " time" : " times") + ", last " + day(x.seen_at) : "Not yet"));
              tr.appendChild(el("td", null, day(x.keep_until))); tb.appendChild(tr); });
            fp.appendChild(tb);
          });
''')

entry = {
 "slug": "free-check", "group": "Start here", "title": "The free check, and what changes when you subscribe", "go": "home", "goLabel": "Open Home",
 "intro": "A free check reads a company's public website once and shows a sample of what it found. This page explains what it does, what it leaves out, and what happens to it when the company subscribes.",
 "steps": [
  "Sign up with your name, company, website and a work email at the website's own domain. We send a sign-in link. There is no password.",
  "Sign in. The check starts then, and the page lists each stage as waiting, working or done.",
  "Come back later. We email when the first results are ready and again when everything is done.",
  "Read the results. Each kind shows its true count and the best three in full. The rest are hidden.",
  "Subscribe to see everything. The free check becomes your account."
 ],
 "notes": [
  "It reads your public website only, up to a fixed number of pages. It reads no uploads, no video and no connected storage.",
  "It does not run AI answer tracking and it writes no content.",
  "It searches for forum conversations once and does not repeat the search each week.",
  "A fact marked 'checked against its source' was read a second time against the passage it came from. It has not been confirmed by a person at your company. Nothing in a free check has.",
  "The profile, the pain points and the searches are used as we proposed them, reviewed by nobody. After you subscribe they are offered to you for review on Set-up.",
  "There is one free check for each website. It runs once and is not refreshed.",
  "If you do not subscribe, the results are kept for a fixed number of days and then deleted."
 ],
 "why": [
  "See what your own website states before you pay for anything.",
  "When you subscribe nothing is read twice: the check becomes the account, the hidden results appear and the rest of your website is read.",
  "You review what we proposed before it is treated as yours."
 ]
}
js = once(js, "    var HELP = [\n", "    var HELP = [\n" + "\n".join("     " + l if l.strip() else l for l in json.dumps(entry, indent=1).splitlines()) + ",\n")

CSS = '''.fc-stages { list-style:none; margin:14px 0 0; padding:0; } .fc-stages li { display:flex; align-items:center; gap:12px; padding:9px 0; border-top:1px solid var(--line); font-size:14.5px; } .fc-stages li:first-child { border-top:0; }
.fc-dot { flex:none; width:11px; height:11px; border-radius:50%; border:1.5px solid var(--muted); } .fc-done .fc-dot { background:var(--ink); border-color:var(--ink); } .fc-working .fc-dot { background:var(--amber); border-color:var(--amber); animation:fcpulse 1.4s ease-in-out infinite; } .fc-failed .fc-dot, .fc-skipped .fc-dot { border-style:dashed; }
@keyframes fcpulse { 50% { opacity:.35; } } @media (prefers-reduced-motion: reduce) { .fc-working .fc-dot { animation:none; } }
.fc-label { flex:1; } .fc-waiting .fc-label { color:var(--muted); } .fc-state { font:400 9.5px 'DM Mono',monospace; letter-spacing:1.1px; text-transform:uppercase; color:var(--muted); } .fc-working .fc-state { color:var(--ink); }
.fc-row { border-top:1px solid var(--line); padding:13px 0 11px; } .fc-main { margin:0; font-size:15px; } .fc-meta { margin:4px 0 0; font-size:13px; color:var(--muted); } .fc-meta a, .fc-main a { color:var(--blue); } .fc-quote { margin:6px 0 0; padding-left:11px; border-left:2px solid var(--sky); font-size:13px; color:var(--muted); }
.fc-hidden { position:relative; border-top:1px solid var(--line); min-height:150px; } .fc-bars { filter:blur(5px); opacity:.55; padding:6px 0; user-select:none; pointer-events:none; } .fc-bar { padding:13px 0; border-bottom:1px solid var(--line); } .fc-bar span { display:block; height:11px; border-radius:2px; background:var(--ink); width:72%; } .fc-bar span + span { margin-top:8px; width:38%; background:var(--muted); } .fc-bar:nth-child(2n) span { width:58%; } .fc-bar:nth-child(2n) span + span { width:46%; }
.fc-over { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:8px; text-align:center; } .fc-over p { margin:0; font-size:14px; font-weight:600; } .fc-sub { margin-top:6px; } .fc-locked { background:rgba(201,225,243,.22); }
'''
html = once(html, "  </style></head><body>", CSS + "  </style></head><body>")
(A / "app.js").write_text(js); (A / "index.html").write_text(html)
print("PATCH SUMMARY: the free check page, the System list and the Help entry added")
