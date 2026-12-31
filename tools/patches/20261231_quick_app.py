#!/usr/bin/env python3
"""The app's side: the first look above the free check's stages, a stage that says when it is late or has stopped,
a paying company's set-up notice, the System page's three new panels, and Help. Idempotent, anchor-checked, backed up."""
import json, pathlib, shutil, sys
APP = pathlib.Path(__file__).resolve().parents[2] / "app"
js = (APP / "app.js").read_text(); html = (APP / "index.html").read_text()
if "free-quick" in js:
    sys.exit("already applied")
def rep(s, old, new, n=1):
    if s.count(old) != n:
        sys.exit("ABORT, nothing written: an anchor matched %d times: %s" % (s.count(old), old[:90]))
    return s.replace(old, new)

# 1. the first look, above the stages
js = rep(js, '''      var ps = el("div", "panel"); ps.setAttribute("data-vc", "free-stages");''',
'''      if (d.quick && !d.results) box.appendChild(quickPanel(d));
      var ps = el("div", "panel"); ps.setAttribute("data-vc", "free-stages");''')
js = rep(js, '''    function draw(d) {
      box.textContent = ""; $("page-title").textContent = "Your free check";''',
'''    function quickSrc(o, extra) { var p = el("p", "hint fq-src"), ok = /^https?:\\/\\//.test(o.page_url || ""), a = el(ok ? "a" : "span", null, o.page_title || o.page_url || "a page of your website"); if (ok) { a.href = o.page_url; a.target = "_blank"; a.rel = "noopener noreferrer"; } p.appendChild(document.createTextNode("From ")); p.appendChild(a); if (extra) p.appendChild(document.createTextNode(" \\u00b7 " + extra)); return p; }
    function quickPanel(d) {
      var q = d.quick, p = el("div", "panel fq"); p.setAttribute("data-vc", "free-quick"); p.appendChild(el("h2", null, "A first look"));
      var facts = q.facts || [], busy = q.state === "queued" || q.state === "working";
      if (busy && !facts.length) { p.appendChild(el("p", "hint", "Reading the first pages of " + d.website + "\\u2026")); return p; }
      if (!facts.length && !q.contradiction) { p.appendChild(el("p", "hint", "Nothing worth showing was found in the first pages. The full check is running. Its stages are below.")); return p; }
      if (q.contradiction) { var k = el("div", "fq-clash"); k.appendChild(el("h3", null, "Two of your pages disagree")); ["a", "b"].forEach(function (s) { k.appendChild(el("blockquote", null, q.contradiction[s].text)); k.appendChild(quickSrc(q.contradiction[s])); }); p.appendChild(k); }
      if (facts.length) p.appendChild(el("h3", null, "What your website states"));
      facts.forEach(function (f) { if (f.about) p.appendChild(el("p", "fq-about", f.about)); p.appendChild(el("blockquote", null, f.text)); p.appendChild(quickSrc(f, f.state)); });
      if (q.state === "done" && q.none_yet) p.appendChild(el("p", "hint", "No contradiction in the first " + q.pages_read + " pages read. The full check reads up to " + q.full_pages + " pages. It also looks at other websites that describe what you sell, and at forum conversations in your field."));
      p.appendChild(el("p", "hint", "This is a first look at a few pages, not your results. The full results replace it when they are ready."));
      return p;
    }
    function draw(d) {
      box.textContent = ""; $("page-title").textContent = "Your free check";''')
# 2. a stage that tells the truth about being late or stopped
js = rep(js, '''st = { waiting: "Waiting", working: "Working", done: "Done", skipped: "Not run", failed: "Could not be done" }[s.state] || s.state; li.appendChild(el("span", "fc-dot")); li.appendChild(el("span", "fc-label", s.label)); li.appendChild(el("span", "fc-state", st)); ul.appendChild(li); });''',
'''st = { waiting: "Waiting", working: "Working", done: "Done", skipped: "Not run", failed: "Could not be done" }[s.state] || s.state;
        if (s.stalled) { st = "Stopped"; li.className += " fc-stalled"; } else if (s.slow) { st = "Taking longer than usual"; li.className += " fc-slow"; }
        var lab = el("span", "fc-label", s.label);
        if (s.missing) lab.appendChild(el("small", "fc-why", "This part is missing from your results." + (s.told ? " We have been told." : "")));
        else if (s.stalled) lab.appendChild(el("small", "fc-why", "This has stopped and we are trying it again." + (s.told ? " We have been told." : "") + " What was found before it is kept."));
        li.appendChild(el("span", "fc-dot")); li.appendChild(lab); li.appendChild(el("span", "fc-state", st)); ul.appendChild(li); });''')
js = rep(js, '''var done = draw(r.ok ? r.data : null); if (!done) setTimeout(load, 20000); }); }''',
'''var d = r.ok ? r.data : null, done = draw(d), q = d && d.quick, soon = q && !d.results && (q.state === "queued" || q.state === "working"); if (!done) setTimeout(load, soon ? 3000 : 20000); }); }''')
# 3. a paying company's set-up, when part of it is late or has stopped
js = rep(js, '''        var p1 = el("div", "panel"); wrap.appendChild(p1); p1.appendChild(el("h2", null, "Things to do"));''',
'''        var late = el("div"); wrap.appendChild(late);
        rpc("setup_stalls", { p_tenant: c.id }).then(function (sr) {
          var rows = sr.ok && sr.data || []; if (!rows.length || !late.isConnected) return;
          var lp = el("div", "panel warn"); lp.setAttribute("data-vc", "setup-late"); lp.appendChild(el("h2", null, "Part of your set-up is late"));
          rows.forEach(function (x) { lp.appendChild(el("p", null, x.label + ": " + (x.stopped ? "this has stopped." : "this is taking longer than it should.") + (x.told ? " We have been told and are looking at it." : ""))); });
          lp.appendChild(el("p", "hint", "Everything already found is kept and you can use it now. You do not need to do anything.")); late.appendChild(lp);
        });
        var p1 = el("div", "panel"); wrap.appendChild(p1); p1.appendChild(el("h2", null, "Things to do"));''')
# 4. the System page
js = rep(js, '''          var fp = el("div", "panel"); fp.setAttribute("data-vc", "free-checks"); list.appendChild(fp);''',
'''          var wp = el("div"); wp.setAttribute("data-vc", "signup-watch"); list.appendChild(wp);
          rpc("signup_watch", {}).then(function (wr) {
            if (!wr.ok || !wr.data || !wp.isConnected) return; var w = wr.data, q = w.quick || {}, rt = w.returns || {}, sl = w.stalls || [];
            var sp = el("div", "panel" + (sl.length ? " warn" : "")); sp.setAttribute("data-vc", "stalls"); wp.appendChild(sp); sp.appendChild(el("h2", null, "Stalled and failed"));
            sp.appendChild(el("p", "hint", "Free checks and paying companies' set-ups where a stage has stopped, was never picked up, or failed. Paying companies are first. You are told once for each by Telegram."));
            if (!sl.length) sp.appendChild(el("p", "empty", "Nothing is stalled or failed."));
            else { var tb = el("table", "spec"), hr = el("tr"); ["Company", "Stage", "What happened", "How long", "Last error", ""].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
              var WHAT = { no_heartbeat: "Its worker stopped part-way", not_picked_up: "Due, and nothing took it", not_queued: "Never queued", too_long: "Running past its longest time", failed: "Failed" };
              sl.forEach(function (x) { var tr = el("tr"), m = Math.round((x.seconds || 0) / 60);
                tr.appendChild(el("td", "bad", x.company + (x.paying ? " \\u00b7 PAYING CUSTOMER" : x.free_check ? " \\u00b7 free check" : "")));
                tr.appendChild(el("td", null, x.stage)); tr.appendChild(el("td", "bad", (WHAT[x.what] || x.what) + (x.failed ? ", marked failed" : x.retried ? ", tried once more" : "")));
                tr.appendChild(el("td", null, m < 1 ? "Under a minute" : m + (m === 1 ? " minute" : " minutes"))); tr.appendChild(el("td", null, x.error || ""));
                var td = el("td"), b = el("button", "btn ghost", "Retry"); b.type = "button"; b.addEventListener("click", function () { b.disabled = true; rpc("stall_retry", { p_id: x.id }).then(function (rr) { b.textContent = rr.ok && rr.data && rr.data.ok ? "Queued again" : "Could not retry"; }); }); td.appendChild(b); tr.appendChild(td); tb.appendChild(tr); });
              sp.appendChild(tb); }
            var sec = function (v) { return v == null ? "No reading yet" : v + " seconds"; };
            tbl("First finding", [["Aim", q.aim + " seconds from the button"], ["Median", sec(q.median), q.median > q.aim], ["Worst", sec(q.worst), q.worst > q.aim], ["Readings", (q.n || 0) + " (" + (q.tests || 0) + " tests among all quick reads)"],
              ["Over the aim", q.over || 0, q.over > 0], ["Ended with nothing to show", q.no_finding || 0], ["Quick reads today, against the ceiling", (q.today || 0) + " of " + q.ceiling + (q.ceiling_reached ? " \\u00b7 CEILING REACHED" : ""), !!q.ceiling_reached],
              ["Spent on quick reads today", "$" + Number(q.today_cost || 0).toFixed(4) + " (limit $" + Number(q.cost_limit).toFixed(2) + " a read)"], ["From one visitor address a day", q.per_network], ["Shown at once in the browser", q.show_at_once ? "Yes" : "No: nothing shows until the link is clicked"],
              ["Turnstile check on the form", q.turnstile ? "Set" : "Not set: no quick read can start from the form", !q.turnstile]]);
            tbl("After an abandoned Checkout", [["Return emails", rt.switch ? "ON" : "Off"], ["Sent only to people who ticked product news", rt.news_only ? "Yes" : "No"], ["Reached Checkout", rt.reached || 0], ["Left without paying", rt.left || 0], ["Emailed", rt.emailed || 0], ["Came back", rt.came_back || 0], ["Subscribed", rt.subscribed || 0], ["Subscribed after an email", rt.subscribed_after_email || 0]]);
          });
          var fp = el("div", "panel"); fp.setAttribute("data-vc", "free-checks"); list.appendChild(fp);''')
# 5. Help
js = rep(js, '''       "Sign in. The check starts then, and the page lists each stage as waiting, working or done.",''',
'''       "Press the button. A first look starts at once: up to three things your website states, each with the page it came from, and the first place two of your pages disagree, if there is one.",
       "Sign in from the link. The full check starts then, and the page lists each stage as waiting, working or done, with the first look above them.",''')
js = rep(js, '''       "It reads your public website only, up to a fixed number of pages. It reads no uploads, no video and no connected storage.",''',
'''       "It reads your public website only, up to a fixed number of pages. It reads no uploads, no video and no connected storage.",
       "The first look reads the home page and the few pages it links to most plainly. It is not your results: the full results replace it. If it finds no contradiction it says so. It never suggests one.",
       "If a stage takes longer than usual the page says so. If a stage stops, we try it once more. If it stops again that part is marked as missing, the other stages still run, and we are told. What was found before is always shown.",
       "If your results will be late or a part is missing, we email you once to say so, and once when they are ready.",''')
NEW = [
 {"slug": "stalled-work", "group": "Operator", "operator": True, "title": "Stalled and failed work", "go": "system/signups", "goLabel": "Open Sign-ups",
  "intro": "A list, in red, of free checks and paying companies' set-ups where work has stopped. It exists so that nobody watches a spinner over work that is not moving.",
  "steps": ["Open System, then Sign-ups. The list is the first panel. Paying companies are at the top.",
            "Read what happened: the worker stopped part-way, the job was due and nothing took it, the next stage was never queued, it has run past its longest time, or it failed.",
            "Read how long and the last error.",
            "Press Retry to queue that stage again. The line leaves the list. If it stalls again it comes back."],
  "notes": ["Each stage has an expected time and a longest time. Past the expected time the person's page says it is taking longer than usual. Past the longest time it counts as stalled.",
            "A stalled stage of a free check is tried once more by itself. If it stalls again it is marked failed and the later stages run.",
            "A job that nothing has picked up is reported, not failed: it usually means the job worker is not running.",
            "Nothing is ever stopped or failed for a paying company. A job whose worker died is put back in the queue and you are told at once.",
            "You are told once for each check or set-up by Telegram, not once a retry.",
            "The person is emailed once if results will be late or partial. That email needs its wording approved and the free check's emails switched on."],
  "why": ["You hear about stopped work before the customer writes in.", "A paying customer's set-up is flagged the moment it stops moving."]},
 {"slug": "first-finding", "group": "Operator", "operator": True, "title": "The first finding, and its limits", "go": "system/signups", "goLabel": "Open Sign-ups",
  "intro": "The quick read that runs when someone presses the button on the sign-up page. The aim is one true finding about their own website inside 60 seconds.",
  "steps": ["Open System, then Sign-ups, and read First finding.", "Median and worst are the seconds from the button to the first finding reaching the page.",
            "Quick reads today shows today's count against the day's ceiling, and what they cost."],
  "notes": ["A fact is a sentence copied from the page. It is shown only if those words are on that page and a second look agrees it is a real statement.",
            "A contradiction is shown only if both sentences are on their pages and a second look agrees they are about the same thing and disagree.",
            "A quick read needs a passed Turnstile check. With no Turnstile key set, none can start from the form.",
            "Limits: one for each website, a number a day from one visitor address, a ceiling a day across everyone, a page limit and a cost limit for each read. You are told once when the day's ceiling is reached.",
            "When a limit refuses a quick read the sign-up is still taken and the link is still sent. The full check is not affected.",
            "A quick read never uses up a website's one full check.",
            "Someone can run a quick read on a website that is not theirs and see up to three public facts from it. Nothing private is shown and no sign-in is given.",
            "The setting quick_show_at_once turns the display off. Then nothing shows until the link is clicked."],
  "why": ["A person sees something true about their own site before they open their email."]},
 {"slug": "return-emails", "group": "Operator", "operator": True, "title": "Return emails after an abandoned Checkout", "go": "system/signups", "goLabel": "Open Sign-ups",
  "intro": "Someone who reached Stripe's page and left can be sent a link that takes them back to where they were. The switch is checkout_return_emails and it is off.",
  "steps": ["Open System, then Sign-ups, and read After an abandoned Checkout.", "The counts show how many reached Checkout, left, were emailed, came back and subscribed."],
  "notes": ["Two emails at most: one an hour after, one the next day. None to anyone who has subscribed, unsubscribed, bounced or come back.",
            "The link belongs to one person, works once and lasts 7 days. Opening it shows a button; pressing the button uses it. Programs that scan email open links, so opening alone uses nothing.",
            "A person with a finished free check is signed in and lands on their results. Nothing is run again.",
            "A person with no company yet gets a fresh Checkout on the same sign-up record. An old Checkout is never reused. If their email matches the website they are also offered the free check.",
            "A used or expired link asks them to sign in by email.",
            "Each email has one-click unsubscribe and the company footer.",
            "By default they go only to people who ticked the product news box. The setting return_news_only changes that. Whether they count as marketing email is a question for the solicitor.",
            "We do not hear the moment someone closes Stripe's page. Left means they reached Checkout and had not paid an hour later."],
  "why": ["A person who meant to subscribe gets back in without filling in the form again."]},
]
tail = '''       "Pooling one company's text with another's is not built. The setting for it is off."
      ]
     }
    ];'''
block = ",\n".join("     " + json.dumps(e, indent=1, ensure_ascii=False).replace("\n", "\n     ") for e in NEW)
js = rep(js, tail, tail[:-7] + "     },\n" + block + "\n    ];")
html = rep(html, '''.fc-label { flex:1; }''', '''.fc-label { flex:1; } .fc-why { display:block; font-size:12.5px; color:var(--muted); margin-top:2px; } .fc-stalled .fc-dot { background:#C0392B; border-color:#C0392B; animation:none; } .fc-stalled .fc-state, .fc-slow .fc-state { color:#8E2A1F; }
.fq h3 { font:700 11px 'Manrope',sans-serif; letter-spacing:.08em; text-transform:uppercase; margin:16px 0 8px; } .fq blockquote { margin:0; padding-left:12px; border-left:2px solid var(--ink); font-size:15px; } .fq .fq-src { margin:4px 0 14px 14px; } .fq .fq-about { font-weight:700; font-size:13px; margin:0 0 4px; } .fq-clash { border:1px solid #C0392B; padding:2px 16px; margin:0 0 8px; } .fq-clash blockquote { border-left-color:#C0392B; }
.panel.warn { border-top:4px solid #C0392B; }''')
for n in ("app.js", "index.html"):
    shutil.copy(APP / n, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/%s.before-quick" % n)
(APP / "app.js").write_text(js); (APP / "index.html").write_text(html); print("patched app.js and index.html")
