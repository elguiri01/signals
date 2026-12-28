#!/usr/bin/env python3
"""Prompt tracking, next from the Lindahl tracker: What is said (stance, sentiment, phrases), kinds of source, a
search-off model beside the live ones, a note on a question, and questions no longer asked kept with their reason.
Idempotent, anchor-checked: any mismatch aborts before anything is written."""
import json, pathlib, sys

APP = pathlib.Path(__file__).resolve().parents[2] / "app"
js_p, html_p = APP / "app.js", APP / "index.html"
js, html = js_p.read_text(), html_p.read_text()
if "function promptSaid()" in js:
    sys.exit("already applied")


def rep(s, a, b, what):
    if s.count(a) != 1:
        sys.exit("anchor %r found %d times: nothing written" % (what, s.count(a)))
    return s.replace(a, b)


js = rep(js, '                { label: "Who is named", group: PT, open: promptBrands },',
         '                { label: "Who is named", group: PT, open: promptBrands },\n                { label: "What is said", group: PT, open: promptSaid },', "tabs")
js = rep(js, 'google_aim: "Google AI Mode" }, ECOL = { chatgpt: "#102941", gemini: "#B4691F", perplexity: "#2F7F86", google_aim: "#7A4E9A" };',
         'google_aim: "Google AI Mode", claude_off: "Claude, search off" }, ECOL = { chatgpt: "#102941", gemini: "#B4691F", perplexity: "#2F7F86", google_aim: "#7A4E9A", claude_off: "#7B8794" };', "engines")
js = rep(js, '''        d.facts = d.questions.filter(function (q) { return q.kind === "fact"; }); d.cats = d.questions.filter(function (q) { return q.kind === "category"; });''',
         '''        d.cut = d.questions.filter(function (q) { return q.retired_at; }); d.questions = d.questions.filter(function (q) { return !q.retired_at; });
        d.live = d.engs.filter(function (e) { return e !== "claude_off"; });
        d.facts = d.questions.filter(function (q) { return q.kind === "fact"; }); d.cats = d.questions.filter(function (q) { return q.kind === "category"; });''', "split")
js = rep(js, '    function of(a, n) { return n ? a + " of " + n : "not asked"; }', '    function of(a, n) { return n ? a + " of " + n : "\\u2013"; }', "of")
js = rep(js, '''        if (failed) p1.appendChild(el("p", "hint", failed + " question" ''',
         '''        if (d.engs.indexOf("claude_off") >= 0) p1.appendChild(el("p", "hint", "Claude, search off answers from what the model already holds, with no web search and so no sources. It shows what is known about you before anyone looks you up. It moves slowly, through coverage on other websites, where the live assistants can move within weeks of a change to your own site."));
        if (failed) p1.appendChild(el("p", "hint", failed + " question" ''', "memory hint")

# ---- coverage: gaps over the live assistants only, a note, a cut, and the cut list
js = rep(js, '        function gaps(q) { return d.engs.reduce(function (a, e) { return a + gap(q, e); }, 0); }',
         '        function gaps(q) { return d.live.reduce(function (a, e) { return a + gap(q, e); }, 0); }\n        var may = manage || canAnswer();', "gaps")
js = rep(js, 'var g = gaps(q), tr = row(tb, cells.concat([g + " of " + d.engs.length])', 'var g = gaps(q), tr = row(tb, cells.concat([g + " of " + d.live.length + (q.note ? " \\u270e" : "")])', "gap cell")
js = rep(js, '''                  if (!i && r.v === "wrong") w.open = true; td.appendChild(w); }); });
              tr.parentNode.insertBefore(more, tr.nextSibling);''',
         '''                  if (!i && r.v === "wrong") w.open = true; td.appendChild(w); }); });
              var nb = el("div", "qnote"), lab = el("label", null, "Your note on this question"), ta = document.createElement("textarea"), acts = el("div", "pacts"), msg = el("span", "note");
              ta.rows = 2; ta.maxLength = 600; ta.value = q.note || ""; ta.id = "n" + q.id; lab.htmlFor = ta.id; ta.disabled = !may; nb.appendChild(lab); nb.appendChild(ta);
              if (q.note_at) nb.appendChild(el("span", "hint", "Last changed " + day(q.note_at, true) + "."));
              if (may) {
                var sv = el("button", "btn ghost", "Save note"), cut = el("button", "linkish", "Stop asking this question"); sv.type = cut.type = "button";
                function send(choice, text, after) { authed(function (tk) { return call("/rest/v1/rpc/prompt_decide", { method: "POST", body: { p_question: q.id, p_choice: choice, p_text: text } }, tk); }).then(function (x) { if (x.ok) after(); else msg.textContent = fail(x, "That could not be saved."); }); }
                sv.addEventListener("click", function () { send("note", ta.value, function () { q.note = ta.value.trim(); msg.textContent = "Saved."; }); });
                cut.addEventListener("click", function () {
                  if (cut.dataset.armed) { if (ta.value.trim().length < 5) { msg.textContent = "Say why in the box above first."; ta.focus(); return; } send("cut", ta.value, function () { pane.textContent = ""; promptCoverage(); }); return; }
                  cut.dataset.armed = "1"; cut.textContent = "Confirm: stop asking it"; msg.textContent = "Write the reason in the box above. The question and its answers are kept, and it can be brought back."; ta.value = ""; ta.focus(); });
                acts.appendChild(sv); acts.appendChild(cut); acts.appendChild(msg); nb.appendChild(acts);
              }
              td.appendChild(nb);
              tr.parentNode.insertBefore(more, tr.nextSibling);''', "note box")
js = rep(js, '''            tr.addEventListener("click", toggle); tr.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle(); } });
          });
        }''',
         '''            tr.addEventListener("click", toggle); tr.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle(); } });
          });
          var gone = d.cut.filter(function (q) { return q.kind === kind; });
          if (gone.length) { var pc = panel(holder, "Questions no longer asked", "Kept with the reason, so the record shows what was dropped and why. Their answers are left out of every count.");
            gone.forEach(function (q) { var k = el("div", "todo"), tx = el("div"); tx.appendChild(el("b", null, q.question)); tx.appendChild(el("span", "hint", "Stopped " + day(q.retired_at, true) + ": " + q.retired_why)); k.appendChild(tx);
              if (may) { var rb = el("button", "btn ghost", "Ask it again"); rb.type = "button"; rb.addEventListener("click", function () { authed(function (tk) { return call("/rest/v1/rpc/prompt_decide", { method: "POST", body: { p_question: q.id, p_choice: "restore", p_text: "" } }, tk); }).then(function (x) { if (x.ok) { pane.textContent = ""; promptCoverage(); } }); }); k.appendChild(rb); }
              pc.appendChild(k); }); }
        }''', "cut list")

# ---- sources: the kind of each website
js = rep(js, '''        var tb = table(p, ["Website", "Answers that used it", "Share of answers with sources", "Assistants"]);''',
         '''        var KIND = { own: "Yours", competitor: "Another maker or brand", shop: "Shop, hire firm, directory or review site", official: "Official body or charity", news: "News, blog or publisher", social: "Social or video", other: "Other", "not sorted": "Not sorted yet" };
        if ((d.source_kinds || []).length) { var pk = el("div", "panel"); wrap.insertBefore(pk, p); pk.appendChild(el("h2", null, "What kind of websites the answers lean on")); pk.appendChild(el("p", "hint", "The share of the " + num(n) + " answers with sources that used at least one website of each kind. An answer can use several kinds, so the shares add up to more than 100%."));
          var tk2 = table(pk, ["Kind of website", "Answers that used one", "Share"]); d.source_kinds.forEach(function (s) { row(tk2, [KIND[s.kind] || s.kind, num(s.answers), n ? Math.round(100 * s.answers / n) + "%" : ""]); });
          pk.appendChild(el("p", "hint", "Each website is sorted by a model from its name alone, and not checked by a person. Read the shares as rough.")); }
        var tb = table(p, ["Website", "Kind", "Answers that used it", "Share of answers with sources", "Assistants"]);''', "source kinds")
js = rep(js, '''          row(tb, [nm, num(s.answers), n ? Math.round(100 * s.answers / n) + "%" : "", s.engines + " of " + d.engs.length]); });''',
         '''          row(tb, [nm, KIND[s.kind || "not sorted"] || s.kind, num(s.answers), n ? Math.round(100 * s.answers / n) + "%" : "", s.engines + " of " + d.live.length]); });''', "source row")

# ---- who is named: makers and sellers apart
js = rep(js, '''        var tb = table(p, ["Name", "Answers that named it", "Named first"]);
        var you = el("span");''',
         '''        var KB = { maker: "Maker or brand", seller: "Shop or supplier" };
        var tb = table(p, ["Name", "Kind", "Answers that named it", "Named first"]);
        var you = el("span");''', "brand head")
js = rep(js, 'row(tb, [you, mine + " of " + n, ""], [0, mine === 0]);', 'row(tb, [you, "", mine + " of " + n, ""], [0, 0, mine === 0]);', "you row")
js = rep(js, '(d.brands || []).forEach(function (b) { row(tb, [b.name, b.answers + " of " + n, b.first ? String(b.first) : ""]); });',
         '(d.brands || []).forEach(function (b) { row(tb, [b.name, KB[b.kind] || "", b.answers + " of " + n, b.first ? String(b.first) : ""]); });', "brand row")
js = rep(js, '''var A = d.cat_answers || [], rivals = (d.brands || []).filter(function (b) { return b.name.toLowerCase().indexOf(c.name.toLowerCase().split(" ")[0]) < 0; }).slice(0, 6).map(function (b) { return b.name; });
        if (!A.length || !rivals.length) return;''',
         '''var A = d.cat_answers || [], who = "", rivals = [];
        function pick() { rivals = (d.brands || []).filter(function (b) { return b.name.toLowerCase().indexOf(c.name.toLowerCase().split(" ")[0]) < 0 && (!who || b.kind === who); }).slice(0, 6).map(function (b) { return b.name; }); }
        pick(); if (!A.length || !rivals.length) return;''', "rivals")
js = rep(js, '''        [["t", "By topic"], ["e", "By assistant"]].forEach(function (k) {''',
         '''        var seg2 = el("div", "seg"); p2.insertBefore(seg2, holder);
        [["", "Everyone"], ["maker", "Makers and brands"], ["seller", "Shops and suppliers"]].forEach(function (k) { var b = el("button", "segb", k[1]); b.type = "button"; b.setAttribute("aria-pressed", k[0] === who ? "true" : "false"); b.addEventListener("click", function () { who = k[0]; pick(); Array.prototype.forEach.call(seg2.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg2.appendChild(b); });
        [["t", "By topic"], ["e", "By assistant"]].forEach(function (k) {''', "who seg")

# ---- What is said
a = js.index("    function promptBrands() {")
SAID = r'''    function promptSaid() {
      prompts("How the assistants speak of you when they name you: whether you are the recommendation or only a mention, in what tone, and what they claim about you.", function (wrap, d) {
        var A = d.cat_answers || [], S = d.series || [];
        var p1 = panel(wrap, "How you are recommended", "From the " + num(A.length) + " answers to questions with no brand in them. Each assistant is its own row.");
        var tb = table(p1, ["Assistant", "Answers", "Named you", "Recommended you (one of several, or first)", "First or clearest recommendation"]);
        d.engs.forEach(function (e) { var set = A.filter(function (x) { return x.e === e; }), nm = set.filter(function (x) { return x.y; }).length;
          row(tb, [EN[e], String(set.length), of(nm, set.length), of(set.filter(function (x) { return x.y && (x.s === "top" || x.s === "shortlist"); }).length, set.length), of(set.filter(function (x) { return x.y && x.s === "top"; }).length, set.length)], [0, 0, set.length > 0 && nm === 0]); });
        var p2 = panel(wrap, "Tone, when you are named", "From every answer that named you or one of your products, including answers to questions about a product by name.");
        var tb2 = table(p2, ["Assistant", "Answers naming you", "Positive", "Mixed or negative", "Plain description"]);
        d.engs.forEach(function (e) { function sum(k) { return S.reduce(function (a, s) { return a + (s.engine === e ? s[k] || 0 : 0); }, 0); } var rd = sum("read");
          row(tb2, [EN[e], String(sum("named_all")), of(sum("pos"), rd), of(sum("mixed"), rd), of(rd - sum("pos") - sum("mixed"), rd)], [0, 0, 0, sum("mixed") > 0]); });
        var said = d.said || {};
        [["drawbacks", "Reservations given", "Why an answer that named you held back. These come first because they are what to answer on your own pages."], ["claims", "Claims to check", "What the answers state about you as fact. Check each against your facts before repeating it. A wrong one is worth a correction on your site."], ["praise", "Praised for", "What the answers give as reasons to choose you."]].forEach(function (k) {
          var list = said[k[0]] || [], p = panel(wrap, k[1], k[2]);
          if (!list.length) { p.appendChild(el("p", "hint", "Nothing of this kind was found in the answers so far.")); return; }
          var t3 = table(p, ["What was said", "Answers that said it"]); list.forEach(function (x) { row(t3, [x.text.charAt(0).toUpperCase() + x.text.slice(1), String(x.n)]); }); });
        wrap.appendChild(el("p", "hint", "Read by a model, one reading for each answer. This reader has not been measured against a person's reading, so treat the figures as a direction, not a count. Phrases are grouped by wording, so one point made two ways can show as two rows."));
      });
    }
'''
js = js[:a] + SAID + js[a:]

# ---- Help
i = js.index("var HELP = "); i = js.index("[", i)
help_, end = json.JSONDecoder().raw_decode(js[i:])
by = {h["slug"]: h for h in help_}
by["prompt-tracking"]["steps"].insert(2, "The row Claude, search off is different from the others. It answers from what the model already holds, with no web search. It shows what is known about you before anyone looks you up.")
by["prompt-coverage"]["steps"] += ["Write a note on any question and select Save note. Use it to say what you want changed, or what you know that explains the answers.", "To drop a question, select Stop asking this question, give the reason, and confirm. It moves to Questions no longer asked with its reason, and can be brought back."]
by["prompt-coverage"]["notes"].append("Gaps are counted over the assistants that search the web. The search-off model is shown beside them and not counted.")
by["prompt-sources"]["steps"].insert(1, "The first table groups the websites by kind: yours, other makers, shops and directories, official bodies, news, social.")
by["prompt-sources"]["notes"].append("The kind of each website is judged by a model from its name and has not been checked by a person.")
by["who-is-named"]["steps"].append("Choose Makers and brands or Shops and suppliers to compare yourself with one kind of company at a time.")
new = {"slug": "what-is-said", "group": "Prompt tracking", "title": "What is said", "go": "what-is-said", "goLabel": "Open What is said",
       "why": ["You can see whether the assistants recommend you or only mention you.", "You can see what they claim about you, so a wrong claim can be corrected at its source.", "You can see the reservations they give, which are the points your own pages should answer."],
       "intro": "How the assistants speak of you when they name you.",
       "steps": ["How you are recommended counts, for questions with no brand in them, how often you were named, recommended, and put first.", "Tone, when you are named counts positive, mixed or negative, and plain description.", "Read Reservations given first. Each is a reason an answer held back from recommending you.", "Under Claims to check, compare each claim with your facts. If it is wrong, find where it comes from under Prompt sources.", "Praised for shows what the answers give as reasons to choose you."],
       "notes": ["All of this is read from the answers by a model, once for each answer. It has not been measured against a person's reading.", "Phrases are grouped by wording. One point made two ways can show as two rows."]}
at = [k for k, h in enumerate(help_) if h["slug"] == "who-is-named"][0]
help_.insert(at + 1, new)
js = js[:i] + json.dumps(help_, indent=1, ensure_ascii=False).replace("\n", "\n    ") + js[i + end:]

html = rep(html, "td.lead-cell { font-weight:600; }", "td.lead-cell { font-weight:600; } .qnote { margin-top:16px; padding-top:14px; border-top:1px solid var(--line); } .qnote label { display:block; font-size:13px; font-weight:600; margin-bottom:6px; } .qnote textarea { width:100%; max-width:640px; font:inherit; font-size:14px; padding:8px 10px; border:1px solid rgba(16,41,65,.3); background:var(--paper); color:var(--ink); } .qnote .pacts { display:flex; gap:14px; align-items:center; flex-wrap:wrap; margin-top:8px; } .qnote .btn { margin:0; }", "css")
js_p.write_text(js); html_p.write_text(html)
print("applied; help pages:", len(help_))
