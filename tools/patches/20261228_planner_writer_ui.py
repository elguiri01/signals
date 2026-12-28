#!/usr/bin/env python3
"""Content Planner page, second part: more kinds of page are offered, grouped by kind so a long list can be read;
an accepted page is written and its draft, and the questions the documents could not answer, are shown; wording
that assumed one trade ("this person", "products") is made to fit any company. Idempotent, anchor-checked."""
import json, pathlib, sys

APP = pathlib.Path(__file__).resolve().parents[2] / "app"
js_p = APP / "app.js"
js = js_p.read_text()
if "KIND_ORDER" in js:
    sys.exit("already applied")


def rep(a, b, what):
    global js
    if js.count(a) != 1:
        sys.exit("anchor %r found %d times: nothing written" % (what, js.count(a)))
    js = js.replace(a, b)


a = js.index("    var PK = { pillar:"); b = js.index("    function contentPlanner() {")
js = js[:a] + r'''    var PK = { pillar: "Category page", type: "Type page", howto: "How to choose", tool: "Which one do I need", comparison: "Comparison", setting: "For a sector or setting", problem: "A problem solved",
               explainer: "Explainer", safety: "Rules, standards and safe use", cost: "Cost and ways to buy", fitment: "For use with another maker's equipment" };
    var KIND_ORDER = ["pillar", "type", "howto", "tool", "comparison", "setting", "problem", "explainer", "safety", "cost", "fitment"];
    var OUTLINE = {
      pillar: ["The category named as buyers search for it, in the heading, the title and the first sentence.", "A short answer to what the category is and who it is for.", "A link down to each type page, and to the guides.", "A note saying what the word means here, where it could mean something else."],
      type: ["A first paragraph that says what this type is and who it is for.", "A table of what you sell of this type, with the figures your documents state.", "The questions people are heard asking, as headings, each answered from your facts.", "A link up to the category page."],
      howto: ["The things to settle, in the order a buyer should settle them.", "At each step, the fact that decides it, from your documents.", "A link to each type page at the point where the reader would choose it."],
      tool: ["Starts from the buyer's situation, not from what you sell.", "Each situation narrows to a type, with the reason.", "Does not decide anyone's own case for them."],
      comparison: ["One table, the same columns for each side, every figure from your documents.", "The differences your facts state, one at a time.", "When each is the one to choose, only where a fact says who it is for.", "Links to the two pages it compares."],
      setting: ["What this sector or setting needs that others do not, where your facts say so.", "Which of the things you sell your documents say are for it.", "The questions people in that setting are heard asking."],
      problem: ["The difficulty, in the words people use for it.", "What you sell that your facts say addresses it, and how.", "What it does not do."],
      explainer: ["What the thing is and how it works, as your documents state it.", "What its terms mean.", "Links to the pages where a reader would go next."],
      safety: ["What the rule, standard or risk is, with the source named.", "What your documents require for what you sell: what to check, how often, and who is responsible.", "Where your guidance ends and a professional's judgement begins."],
      cost: ["Only what your documents state about price, funding, hire and purchase.", "What is included for the price, where stated."],
      fitment: ["The first sentence answers whether what you sell works with their equipment, and what decides it.", "A table of which of yours fit which of theirs, each row from a document.", "What must be checked before use, and by whom.", "Their trade marks acknowledged. No claim of approval you do not hold."] };
''' + js[b:]

rep('''"The guidance pages your website should have: one for each group of products people search for, guides to choosing, and the comparisons people ask about. These are the pages an AI assistant reads when someone asks about a problem rather than a product. Each is proposed for a reason you can read, and nothing is written until you accept it."''',
    '''"The guidance pages your website could have: one for each group of things you sell that people search for, guides to choosing, comparisons, and answers to the problems people are heard having. These are the pages an AI assistant reads when someone asks about a problem and not about a product. More pages are offered here than you will want: choose the ones that fit. Each is proposed for a reason you can read, and nothing is written until you accept it."''', "lead")
rep('''". " + k.products + " of your products are in this category" + ((k.types || []).length ? ", in " + k.types.length + " types" : "") + ".");''',
    '''". " + k.products + " of the things you sell are in this category" + ((k.types || []).length ? ", in " + k.types.length + " types" : "") + "."
              + ((k.head_candidates || []).filter(function (x) { return x.volume != null; }).length > 1 ? " Phrases tested for the category: " + k.head_candidates.filter(function (x) { return x.volume != null; }).map(function (x) { return "\\u201c" + x.term + "\\u201d " + num(x.volume) + (x.intent === "wrong" ? " (set aside: " + (x.note || "means something else") + ")" : ""); }).join(", ") + "." : ""));''', "panel hint")
rep('''if (g.kind !== "pillar" && g.kind !== "howto" && g.kind !== "tool" && (g.products || []).length <= 12) d.appendChild(el("p", "hint", "Products: " + g.products.join(", ") + "."));
              if (g.facts < 10) d.appendChild(el("p", "ckflag bad", "Only " + g.facts + " facts are in use for these products. The facts come first: a page cannot be written from fewer."));
              else d.appendChild(el("p", "hint", num(g.facts) + " facts in use for the products on this page."));''',
    '''if (g.kind !== "pillar" && g.kind !== "howto" && g.kind !== "tool" && (g.products || []).length <= 12) d.appendChild(el("p", "hint", "Covers: " + g.products.join(", ") + "."));
              if (g.facts < 10) d.appendChild(el("p", "ckflag bad", "Only " + g.facts + " facts are in use for what this page covers. The facts come first: a page cannot be written from fewer than 10."));
              else d.appendChild(el("p", "hint", num(g.facts) + " facts in use for what this page covers."));''', "facts")
rep('''              if (g.status !== "proposed") { d.appendChild(el("p", "hint", (g.status === "accepted" ? "Accepted" : g.status === "rejected" ? "Not wanted" : "Written") + (g.decided_at ? " on " + day(g.decided_at, true) : "") + (g.reason ? ": " + g.reason : "."))); }
              if (may && g.status !== "drafted") {''',
    '''              if (g.status !== "proposed") { d.appendChild(el("p", "hint", (g.status === "accepted" ? "Accepted" : g.status === "rejected" ? "Not wanted" : "Accepted and written") + (g.decided_at ? " on " + day(g.decided_at, true) : "") + (g.reason ? ": " + g.reason : "."))); }
              if (g.writing) d.appendChild(el("p", "ckflag", "Being written now from your facts. This takes a few minutes."));
              else if (g.status === "accepted" && g.written_note) d.appendChild(el("p", "ckflag bad", "Not written: " + g.written_note + "."));
              if (g.draft) { var dl = el("p", null, ""), go2 = el("button", "linkish", g.draft.approved ? "Open the approved page in Product pages" : "Read the draft in Product pages and approve it"); go2.type = "button"; go2.addEventListener("click", function () { goTo("product-pages"); });
                dl.appendChild(document.createTextNode("Draft built " + day(g.draft.built_at, true) + ": " + (g.written_note || "") + ". ")); dl.appendChild(go2); d.appendChild(dl); }
              if ((g.gaps || []).length) { var gp = el("details", "more"); gp.open = true; gp.appendChild(el("summary", null, "Questions your documents could not answer (" + g.gaps.length + ")")); var gu = el("ul", "helpsteps"); g.gaps.forEach(function (x) { gu.appendChild(el("li", null, x)); });
                gp.appendChild(gu); gp.appendChild(el("p", "hint", "People are heard asking these, and nothing in your documents answers them. Add a document that does, and write the page again.")); d.appendChild(gp); }
              if (may && (g.status === "accepted" || g.status === "drafted") && !g.writing) { var wa = el("button", "btn small ghost", g.draft ? "Write it again from the facts as they stand" : "Try writing it again"), wm = el("span", "note"); wa.type = "button";
                wa.addEventListener("click", function () { if (needWord()) return; wa.disabled = true; authed(function (tk) { return call("/rest/v1/rpc/plan_decide", { method: "POST", body: { p_page: g.id, p_choice: "write", p_on_word_of: word() } }, tk); }).then(function (x) { if (x.ok) load(); else { wa.disabled = false; wm.textContent = fail(x, "That could not be started."); } }); });
                var wr = el("div", "pacts"); wr.appendChild(wa); wr.appendChild(wm); d.appendChild(wr); }
              if (may && g.status !== "drafted") {''', "written state")
rep('''if (g.status === "proposed") { var ok = el("button", "btn", "Accept this page"), no''', '''if (g.status === "proposed") { var ok = el("button", "btn", "Accept and write this page"), no''', "accept label")
rep('''            group("Proposed", ps.filter(function (g) { return g.status === "proposed" && g.intent !== "wrong"; }), "Highest priority first. Priority weighs the kind of page, how often the search is made, how often the subject comes up in conversations, and whether the assistants leave you out.");
            group("Accepted", ps.filter(function (g) { return g.status === "accepted" || g.status === "drafted"; }));''',
    '''            group("Accepted", ps.filter(function (g) { return g.status === "accepted" || g.status === "drafted"; }));
            var open = ps.filter(function (g) { return g.status === "proposed" && g.intent !== "wrong"; });
            if (open.length) { p.appendChild(el("h3", "sect", "Proposed (" + open.length + ")")); p.appendChild(el("p", "hint", "By kind of page, highest priority first within each. Priority weighs the kind of page, how often the search is made, how often the subject comes up in conversations, and whether the assistants leave you out. It is a judgement, not a forecast of visits.")); }
            KIND_ORDER.forEach(function (kd, i) { group(PK[kd], open.filter(function (g) { return g.kind === kd; }), "", true); });''', "groups")
rep('''    function contentPlanner() {''', '''    function contentPlanner() {
      var timer = null;''', "timer")
rep('''          var ks = (r.ok && r.data || []).filter(function (k) { return (k.pages || []).length; });''', '''          var ks = (r.ok && r.data || []).filter(function (k) { return (k.pages || []).length; });
          clearTimeout(timer); if (ks.some(function (k) { return k.pages.some(function (g) { return g.writing; }); })) timer = setTimeout(function () { if (wrap.isConnected) load(); }, 20000);   // a page is being written: look again''', "poll")

i = js.index("var HELP = "); i = js.index("[", i)
help_, end = json.JSONDecoder().raw_decode(js[i:])
for h in help_:
    if h["slug"] == "content-planner":
        h["intro"] = "The guidance pages your website could have, by category, with what you already have, what is proposed, and a draft of each page you accept."
        h["why"] = ["You get a plan of the guidance pages your website could have, with the reason for each one.", "You can see which pages you already have, so nothing is planned twice.",
                    "A page you accept is written from your own facts and waits for your approval.", "You learn which questions people ask that your documents cannot yet answer."]
        h["steps"] = ["Read Where the plan stands. Each row is a category of what you sell. The last column shows how often AI assistants name you on that subject today.",
                      "Open a category. Proposed pages are grouped by kind. Select a kind to open it. The highest priority is first.",
                      "Each proposed page shows the search it answers, how often that search is made, and how often the subject comes up in public conversations.",
                      "Open What people are heard asking to see the questions the page must answer.",
                      "Open What goes on a page of this kind to see what the page will contain.",
                      "Select Accept and write this page if you want it. If you do not, write the reason and select Not wanted. Not wanted can be undone.",
                      "An accepted page is written in a few minutes. Select Read the draft in Product pages and approve it.",
                      "Read Questions your documents could not answer. Add a document that answers them, then select Write it again from the facts as they stand."]
        h["notes"] = ["More pages are offered than you will want. Choose the ones that fit your business. Declining a page costs nothing.",
                      "How pages are chosen. What you sell is grouped into categories people search for, and into types by who each thing is for. Each page answers one search and no other page competes with it.",
                      "The pages already on your website are read first, and are part of the plan.",
                      "A type page is proposed only where two or more of the things you sell share the type.",
                      "A search that is far bigger than the others around it is checked against the live results. If people searching it want something else, the page is set aside and the reason is shown.",
                      "The phrase for each category is chosen from several that were tested. The tested phrases and their monthly searches are shown under the category name.",
                      "Priority is High, Medium or Low. It is a judgement from the signals shown, not a forecast of visits.",
                      "A page is written only from facts in use. Every sentence is checked against the facts by two separate readers, and a sentence that fails is left out. A page needs at least 10 facts.",
                      "Nothing is put on your website from here. A draft waits in Product pages for your approval.",
                      "The plan grows over time and a decision you have made is never changed by a rebuild.",
                      "We cannot promise that a page will be cited by an AI assistant. Prompt tracking shows whether the answers change."]
js = js[:i] + json.dumps(help_, indent=1, ensure_ascii=False).replace("\n", "\n    ") + js[i + end:]
js_p.write_text(js)
print("applied")
