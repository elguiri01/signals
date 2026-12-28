#!/usr/bin/env python3
"""Guidance pages: the drafts written from the Content Planner get a screen of their own, the same reader and
approval as Product pages. Idempotent, anchor-checked."""
import json, pathlib, sys
js_p = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
js = js_p.read_text()
if "function guidePages()" in js:
    sys.exit("already applied")
a, b = js.index("    function productPages() {"), js.index("    // ---- AI answers: what ChatGPT")
fn = js[a:b]


def rep(s, x, y, what, n=1):
    if s.count(x) != n:
        sys.exit("anchor %r found %d times: nothing written" % (what, s.count(x)))
    return s.replace(x, y)


fn = rep(fn, "    function productPages() {\n      pane.appendChild(el(\"p\", \"lead\", \"One page of facts for each product: what it helps with, who it is for, the specification, and the questions people ask. Every sentence rests on a fact from your own documents. Use them as the product information on your website, as handouts, or as the answer sheet for your team.\"));",
         "    function productPages(o) {\n      o = o || { pre: \"ctx-product-\", route: \"product-pages\", find: \"Find a product\", none: \"No product pages yet. A page is written for each product with ten or more facts that stand.\", nomatch: \"No product matches.\",\n        lead: \"One page of facts for each product: what it helps with, who it is for, the specification, and the questions people ask. Every sentence rests on a fact from your own documents. Use them as the product information on your website, as handouts, or as the answer sheet for your team.\" };\n      pane.appendChild(el(\"p\", \"lead\", o.lead));", "head")
fn = rep(fn, 'find.placeholder = "Find a product"; find.setAttribute("aria-label", "Find a product");', 'find.placeholder = o.find; find.setAttribute("aria-label", o.find);', "find")
fn = rep(fn, 'setRoute("product-pages", a.slug.replace("ctx-product-", ""));', 'setRoute(o.route, a.slug.replace(o.pre, ""));', "route")
fn = rep(fn, 'ul.appendChild(el("p", "empty", "No product matches."));', 'ul.appendChild(el("p", "empty", o.nomatch));', "nomatch")
fn = rep(fn, '"&slug=like.ctx-product-*&order=title&limit=1000"', '"&slug=like." + o.pre + "*&order=title&limit=1000"', "query")
fn = rep(fn, 'wrap.appendChild(el("p", "empty", "No product pages yet. A page is written for each product with ten or more facts that stand."));', 'wrap.appendChild(el("p", "empty", o.none));', "none")
fn = rep(fn, 'var want = "ctx-product-" + route().sub,', 'var want = o.pre + route().sub,', "want")
fn += '''    function guidePages() { productPages({ pre: "ctx-guide-", route: "guidance-pages", find: "Find a page", none: "No guidance pages yet. Accept a page in Content Planner and it is written here.", nomatch: "No page matches.",
      lead: "The guidance pages you accepted in Content Planner, written from your own facts: pages that help someone choose, compare or understand. Read each one, approve it, and put it on your website. Every sentence rests on a fact from your own documents." }); }

'''
js = js[:a] + fn + js[b:]
js = rep(js, '                { label: "Content Planner", group: CL, open: contentPlanner },', '                { label: "Content Planner", group: CL, open: contentPlanner },\n                { label: "Guidance pages", group: CL, open: guidePages, count: "/rest/v1/article?select=id&" + T + "&slug=like.ctx-guide-*&limit=1", countTitle: "Guidance pages written" },', "tab")
js = rep(js, 'go2.addEventListener("click", function () { goTo("product-pages"); });', 'go2.addEventListener("click", function () { goTo("guidance-pages"); });', "goto")
js = rep(js, '"Open the approved page in Product pages" : "Read the draft in Product pages and approve it"', '"Open the approved page in Guidance pages" : "Read the draft in Guidance pages and approve it"', "labels")
i = js.index("var HELP = "); i = js.index("[", i)
help_, end = json.JSONDecoder().raw_decode(js[i:])
for h in help_:
    if h["slug"] == "content-planner":
        h["steps"] = [s.replace("in Product pages", "in Guidance pages") for s in h["steps"]]
        h["notes"] = [s.replace("A draft waits in Product pages", "A draft waits in Guidance pages") for s in h["notes"]]
at = [k for k, h in enumerate(help_) if h["slug"] == "content-planner"][0]
help_.insert(at + 1, {"slug": "guidance-pages", "group": "Context Layer", "title": "Guidance pages", "go": "guidance-pages", "goLabel": "Open Guidance pages",
    "why": ["You get the pages that help a buyer choose, compare or understand, written from your own facts.", "Each one is ready to read, approve and put on your website.", "Nothing is invented. Each sentence traces back to your own documents."],
    "intro": "The pages you accepted in Content Planner, written and waiting for your approval.",
    "steps": ["Pick a page from the list, or type part of its title in the search box.", "Read it: an opening answer, a table of figures where your documents give them, sections, questions and answers, and where the facts come from.",
              "When it reads right, choose Approve this page.", "Download it as Markdown, Word or HTML and put it on your website. Then choose We have put this on our website.",
              "To add what is missing, go back to Content Planner, read the questions your documents could not answer, add a document that answers them, and write the page again."],
    "notes": ["A page appears here a few minutes after you accept it in Content Planner.", "A page can be short. Only what your facts state is written, and a sentence that two separate readers do not both accept is left out.",
              "The table is built by rule from the figures in your facts. Not stated means your documents give no figure.", "A guidance page states what your documents say. It does not decide any one person's own case.",
              "If something is wrong, correct the fact under Fact checks, then write the page again from Content Planner.", "A guidance page is not rewritten automatically when a fact changes. Write it again from Content Planner.",
              "We never put a page on your website or anywhere public."]})
js = js[:i] + json.dumps(help_, indent=1, ensure_ascii=False).replace("\n", "\n    ") + js[i + end:]
js_p.write_text(js)
print("applied; help pages:", len(help_))
