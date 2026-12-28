#!/usr/bin/env python3
"""The Content Planner page, under Context Layer: the guidance pages a company should have, by category, with what
is already on its site, what is proposed and why, and a decision on each. Idempotent, anchor-checked."""
import json, pathlib, sys

APP = pathlib.Path(__file__).resolve().parents[2] / "app"
js_p, html_p = APP / "app.js", APP / "index.html"
js, html = js_p.read_text(), html_p.read_text()
if "function contentPlanner()" in js:
    sys.exit("already applied")


def rep(s, a, b, what):
    if s.count(a) != 1:
        sys.exit("anchor %r found %d times: nothing written" % (what, s.count(a)))
    return s.replace(a, b)


a = js.index('                { label: "Content Planner", open: soon('); b = js.index("\n", a)
js = js[:a] + js[b + 1:]
js = rep(js, '                { label: "Forum list", group: "Forum tracking", open: forumList,', '                { label: "Forum list", group: "Forum tracking", open: forumList,', "forum row")
js = rep(js, '                { label: "Overview", title: "Prompt tracking", group: PT,',
         '                { label: "Content Planner", group: CL, open: contentPlanner },\n                { label: "Overview", title: "Prompt tracking", group: PT,', "tabs")
# the page list ended with the removed row: close it on the row before
js = rep(js, '                { label: "Set-up", group: "Forum tracking", open: setupPage },\n', '                { label: "Set-up", group: "Forum tracking", open: setupPage }];\n', "list end")

a = js.index("    // ---- Home: what needs a person")
NEW = r'''    // ---- Content Planner: the guidance pages a company should have, chosen by the cluster rules. It proposes; a person decides.
    var PK = { pillar: "Category page", type: "Type page", howto: "How-to guide", tool: "Which one for this person", comparison: "Comparison", fitment: "Fits another maker's equipment", safety: "Safety or regulation guide" };
    var OUTLINE = {
      pillar: ["The category named as buyers search for it, in the heading, the title and the first sentence.", "A short answer to what the category is and who it is for.", "A link down to each type page, and to the guides.", "A note saying what the word means here, where it could mean something else."],
      type: ["A first paragraph that answers what this type is and who it is for.", "A table of the products of this type, with the facts that decide between them and the document each comes from.", "The questions people are heard asking, as headings, each answered from your facts.", "A link up to the category page. No link across to other types unless a buyer really crosses between them."],
      howto: ["The method in order: what to settle first, then next.", "At each step, the fact that decides it, from your documents.", "A link to each type page at the point where the reader would choose it.", "What the guide cannot tell the reader, and who should decide instead."],
      tool: ["Starts from the person and their situation, not from the product.", "Each answer narrows to a type, with the reason.", "Says plainly what it cannot tell you."],
      comparison: ["One table, the same rows for each side, every figure with its source document.", "When to choose each, in a sentence apiece.", "The questions people ask about the difference, answered from your facts.", "Links to the two type or product pages it compares."],
      fitment: ["The first sentence answers whether your product fits their equipment, and what decides it.", "A table of which of your products fit which of theirs, each row from a document.", "What must be checked before use, and by whom.", "Their trade marks acknowledged. No claim of approval you do not hold."],
      safety: ["What the rule or risk is, in plain words, with the source named.", "What to check, how often, and who is responsible.", "What your documents say for your products, with the document named.", "Where your guidance ends and a professional's assessment begins."] };
    function contentPlanner() {
      pane.appendChild(el("p", "lead", "The guidance pages your website should have: one for each group of products people search for, guides to choosing, and the comparisons people ask about. These are the pages an AI assistant reads when someone asks about a problem rather than a product. Each is proposed for a reason you can read, and nothing is written until you accept it."));
      wordBar();
      var wrap = el("div"); pane.appendChild(wrap); wrap.appendChild(el("p", "empty", "Loading\u2026"));
      var may = manage || canAnswer();
      function load() {
        authed(function (tk) { return call("/rest/v1/rpc/content_planner", { method: "POST", body: { t: c.id } }, tk); }).then(function (r) {
          if (!wrap.isConnected) return; wrap.textContent = "";
          var ks = (r.ok && r.data || []).filter(function (k) { return (k.pages || []).length; });
          if (!ks.length) { wrap.appendChild(el("p", "empty", r.ok ? "No plan has been made yet. It is made from your products and facts once they are in." : fail(r, "This could not be loaded."))); return; }
          var all = []; ks.forEach(function (k) { k.pages.forEach(function (p) { all.push(p); }); });
          function n(s) { return all.filter(function (p) { return p.status === s; }).length; }
          var sum = panel(wrap, "Where the plan stands"), tb = table(sum, ["Category", "Products", "On your website", "Proposed", "Accepted", "AI assistants named you"]);
          ks.forEach(function (k) { function m(s) { return k.pages.filter(function (p) { return p.status === s && p.intent !== "wrong"; }).length; }
            row(tb, [k.name, String(k.products), String(m("exists")), String(m("proposed")), String(m("accepted") + m("drafted")), k.asked ? k.named + " of " + k.asked + " answers" : "not tracked yet"], [0, 0, 0, 0, 0, k.asked >= 10 && k.named / k.asked < .1]); });
          sum.appendChild(el("p", "hint", n("proposed") + " pages are proposed and " + n("exists") + " are already on your website. The last column is from Prompt tracking: how often the assistants named you when asked about this subject with no brand in the question. We cannot promise a page will change that. Prompt tracking is how you will see whether it did."));
          ks.forEach(function (k) {
            var p = panel(wrap, k.name, "Buyers search for \u201c" + k.head_term + "\u201d" + (k.head_volume ? ", about " + num(k.head_volume) + " times a month" : "") + ". " + k.products + " of your products are in this category" + ((k.types || []).length ? ", in " + k.types.length + " types" : "") + ".");
            function group(title, list, hint) {
              if (!list.length) return; p.appendChild(el("h3", "sect", title + " (" + list.length + ")")); if (hint) p.appendChild(el("p", "hint", hint));
              list.forEach(function (g) { p.appendChild(card(g)); }); }
            function card(g) {
              var d = el("div", "conflict plan"), top = el("div", "sigs"), prio = g.score >= 5 ? "High" : g.score >= 3.5 ? "Medium" : "Low";
              d.appendChild(el("h3", null, g.title));
              top.appendChild(el("span", "sig ai", PK[g.kind]));
              if (g.status === "proposed" && g.intent !== "wrong") top.appendChild(el("span", "sig", prio + " priority"));
              top.appendChild(el("span", "sig", g.volume ? num(g.volume) + " searches a month for \u201c" + g.owns + "\u201d" : "No searches reported for \u201c" + g.owns + "\u201d"));
              if (g.heard) top.appendChild(el("span", "sig", "Asked about in " + g.heard + " conversation" + (g.heard === 1 ? "" : "s")));
              d.appendChild(top);
              if (g.exists_url) { var ln = el("p", "hint"); ln.appendChild(document.createTextNode("Already on your website: ")); var a2 = el("a", null, g.exists_url.replace(/^https?:\/\/(www\.)?/, "")); a2.href = g.exists_url; a2.target = "_blank"; a2.rel = "noopener"; ln.appendChild(a2); d.appendChild(ln); return d; }
              if (g.intent === "wrong") { d.appendChild(el("p", "ckflag bad", "Set aside. People searching \u201c" + g.owns + "\u201d mostly want something else. " + g.intent_note)); return d; }
              if (g.intent === "ok") d.appendChild(el("p", "hint", "The search was checked against the live results: " + g.intent_note));
              d.appendChild(el("p", null, g.why));
              if (g.kind !== "pillar" && g.kind !== "howto" && g.kind !== "tool" && (g.products || []).length <= 12) d.appendChild(el("p", "hint", "Products: " + g.products.join(", ") + "."));
              if (g.facts < 10) d.appendChild(el("p", "ckflag bad", "Only " + g.facts + " facts are in use for these products. The facts come first: a page cannot be written from fewer."));
              else d.appendChild(el("p", "hint", num(g.facts) + " facts in use for the products on this page."));
              if ((g.questions || []).length) { var q = el("details", "more"); q.appendChild(el("summary", null, "What people are heard asking (" + g.questions.length + ")")); var ul = el("ul", "helpsteps"); g.questions.forEach(function (x) { ul.appendChild(el("li", null, x.q + " (" + x.n + " conversation" + (x.n === 1 ? "" : "s") + ")")); }); q.appendChild(ul); d.appendChild(q); }
              var o = el("details", "more"); o.appendChild(el("summary", null, "What goes on a page of this kind")); var ol = el("ul", "helpsteps"); OUTLINE[g.kind].forEach(function (x) { ol.appendChild(el("li", null, x)); }); o.appendChild(ol); d.appendChild(o);
              if (g.status !== "proposed") { d.appendChild(el("p", "hint", (g.status === "accepted" ? "Accepted" : g.status === "rejected" ? "Not wanted" : "Written") + (g.decided_at ? " on " + day(g.decided_at, true) : "") + (g.reason ? ": " + g.reason : "."))); }
              if (may && g.status !== "drafted") {
                var acts = el("div", "pacts"), msg = el("span", "note"), why = document.createElement("input"); why.type = "text"; why.className = "whybox"; why.placeholder = "Reason, if it is not wanted"; why.setAttribute("aria-label", "Reason");
                function send(choice) { if (choice !== "reset" && needWord()) return; if (choice === "reject" && why.value.trim().length < 5) { msg.textContent = "Say why in the box first."; why.focus(); return; }
                  d.classList.add("busy"); authed(function (tk) { return call("/rest/v1/rpc/plan_decide", { method: "POST", body: { p_page: g.id, p_choice: choice, p_text: choice === "reject" ? why.value : "", p_on_word_of: word() } }, tk); }).then(function (x) { d.classList.remove("busy"); if (x.ok) load(); else msg.textContent = fail(x, "That could not be saved."); }); }
                if (g.status === "proposed") { var ok = el("button", "btn", "Accept this page"), no = el("button", "btn ghost", "Not wanted"); ok.type = no.type = "button"; ok.addEventListener("click", function () { send("accept"); }); no.addEventListener("click", function () { send("reject"); }); acts.appendChild(ok); acts.appendChild(why); acts.appendChild(no); }
                else { var un = el("button", "linkish", "Undo this decision"); un.type = "button"; un.addEventListener("click", function () { send("reset"); }); acts.appendChild(un); }
                acts.appendChild(msg); d.appendChild(acts);
              }
              return d;
            }
            var ps = k.pages;
            group("Proposed", ps.filter(function (g) { return g.status === "proposed" && g.intent !== "wrong"; }), "Highest priority first. Priority weighs the kind of page, how often the search is made, how often the subject comes up in conversations, and whether the assistants leave you out.");
            group("Accepted", ps.filter(function (g) { return g.status === "accepted" || g.status === "drafted"; }));
            group("Already on your website", ps.filter(function (g) { return g.status === "exists"; }), "Matched by title and address. If a match is wrong, tell us through Help.");
            group("Set aside", ps.filter(function (g) { return g.intent === "wrong" && g.status === "proposed"; }));
            group("Not wanted", ps.filter(function (g) { return g.status === "rejected"; }));
          });
        });
      }
      load();
    }

'''
js = js[:a] + NEW + js[a:]

i = js.index("var HELP = "); i = js.index("[", i)
help_, end = json.JSONDecoder().raw_decode(js[i:])
help_ = [h for h in help_ if h["slug"] != "coming-next"]
new = {"slug": "content-planner", "group": "Context Layer", "title": "Content Planner", "go": "content-planner", "goLabel": "Open Content Planner",
       "why": ["You get a plan of the guidance pages your website should have, with the reason for each one.", "You can see which pages you already have, so nothing is planned twice.", "These are the pages an AI assistant reads when someone asks about a problem instead of a product."],
       "intro": "The guidance pages your website should have, by category, with what you already have and what is proposed.",
       "steps": ["Read Where the plan stands. Each row is a category of your products. The last column shows how often AI assistants name you on that subject today.",
                 "Open a category. Proposed pages come first, highest priority first.",
                 "Each proposed page shows its kind, the search it answers, how often that search is made, and how often the subject comes up in public conversations.",
                 "Open What people are heard asking to see the questions the page must answer.",
                 "Open What goes on a page of this kind to see what the page will contain.",
                 "Select Accept this page if you want it. If you do not, write the reason and select Not wanted. Either can be undone."],
       "notes": ["How pages are chosen. Your products are grouped into categories people search for, and into types by who each product is for. Each page answers one search and no other page competes with it.",
                 "A type page is proposed only where two or more of your products share the type. Where one product stands alone, its own page is the answer.",
                 "Comparisons and safety guides are proposed only where people are seen asking, and are capped at a few for each category.",
                 "A search that is far bigger than the others around it is checked against the live results. If people searching it want something else, the page is set aside and the reason is shown.",
                 "Priority is High, Medium or Low. It is a judgement from the signals shown, not a forecast of visits.",
                 "Nothing here is written or put on your website. Accepting a page puts it in line to be written from your facts, for your approval.",
                 "We cannot promise that a page will be cited by an AI assistant. Prompt tracking shows whether the answers change."]}
at = max(k for k, h in enumerate(help_) if h["group"] == "Context Layer")
help_.insert(at + 1, new)
for h in help_:
    if h["slug"] == "finding-your-way":
        h["steps"] = [s.replace(" Forum tracking and Content Planner are listed but not open yet.", "") for s in h["steps"]]
js = js[:i] + json.dumps(help_, indent=1, ensure_ascii=False).replace("\n", "\n    ") + js[i + end:]

html = rep(html, "td.lead-cell { font-weight:600; }", "td.lead-cell { font-weight:600; } .conflict.plan { padding:18px 20px; margin-top:12px; } .conflict.plan h3 { margin:0 0 8px; } .conflict.plan .pacts { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:12px; } .conflict.plan .btn { margin:0; } .whybox { flex:1 1 220px; max-width:340px; font:inherit; font-size:13.5px; padding:8px 10px; border:1px solid rgba(16,41,65,.3); background:var(--paper); color:var(--ink); } h3.sect { margin:22px 0 2px; font-size:15px; }", "css")
js_p.write_text(js); html_p.write_text(html)
print("applied; help pages:", len(help_))
