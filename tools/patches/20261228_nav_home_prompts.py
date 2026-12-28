#!/usr/bin/env python3
"""Left menu that scrolls and folds, a Home page (status and things to do), and Prompt tracking as its own group.
Idempotent, anchor-checked: any mismatch aborts before anything is written. Backs up both files first."""
import json, pathlib, shutil, sys, time

APP = pathlib.Path(__file__).resolve().parents[2] / "app"
js_p, html_p = APP / "app.js", APP / "index.html"
js, html = js_p.read_text(), html_p.read_text()
if "function homePage()" in js:
    sys.exit("already applied")


def rep(s, a, b, what):
    if s.count(a) != 1:
        sys.exit("anchor %r found %d times: nothing written" % (what, s.count(a)))
    return s.replace(a, b)


# ---- the page list
js = rep(js, 'var tabs = [{ label: "Overview", title: "Sources", group: SG, open: sourcesPage },',
         'var PT = "Prompt tracking";\n    var tabs = [{ label: "Home", open: homePage },\n                { label: "Overview", title: "Sources", group: SG, open: sourcesPage },', "tabs start")
a = js.index('                { label: "AI answers", group: CL, open: aiAnswers,'); b = js.index("\n", a)
js = js[:a] + js[b + 1:]
js = rep(js, '                { label: "Forum list", group: "Forum tracking", open: forumList,',
         '''                { label: "Overview", title: "Prompt tracking", group: PT, open: promptOverview, count: "/rest/v1/answer_question?select=id&" + T + "&limit=1", countTitle: "Questions put to AI assistants" },
                { label: "Coverage", title: "Prompt coverage", group: PT, open: promptCoverage },
                { label: "Sources", title: "Prompt sources", group: PT, open: promptSources },
                { label: "Who is named", group: PT, open: promptBrands },
                { label: "Forum list", group: "Forum tracking", open: forumList,''', "forum list row")

# ---- the menu folds
js = rep(js, "    var heads = {};\n    tabs.forEach(function (t, i) {",
         '''    var heads = {}, SHUT = "vc.nav.shut." + c.id, shut = {};
    try { shut = JSON.parse(localStorage.getItem(SHUT) || "{}") || {}; } catch (e) { shut = {}; }
    function fold() {
      tabs.forEach(function (t) { if (t.group && !t.account) t.btn.hidden = !!shut[t.group]; });
      Object.keys(heads).forEach(function (g) { heads[g].classList.toggle("shut", !!shut[g]); heads[g].setAttribute("aria-expanded", shut[g] ? "false" : "true"); });
    }
    function goTo(slug) { tabs.forEach(function (t, i) { if (slugOf(t) === slug) go(i); }); }
    tabs.forEach(function (t, i) {''', "heads")
js = rep(js, 'h.addEventListener("click", function () { go(i); }); heads[t.group] = h;',
         'h.addEventListener("click", function () { shut[t.group] = !shut[t.group]; try { localStorage.setItem(SHUT, JSON.stringify(shut)); } catch (e) {} fold(); }); heads[t.group] = h;', "head click")
js = rep(js, "    function select(i, quiet) { tabs.forEach(function (t, j) {",
         "    fold();\n    function select(i, quiet) { if (tabs[i].group && shut[tabs[i].group]) { shut[tabs[i].group] = false; fold(); } tabs.forEach(function (t, j) {", "select")

# ---- the pages
a = js.index("    function aiAnswers() {"); b = js.index("\n    // ---- Pain points and benefits:", a)
NEW = r'''    // ---- Home: what needs a person, then where things stand. What is waiting comes first.
    function num(n) { return (n || 0).toLocaleString("en-GB"); }
    function day(x, long) { return new Date(x).toLocaleDateString("en-GB", { day: "numeric", month: long ? "long" : "short" }); }
    function homePage() {
      var wrap = el("div"); pane.appendChild(wrap); wrap.appendChild(el("p", "empty", "Loading\u2026"));
      authed(function (tk) { return call("/rest/v1/rpc/dashboard", { method: "POST", body: { t: c.id } }, tk); }).then(function (r) {
        if (!wrap.isConnected) return; wrap.textContent = "";
        var d = r.ok && r.data; if (!d) { wrap.appendChild(el("p", "empty", fail(r, "This could not be loaded."))); return; }
        var a = d.answers || {}, todo = [];
        function add(n, one, many, why, slug, label) { if (n > 0) todo.push({ text: n === 1 ? one : many.replace("#", num(n)), why: why, slug: slug, label: label }); }
        add(d.setup, "1 set-up proposal is waiting for your decision", "# set-up proposals are waiting for your decision", "Forum tracking uses them to decide what to look for.", "set-up", "Open Set-up");
        add(d.contradictions, "Your documents disagree with each other in 1 place", "Your documents disagree with each other in # places", "Until someone settles it, neither version is used on a page.", "contradictions", "Settle");
        add(d.external, "Another website says something different from your documents in 1 place", "Other websites say something different from your documents in # places", "Say which is right, so the wrong one can be followed up.", "external-contradictions", "Review");
        add(d.versions, "1 document may be a newer version of one we already hold", "# documents may be newer versions of ones we already hold", "Confirm which one stands, so old figures are set aside.", "documents", "Open Documents");
        add(d.facts_waiting, "1 fact is waiting to be checked by a person", "# facts are waiting to be checked by a person", "They are not used on any page until they are confirmed.", "unverified-facts", "Check");
        add(d.pages_unapproved, "1 page is written and waiting for your approval", "# pages are written and waiting for your approval", "Nothing is ready for your website until it is approved.", "product-pages", "Open Product pages");
        add(d.pages_newer, "1 approved page has a newer version", "# approved pages have a newer version", "The facts behind them changed after you approved.", "product-pages", "Open Product pages");
        add(d.pages_not_placed, "1 approved page is not on your website yet", "# approved pages are not on your website yet", "Copy each one to your site, then mark it as placed.", "product-pages", "Open Product pages");
        add(a.wrong, "1 answer from an AI assistant disagreed with your facts", "# answers from AI assistants disagreed with your facts", "Read what was said. Sometimes it is our fact that needs correcting.", "prompt-coverage", "See the answers");
        var p1 = el("div", "panel"); wrap.appendChild(p1); p1.appendChild(el("h2", null, "Things to do"));
        if (!todo.length) p1.appendChild(el("p", "hint", "Nothing is waiting for you."));
        todo.forEach(function (x) { var row = el("div", "todo"), tx = el("div"), b = el("button", "btn ghost", x.label); b.type = "button";
          tx.appendChild(el("b", null, x.text + ".")); tx.appendChild(el("span", "hint", x.why)); b.addEventListener("click", function () { goTo(x.slug); }); row.appendChild(tx); row.appendChild(b); p1.appendChild(row); });
        var p2 = el("div", "panel"); wrap.appendChild(p2); p2.appendChild(el("h2", null, "Where things stand"));
        var tiles = el("div", "tiles"); p2.appendChild(tiles);
        function tile(head, big, what, sub, slug) { var t = el("button", "tile"); t.type = "button"; t.appendChild(el("span", "tile-h", head)); t.appendChild(el("b", "big", big)); t.appendChild(el("span", "sub", what)); if (sub) t.appendChild(el("span", "sub dim", sub)); t.addEventListener("click", function () { goTo(slug); }); tiles.appendChild(t); }
        tile("Sources", num(d.documents), "documents held", (d.unread ? num(d.unread) + " not read yet. " : "") + (d.last_scan ? "Website last read " + day(d.last_scan) + "." : "Website not read yet."), "sources");
        tile("Facts", num(d.facts_stand), "facts in use", num(d.facts_confirmed) + " of them confirmed by a person.", "verified-facts");
        tile("Pages", num(d.pages), "product pages written", num(d.pages_placed) + " on your website.", "product-pages");
        tile("AI answers", a.n ? a.wrong + " of " + a.n : "0", a.n ? "answers about your products were wrong" : "answers collected so far", a.n ? (a.days < 5 ? "Day " + a.days + " of 5: a first look, not a reading." : "Asked on " + a.days + " days.") + (a.cat_n ? " Named in " + a.cat_named + " of " + a.cat_n + " answers to questions with no brand." : "") : "", "prompt-tracking");
        tile("Conversations", num(d.threads_open), "open on the forum list", num(d.threads_new) + " found in the last 7 days.", "forum-list");
      });
    }

    // ---- Prompt tracking: a fixed set of questions put to AI assistants again and again. Four pages read one result.
    var EN = { chatgpt: "ChatGPT", gemini: "Gemini", perplexity: "Perplexity", google_aim: "Google AI Mode" }, ECOL = { chatgpt: "#102941", gemini: "#B4691F", perplexity: "#2F7F86", google_aim: "#7A4E9A" };
    function prompts(lead, draw) {
      pane.appendChild(el("p", "lead", lead));
      var wrap = el("div"); pane.appendChild(wrap); wrap.appendChild(el("p", "empty", "Loading\u2026"));
      authed(function (tk) { return call("/rest/v1/rpc/prompt_tracking", { method: "POST", body: { t: c.id } }, tk); }).then(function (r) {
        if (!wrap.isConnected) return; wrap.textContent = "";
        var d = r.ok && r.data;
        if (!d || !(d.questions || []).length) { wrap.appendChild(el("p", "empty", r.ok ? "No questions have been chosen yet." : fail(r, "This could not be loaded."))); return; }
        d.engs = Object.keys(EN).filter(function (e) { return (d.series || []).some(function (s) { return s.engine === e; }); });
        d.facts = d.questions.filter(function (q) { return q.kind === "fact"; }); d.cats = d.questions.filter(function (q) { return q.kind === "category"; });
        var days = d.days || 0;
        wrap.appendChild(el("p", days < 5 ? "ckflag bad" : "hint", !days ? "The questions are chosen. No answers have been collected yet." : days < 5 ? "Day " + days + " of 5. An assistant gives a different answer each time it is asked, so one day is a draw, not a reading. Treat everything here as a first look until five days are in." : "Asked on " + days + " different days, most recently " + day(d.last_run, true) + "."));
        if (days) draw(wrap, d);
      });
    }
    function panel(wrap, title, hint) { var p = el("div", "panel"); wrap.appendChild(p); p.appendChild(el("h2", null, title)); if (hint) p.appendChild(el("p", "hint", hint)); return p; }
    function table(p, heads) { var tb = el("table", "spec"), hr = el("tr"); heads.forEach(function (h) { hr.appendChild(el("th", null, h)); }); tb.appendChild(hr); p.appendChild(tb); return tb; }
    function row(tb, cells, bad) { var tr = el("tr"); cells.forEach(function (v, i) { var td = el("td"); if (v && v.nodeType) td.appendChild(v); else td.textContent = v; if (bad && bad[i]) td.className = "bad"; tr.appendChild(td); }); tb.appendChild(tr); return tr; }
    function of(a, n) { return n ? a + " of " + n : "not asked"; }
    function promptOverview() {
      prompts("What AI assistants say when someone asks about your products. The questions are fixed and come from your own facts. They are asked again and again, so you can see whether the answers change once your pages are on your website.", function (wrap, d) {
        var S = d.series, M = { wrong: ["Wrong answers", "n", "wrong"], right: ["Right answers", "n", "right"], named: ["Named you, no brand in the question", "cat_n", "cat_named"], cited: ["Your website among the sources", "with_sources", "cited"] };
        function sum(e, k) { return S.reduce(function (a, s) { return a + (s.engine === e ? s[k] || 0 : 0); }, 0); }
        var p1 = panel(wrap, "The reading so far", "Each assistant is its own row. The rows are never added together, because each assistant finds its answers a different way.");
        var tb = table(p1, ["Assistant", "Wrong", "No specific answer", "Right", "Named you when no brand was in the question", "Your website among its sources"]);
        d.engs.forEach(function (e) { var n = sum(e, "n"); row(tb, [EN[e], of(sum(e, "wrong"), n), of(sum(e, "absent"), n), of(sum(e, "right"), n), of(sum(e, "cat_named"), sum(e, "cat_n")), of(sum(e, "cited"), sum(e, "with_sources"))], [0, sum(e, "wrong") > 0]); });
        var failed = d.engs.reduce(function (a, e) { return a + sum(e, "failed"); }, 0);
        if (failed) p1.appendChild(el("p", "hint", failed + " question" + (failed === 1 ? "" : "s") + " got no answer because of a fault at the provider. Those are left out of every count, not counted as wrong."));
        var p2 = panel(wrap, "Day by day", "One point for each day the questions were asked. A move smaller than about 15 points between two days is the assistants varying, not a change.");
        var seg = el("div", "seg"), holder = el("div"), cur = "wrong"; p2.appendChild(seg); p2.appendChild(holder);
        var dates = []; S.forEach(function (s) { if (dates.indexOf(s.d) < 0) dates.push(s.d); }); dates.sort();
        function cell(e, dt, m) { var s = S.filter(function (x) { return x.engine === e && x.d === dt; })[0]; return s && s[M[m][1]] ? { a: s[M[m][2]], n: s[M[m][1]] } : null; }
        function paint() {
          holder.textContent = "";
          if (dates.length > 1) {
            var W = 720, H = 230, L = 44, R = 130, T = 14, B = 30, ns = "http://www.w3.org/2000/svg", top = 0;
            d.engs.forEach(function (e) { dates.forEach(function (dt) { var x = cell(e, dt, cur); if (x) top = Math.max(top, x.a / x.n); }); }); top = Math.max(.1, Math.ceil(top * 10) / 10);
            var svg = document.createElementNS(ns, "svg"); svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("class", "chart"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", M[cur][0] + " by day, one line for each assistant. The table below gives the same figures.");
            function mk(tag, at, text) { var n = document.createElementNS(ns, tag); Object.keys(at).forEach(function (k) { n.setAttribute(k, at[k]); }); if (text != null) n.textContent = text; svg.appendChild(n); return n; }
            function X(i) { return L + (W - L - R) * i / (dates.length - 1); } function Y(v) { return T + (H - T - B) * (1 - v / top); }
            [0, top / 2, top].forEach(function (v) { mk("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "rgba(16,41,65,.14)" }); mk("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end", "class": "ax" }, Math.round(v * 100) + "%"); });
            dates.forEach(function (dt, i) { if (dates.length <= 8 || i % Math.ceil(dates.length / 8) === 0 || i === dates.length - 1) mk("text", { x: X(i), y: H - 8, "text-anchor": "middle", "class": "ax" }, day(dt)); });
            var ends = [];
            d.engs.forEach(function (e) { var pts = []; dates.forEach(function (dt, i) { var x = cell(e, dt, cur); if (x) pts.push([X(i), Y(x.a / x.n)]); });
              if (pts.length > 1) mk("polyline", { points: pts.map(function (p) { return p.join(","); }).join(" "), fill: "none", stroke: ECOL[e], "stroke-width": 2 });
              pts.forEach(function (p) { mk("circle", { cx: p[0], cy: p[1], r: 3.5, fill: ECOL[e] }); }); if (pts.length) ends.push({ e: e, y: pts[pts.length - 1][1] }); });
            ends.sort(function (a, b) { return a.y - b.y; }).forEach(function (x, i, all) { if (i && x.y - all[i - 1].y < 14) x.y = all[i - 1].y + 14; mk("text", { x: W - R + 10, y: x.y + 4, fill: ECOL[x.e], "class": "ax lab" }, EN[x.e]); });
            holder.appendChild(svg);
          } else holder.appendChild(el("p", "hint", "One day so far. The line starts when the second day is in."));
          var tb2 = table(holder, ["Day"].concat(d.engs.map(function (e) { return EN[e]; })));
          dates.forEach(function (dt) { row(tb2, [day(dt, true)].concat(d.engs.map(function (e) { var x = cell(e, dt, cur); return x ? x.a + " of " + x.n : "not asked"; }))); });
        }
        Object.keys(M).forEach(function (m) { var b = el("button", "segb", M[m][0]); b.type = "button"; b.setAttribute("aria-pressed", m === cur ? "true" : "false"); b.addEventListener("click", function () { cur = m; Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg.appendChild(b); });
        paint();
        var placed = d.facts.filter(function (q) { return q.placed_at; });
        var p3 = panel(wrap, "Before and after your pages");
        if (!placed.length) p3.appendChild(el("p", "hint", "None of these products has its page on your website yet, so everything here is the before. When you mark a page as on your website, answers from that day on are counted apart."));
        else { var tb3 = table(p3, ["Assistant", "Right before the page was up", "Right since"]);
          d.engs.forEach(function (e) { var b = [0, 0], af = [0, 0]; placed.forEach(function (q) { (((q.cells || {})[e] || {}).runs || []).forEach(function (r) { if (r.v !== "right" && r.v !== "wrong" && r.v !== "absent") return; var t = r.d >= q.placed_at.slice(0, 10) ? af : b; t[1]++; if (r.v === "right") t[0]++; }); }); row(tb3, [EN[e], of(b[0], b[1]), of(af[0], af[1])]); });
          p3.appendChild(el("p", "hint", placed.length + " of " + d.facts.length + " questions are about a product whose page is on your website. Other things change over the same weeks, so read this beside the products whose pages are not up yet.")); }
        var p4 = panel(wrap, "What was asked, and how", "Set " + d.cohort + ", fixed on " + day(d.frozen_at, true) + ": " + d.facts.length + " questions about your facts and " + d.cats.length + " with no brand in them. The questions do not change, so one day can be compared with another.");
        var tb4 = table(p4, ["Assistant", "Model that answered", "Since"]);
        d.engs.forEach(function (e) { var seen = []; S.filter(function (s) { return s.engine === e; }).forEach(function (s) { if (!seen.length || seen[seen.length - 1].m !== s.model) seen.push({ m: s.model, d: s.d }); });
          seen.forEach(function (x, i) { row(tb4, [i ? "" : EN[e], x.m + (i ? " (changed)" : ""), day(x.d, true)], [0, i > 0]); }); });
        p4.appendChild(el("p", "hint", "If a provider changes its model, the answers can move for that reason alone. A change is marked here."));
        p4.appendChild(el("p", "hint", "How to read it. The assistants are asked by program, signed out, with web search on, from your country. That is close to, but not the same as, what a person sees in the app. Each answer is scored by a model against your fact as it stood when the question was fixed. A wrong score is worth checking by eye, and sometimes it is our fact that needs correcting."));
      });
    }
    function promptCoverage() {
      prompts("Every question, and how each assistant answered it each time. Questions with the most gaps come first.", function (wrap, d) {
        var seg = el("div", "seg"), holder = el("div"), kind = "fact"; wrap.appendChild(seg); wrap.appendChild(holder);
        function gap(q, e) { var x = (q.cells || {})[e]; if (!x) return 0; return q.kind === "fact" ? (x.wrong > 0 || (x.right === 0 && x.n > x.failed) ? 1 : 0) : (x.named === 0 && x.n > x.failed ? 1 : 0); }
        function gaps(q) { return d.engs.reduce(function (a, e) { return a + gap(q, e); }, 0); }
        var WORD = { right: "right", wrong: "wrong", absent: "no specific answer", named: "named you", not_named: "did not name you" }, CLS = { right: "r", wrong: "w", absent: "a", named: "r", not_named: "a" };
        function paint() {
          holder.textContent = ""; var list = (kind === "fact" ? d.facts : d.cats).slice().sort(function (a, b) { return gaps(b) - gaps(a) || b.score - a.score; });
          var p = panel(holder, kind === "fact" ? "Questions about your facts" : "Questions with no brand in them", kind === "fact" ? "Each names a product and has one right answer, taken from your documents. A gap is an assistant that gave a wrong answer, or never gave the right one." : "Written from what people are seen asking in public. A gap is an assistant that never named you.");
          var key = el("p", "hint dots"); [["r", kind === "fact" ? "right" : "named you"], kind === "fact" ? ["w", "wrong"] : null, ["a", kind === "fact" ? "no specific answer" : "did not name you"]].filter(Boolean).forEach(function (k) { key.appendChild(el("i", "dot " + k[0])); key.appendChild(document.createTextNode(k[1] + "   ")); }); key.appendChild(document.createTextNode("One mark for each day asked, oldest first. Select a question to read the answers.")); p.appendChild(key);
          var tb = table(p, ["Question"].concat(d.engs.map(function (e) { return EN[e]; })).concat(["Gaps"]));
          list.forEach(function (q) {
            var qc = el("div"); qc.appendChild(el("b", null, q.question)); if (q.product) qc.appendChild(el("span", "hint", q.product));
            var cells = [qc].concat(d.engs.map(function (e) { var x = (q.cells || {})[e], s = el("span", "dots"); if (!x) { s.textContent = "not asked"; return s; }
              var said = []; x.runs.forEach(function (r) { if (!r.answer) { said.push("no answer"); return; } s.appendChild(el("i", "dot " + CLS[r.v])); said.push(WORD[r.v]); }); s.setAttribute("aria-label", said.join(", ")); s.title = said.join(", "); return s; }));
            var g = gaps(q), tr = row(tb, cells.concat([g + " of " + d.engs.length]), cells.map(function () { return 0; }).concat([g > 0])); tr.className = "rowlink"; tr.tabIndex = 0; tr.setAttribute("role", "button"); tr.setAttribute("aria-expanded", "false");
            var more = null;
            function toggle() {
              if (more) { more.remove(); more = null; tr.setAttribute("aria-expanded", "false"); return; }
              more = el("tr", "rowmore"); var td = el("td"); td.colSpan = d.engs.length + 2; more.appendChild(td); tr.setAttribute("aria-expanded", "true");
              var sig = el("div", "sigs");
              if (q.kind === "fact") { td.appendChild(el("p", "hint", "Your fact: " + q.expected)); sig.appendChild(el("span", "sig", "Importance " + q.importance + " of 5")); if (q.why) td.appendChild(el("p", "hint", "Why it matters: " + q.why));
                sig.appendChild(el("span", "sig", q.search_volume ? num(q.search_volume) + " searches a month for \u201c" + q.search_query + "\u201d" : "No searches reported for \u201c" + q.search_query + "\u201d")); }
              else if (q.why) td.appendChild(el("p", "hint", q.why));
              if (q.heard) sig.appendChild(el("span", "sig", "Heard in " + q.heard + " conversation" + (q.heard === 1 ? "" : "s")));
              if (q.placed_at) sig.appendChild(el("span", "sig", "Page on your website since " + day(q.placed_at)));
              if (sig.children.length) td.appendChild(sig);
              d.engs.forEach(function (e) { var x = (q.cells || {})[e]; if (!x) return;
                x.runs.slice().reverse().forEach(function (r, i) { if (!r.answer) return; var w = el("details", "more"), su = el("summary"); su.appendChild(el("b", null, EN[e] + ", " + day(r.d) + ": ")); su.appendChild(document.createTextNode(WORD[r.v] + (r.note ? ". " + r.note : "") + (q.kind === "category" && r.first ? ". First named: " + r.first : "")));
                  w.appendChild(su); w.appendChild(el("p", "hint", r.answer + (r.answer.length >= 900 ? "\u2026" : ""))); if ((r.sources || []).length) w.appendChild(el("p", "hint", "Sources it gave: " + r.sources.map(function (u) { return u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 70); }).join(", ")));
                  if (!i && r.v === "wrong") w.open = true; td.appendChild(w); }); });
              tr.parentNode.insertBefore(more, tr.nextSibling);
            }
            tr.addEventListener("click", toggle); tr.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle(); } });
          });
        }
        [["fact", "About your facts (" + d.facts.length + ")"], ["category", "No brand in the question (" + d.cats.length + ")"]].forEach(function (k) { var b = el("button", "segb", k[1]); b.type = "button"; b.setAttribute("aria-pressed", k[0] === kind ? "true" : "false"); b.addEventListener("click", function () { kind = k[0]; Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg.appendChild(b); });
        paint();
      });
    }
    function promptSources() {
      prompts("The websites the assistants gave as their sources when answering your questions. These are the pages that shape what an assistant says about you.", function (wrap, d) {
        var n = d.answers_with_sources || 0, mine = (d.sources || []).filter(function (s) { return d.domain && (s.host === d.domain || s.host.slice(-d.domain.length - 1) === "." + d.domain); });
        var p = panel(wrap, "Most used sources", "Counted over the " + num(n) + " answers that gave any source. A website counts once for each answer it appears in, however many of its pages were used.");
        if (d.domain && !mine.length) p.appendChild(el("p", "ckflag bad", d.domain + " is not among the 40 most used sources."));
        var tb = table(p, ["Website", "Answers that used it", "Share of answers with sources", "Assistants"]);
        (d.sources || []).forEach(function (s) { var me2 = mine.indexOf(s) >= 0, nm = el("span"); nm.appendChild(el(me2 ? "b" : "span", null, s.host)); if (me2) nm.appendChild(el("span", "sig", "You"));
          row(tb, [nm, num(s.answers), n ? Math.round(100 * s.answers / n) + "%" : "", s.engines + " of " + d.engs.length]); });
        p.appendChild(el("p", "hint", "Being a source is not the same as being recommended. An assistant can read your page and still name someone else. See Who is named."));
      });
    }
    function promptBrands() {
      prompts("Who the assistants recommend when the question has no brand in it. These questions are written from what people are seen asking in public.", function (wrap, d) {
        var n = d.category_answers || 0, mine = 0; d.cats.forEach(function (q) { d.engs.forEach(function (e) { mine += (((q.cells || {})[e] || {}).named || 0); }); });
        var p = panel(wrap, "Names recommended", "Counted over the " + num(n) + " answers to the " + d.cats.length + " questions with no brand in them.");
        var tb = table(p, ["Name", "Answers that named it", "Named first"]);
        var you = el("span"); you.appendChild(el("b", null, c.name)); you.appendChild(el("span", "sig", "You")); row(tb, [you, mine + " of " + n, ""], [0, mine === 0]);
        (d.brands || []).forEach(function (b) { row(tb, [b.name, b.answers + " of " + n, b.first ? String(b.first) : ""]); });
        if (!(d.brands || []).length) p.appendChild(el("p", "hint", "No names have been read from these answers yet."));
        p.appendChild(el("p", "hint", "The names are read from each answer by a model, as written. The same company under two spellings shows as two rows, and a product range can appear beside its maker. With few questions, one answer moves a row a long way."));
      });
    }
'''
js = js[:a] + NEW + js[b:]

# ---- Help: one entry for each new page; the old AI answers entry goes
i = js.index("var HELP = "); i = js.index("[", i)
help_, end = json.JSONDecoder().raw_decode(js[i:])
help_ = [h for h in help_ if h["slug"] != "ai-answers"]
for h in help_:
    if h["slug"] == "finding-your-way":
        h["steps"][0] = "Use the dark panel on the left to move between the main areas. Select a heading such as Sources or Fact checks to fold its pages away, and again to bring them back. The panel scrolls when it is longer than your screen."
        h["steps"].insert(1, "Home is the first page you see. It lists what is waiting for a person, then shows where things stand.")
PTN = "Prompt tracking"
new = [
 {"slug": "home", "group": "Start here", "title": "Home", "go": "home", "goLabel": "Open Home",
  "why": ["You see in one place what is waiting for a person at your company.", "You can tell at a glance how far along your documents, facts, pages and AI answers are."],
  "intro": "What needs doing, then where things stand.",
  "steps": ["Read Things to do first. Each line says what is waiting and why it matters.", "Select the button on a line to go to the page where you deal with it.", "Under Where things stand, each box is a count. Select a box to open the page behind it.", "When nothing is waiting, the list says so."],
  "notes": ["The counts are for your whole company, not only for you. Someone else may clear an item before you do.", "The AI answers box shows wrong answers first. Until five days of answers are in, it says so."]},
 {"slug": "prompt-tracking", "group": PTN, "title": "Prompt tracking", "go": "prompt-tracking", "goLabel": "Open Prompt tracking",
  "why": ["You can see what ChatGPT, Gemini, Perplexity and Google's AI Mode tell people about your products, and where they get it wrong.", "The same questions are asked again over time, so you can see whether the answers change after your pages go on your website."],
  "intro": "A fixed set of questions put to AI assistants, day by day, with each answer scored against your facts.",
  "steps": ["Read the note at the top. Until five days are in, the figures are a first look.", "In The reading so far, each assistant has its own row. Wrong comes before right.", "Under Day by day, choose what to follow: wrong answers, right answers, being named, or your website being a source.", "Before and after your pages compares answers from before a product's page went on your website with answers since.", "What was asked, and how shows which model answered. If a provider changes its model, it is marked."],
  "notes": ["How questions are chosen: for each product we pick the facts where a wrong answer could cause harm or a wrong purchase, such as a weight limit. Each gets an importance from 1 to 5, weighed by how often people search for that kind of question and how often the problem comes up in public conversations.", "Rows are never added together. Each assistant finds its answers a different way.", "An assistant gives a different answer each time. A small move between two days is not a change.", "We cannot promise that an assistant's answers will change. This page is how you find out whether they did."]},
 {"slug": "prompt-coverage", "group": PTN, "title": "Prompt coverage", "go": "prompt-coverage", "goLabel": "Open Prompt coverage",
  "why": ["You can see, question by question, which assistants get your facts wrong.", "You can read exactly what was said."],
  "intro": "Every question, and how each assistant answered it each day.",
  "steps": ["Choose About your facts or No brand in the question.", "Each mark is one day's answer, oldest first. A filled circle is right, a square is wrong, an empty circle is no specific answer.", "Questions with the most gaps come first.", "Select a question to read the answers, the sources given, and why the question was chosen.", "If the assistant is wrong, put the product's page on your website and mark it under Product pages.", "If the assistant is right and our fact is wrong, correct the fact under Fact checks."],
  "notes": ["Answers are scored by a model. A wrong score is worth checking by eye.", "Some product names are shared with other makers' products. An assistant may be answering about a different product."]},
 {"slug": "prompt-sources", "group": PTN, "title": "Prompt sources", "go": "prompt-sources", "goLabel": "Open Prompt sources",
  "why": ["You can see which websites the assistants rely on when they answer questions about your products and your market.", "You can see whether your own website is one of them."],
  "intro": "The websites assistants gave as sources, most used first.",
  "steps": ["Find your own website in the list. It is marked You.", "Look at who is above and around you. These are the pages an assistant reads before it answers.", "A website that is wrong about your products is worth following up under External contradictions."],
  "notes": ["A website counts once for each answer it appears in.", "Being a source is not the same as being recommended."]},
 {"slug": "who-is-named", "group": PTN, "title": "Who is named", "go": "who-is-named", "goLabel": "Open Who is named",
  "why": ["You can see who the assistants recommend when someone asks about a problem you solve without naming a brand.", "You can see whether you are named at all."],
  "intro": "The names assistants recommend for questions with no brand in them.",
  "steps": ["Your company is the first row, whether or not you were named.", "The rows below are the names that were recommended, most often first.", "Named first counts the answers where that name came before any other."],
  "notes": ["Names are read from the answers by a model, as written. One company can appear under two spellings.", "With few questions, a single answer moves a row a long way."]},
]
at = [k for k, h in enumerate(help_) if h["slug"] == "finding-your-way"][0]
help_.insert(at + 1, new[0])
last_cl = max(k for k, h in enumerate(help_) if h["group"] == "Context Layer")
help_[last_cl + 1:last_cl + 1] = new[1:]
body = json.dumps(help_, indent=1, ensure_ascii=False).replace("\n", "\n    ")
js = js[:i] + body + js[i + end:]

# ---- styles
html = rep(html, "body.app .side-nav > div { position:sticky; top:96px; }",
           "body.app .side-nav > div { position:sticky; top:84px; max-height:calc(100vh - 100px); overflow-y:auto; overscroll-behavior:contain; scrollbar-width:thin; scrollbar-color:rgba(250,247,240,.28) transparent; padding-bottom:12px; }", "sticky nav")
html = rep(html, "body.app .side-nav > div { position:static; } body.app .content { padding:22px 19px 60px; }",
           "body.app .side-nav > div { position:static; max-height:none; overflow:visible; } body.app .content { padding:22px 19px 60px; }", "mobile nav")
CSS = """.nav-item.head::after { content:""; width:6px; height:6px; border:solid currentColor; border-width:0 1.5px 1.5px 0; transform:rotate(45deg); opacity:.6; margin:0 4px 3px 0; flex:none; transition:transform .15s; } .nav-item.head.shut::after { transform:rotate(-45deg); margin-bottom:0; }
.todo { display:flex; justify-content:space-between; align-items:center; gap:10px 18px; flex-wrap:wrap; padding:14px 0; border-bottom:1px solid var(--line); } .todo:last-child { border-bottom:0; padding-bottom:2px; } .todo > div { flex:1 1 320px; } .todo .btn { margin:0; flex:none; }
.tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin-top:14px; } .tile { display:flex; flex-direction:column; align-items:flex-start; gap:3px; text-align:left; background:none; border:1px solid var(--line); padding:16px 18px; cursor:pointer; font:inherit; color:inherit; } .tile:hover, .tile:focus-visible { background:rgba(201,225,243,.35); } .tile-h { font:400 9.5px 'DM Mono',monospace; letter-spacing:1.1px; text-transform:uppercase; color:var(--muted); } .tile .sub.dim { color:var(--muted); font-size:11.5px; margin-top:4px; }
.seg { display:flex; flex-wrap:wrap; gap:6px; margin:14px 0 4px; } .segb { background:none; border:1px solid rgba(16,41,65,.3); padding:6px 12px; font:inherit; font-size:13px; color:var(--ink); cursor:pointer; border-radius:20px; } .segb[aria-pressed=true] { background:var(--ink); color:var(--paper); border-color:var(--ink); }
.chart { width:100%; max-width:760px; height:auto; display:block; margin:10px 0 4px; } .chart .ax { font:400 11px 'DM Mono',monospace; fill:#607289; } .chart .lab { font:600 12px 'Manrope',sans-serif; }
.dots { white-space:nowrap; } .dot { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:4px; border:1.5px solid #2E7D5B; vertical-align:middle; } .dot.r { background:#2E7D5B; } .dot.w { background:#a12a1a; border-color:#a12a1a; border-radius:1px; } .dot.a { background:none; border-color:#8a93a0; } p.dots { white-space:normal; }
tr.rowlink { cursor:pointer; } tr.rowlink:hover td, tr.rowlink:focus-visible td { background:rgba(201,225,243,.3); } tr.rowlink td b { font-weight:600; } tr.rowmore td { background:rgba(201,225,243,.18); padding:14px 16px 18px; } td .sig { margin-left:8px; }
"""
html = rep(html, "[hidden] { display:none!important; }", CSS + "[hidden] { display:none!important; }", "css")

stamp = str(int(time.time()))
shutil.copy(js_p, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/app.js.bak-" + stamp)
shutil.copy(html_p, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/index.html.bak-" + stamp)
js_p.write_text(js); html_p.write_text(html)
print("applied; help pages:", len(help_))
