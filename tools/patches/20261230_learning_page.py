#!/usr/bin/env python3
"""The Learning tab on the System page, and its Help entry (30 December 2026). The System page is the operator's only,
and the Help entry is marked for the operator so nobody else sees it listed or can open it. The data comes from one
call, learning_page(), which refuses anyone who is not the operator. Plain tables, no charts.
Idempotent, anchor-checked, backs up the target, writes nothing on any mismatch."""
import json, pathlib, shutil, sys
p = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"; s = p.read_text()
if "learningTab" in s:
    sys.exit("already applied")
HELP = {"slug": "learning", "group": "Operator", "operator": True, "title": "Learning", "go": "system/learning", "goLabel": "Open Learning",
        "why": ["You can see what is being recorded for learning across companies, and since when.",
                "You can see what is not recorded yet, so a gap is known before it is needed.",
                "You can see how often our own extraction and scoring are corrected by a person."],
        "intro": "One page of plain tables for the operator. It shows what is recorded for learning across companies, the anonymised totals, and our own error rates. No customer sees it.",
        "steps": ["Read What is recorded first. Each line shows where the item is kept, how many rows there are and the earliest one.",
                  "Read What is not recorded next. Each line says why.",
                  "The totals come after. The bad numbers are first: wrong, then missing, then right. Every line shows how many answers and how many companies it rests on.",
                  "A line that rests on fewer than 5 companies or fewer than 200 answers shows counts and the words too few to read. No percentage is shown for it.",
                  "Our own error rates show how many proposed facts people edited or rejected, and how many verdicts and causes a person overrode.",
                  "The last line shows when the totals were last built and what tagging cost since the run before."],
        "notes": ["Only real companies count in the totals. Test, demo and fixture companies and free checks never do.",
                  "The totals hold counts only: no company, no names and no text. A closed month is never rebuilt, so it stays when a company leaves.",
                  "A tag or verdict is never overwritten. A correction is a new row that points at the old one.",
                  "Nothing on this page is shown to a customer, published or exported without Adrian's go.",
                  "Pooling one company's text with another's is not built. The setting for it is off."]}
TAB = r'''      function learningTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("learning_page", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "Learning could not be loaded."))); return; }
          var d = r.data, e = d.errors || {}, st = d.settings || {}, co = d.companies || {}, day = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "nothing yet"; };
          function table(title, heads, rows2, empty, note) {
            var h3 = el("h3", "jh", title); h3.setAttribute("data-vc", "learn-h"); list.appendChild(h3); if (note) list.appendChild(el("p", "hint", note)); if (!rows2.length) { list.appendChild(el("p", "empty", empty)); return; }
            var wrap = el("div", "jwrap"), t = el("table", "jtable"), tr = el("tr"); heads.forEach(function (h) { tr.appendChild(el("th", null, h)); }); t.appendChild(tr);
            rows2.forEach(function (cells) { var r2 = el("tr"); cells.forEach(function (x) { r2.appendChild(el("td", null, x == null ? "" : String(x))); }); t.appendChild(r2); }); wrap.appendChild(t); list.appendChild(wrap);
          }
          var pct = function (row, k) { return row.readable ? row[k + "_pct"] + "%" : ""; };
          list.appendChild(el("p", "hint", "What we record so that answers can be compared across companies. For the operator only: no customer sees this page, and nothing here is published or exported without Adrian's go. Companies: " + (co.real || 0) + " real, " + (co.test || 0) + " test, " + (co.fixture || 0) + " fixture, " + (co.demo || 0) + " demo. " + (d.counted || 0) + " count in the totals; " + (d.excluded || 0) + " switched out. Pooling text across companies is " + (st.pool_text ? "ON" : "off") + "."));
          table("What is recorded", ["Item", "Kept in", "Rows", "Since"], (d.recorded || []).map(function (x) { return [x.item, x.store, x.rows, day(x.since)]; }), "Nothing is recorded.");
          table("What is not recorded yet", ["Item", "Why"], [
            ["A reply that was later removed", "Seen only when a person says so. The tracker's ordinary reading does not tell a removed reply from an edited conversation."],
            ["Why a reply was not used", "Kept when a person gives a reason. No screen asks for one yet, so most rows will have none."],
            ["Before-and-after readings", "A reading is stored only with both groups. None can be made until a page is placed, a contradiction settled, a fact changed or a reply posted between two runs of answers."],
            ["Changes made before 30 December 2026", "Only what the tables already dated: pages placed and contradictions settled. Earlier fact edits were not dated."],
            ["Confidence on verdicts before 30 December 2026", "The scorer was not asked for one. Those rows carry the model and prompt version and no confidence."],
            ["Human decisions on facts before 30 December 2026", "Only confirmations were kept. Edits and rejections were not, so the error rate below starts from that day."],
            ["Verdict overrides", "The record takes them. No screen lets a person override a verdict yet."],
            ["Country at sign-up, retention deletion", "Not built. Reported with sign-up."]], "");
          var tot = d.totals || [], G = { all: "All answers", assistant: "By assistant", trade: "By trade category", fact_kind: "By kind of fact", cause: "By cause, wrong and missing answers only", assistant_fact_kind: "By assistant and kind of fact" };
          list.appendChild(el("h2", "sect", "Anonymised totals"));
          list.appendChild(el("p", "hint", "Counts by month. No company, no names, no text. A percentage is shown only for a line resting on at least " + (st.min_companies || 5) + " companies and " + (st.min_answers || 200) + " answers. The bad numbers come first."));
          if (!tot.length) list.appendChild(el("p", "empty", "No totals have been built yet."));
          Object.keys(G).forEach(function (g) {
            var rows2 = tot.filter(function (x) { return x.grain === g; }); if (!rows2.length) return;
            var isCause = g === "cause";
            table(G[g], ["Month", "Group", "Wrong", "Missing"].concat(isCause ? [] : ["Right", "Not scored"]).concat(["Answers", "Companies", "Share wrong", "Share missing"]).concat(isCause ? [] : ["Share right"]).concat([""]), rows2.map(function (x) {
              var name = [x.trade, x.assistant, x.fact_kind, x.cause].filter(Boolean).join(" \u00b7 ").replace(/_/g, " ") || "all";
              return [new Date(x.period + "T12:00:00Z").toLocaleDateString("en-GB", { month: "short", year: "numeric" }), name, x.wrong, x.missing].concat(isCause ? [] : [x.right, x.unscored]).concat([x.answers, x.companies, pct(x, "wrong"), pct(x, "missing")]).concat(isCause ? [] : [pct(x, "right")]).concat([x.readable ? "" : "too few to read"]);
            }), "");
          });
          var decided = Number(e.facts_decided_by_people) || 0, vj = Number(e.verdicts_judged) || 0, cj = Number(e.causes_judged) || 0, share = function (n, of) { return of ? (Math.round(1000 * n / of) / 10) + "%" : "nothing to divide by"; };
          table("Our own error rates", ["Measure", "Count", "Of", "Share"], [
            ["Proposed facts a person edited before accepting", e.facts_edited || 0, decided + " decided by a person", share(Number(e.facts_edited) || 0, decided)],
            ["Proposed facts a person rejected", e.facts_rejected || 0, decided + " decided by a person", share(Number(e.facts_rejected) || 0, decided)],
            ["Verdicts a person overrode", e.verdicts_overridden || 0, vj + " verdicts given by a model", share(Number(e.verdicts_overridden) || 0, vj)],
            ["Causes a person overrode", e.causes_overridden || 0, cj + " causes given by a rule or a model", share(Number(e.causes_overridden) || 0, cj)],
            ["Kinds of fact a person overrode", e.kinds_overridden || 0, "", ""]], "", "Real companies only. Facts accepted by the company's own rule with no person involved (" + (e.facts_accepted_by_rule || 0) + ") are left out of the first two lines. Counted since " + day(e.since) + ".");
          var lr = d.last_run;
          table("The totals job", ["Last run", "Months built", "Lines", "Answers", "Companies", "Replies seen to draw a response", "Tagging cost since the run before", "Tagging cost in all"], lr ? [[new Date(lr.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), lr.periods, lr.cells, lr.answers, lr.companies, lr.replies_seen, "$" + Number(lr.usd).toFixed(4), "$" + Number(d.tagging_usd).toFixed(4)]] : [], "The totals job has not run yet.", "Runs once a day. Building the totals costs nothing: it is counting. The cost shown is the tagging that feeds it.");
          var bm = d.benchmark || {};
          list.appendChild(el("p", "hint", "Free check counts kept for the benchmark: " + (bm.sites || 0) + " sites, of which " + (bm.test_sites || 0) + " were our own tests."));
        });
      }
'''
E = [('billing: "billing", signups: "signups", watch: "watch", check: "check" })[route().sub]', 'billing: "billing", signups: "signups", watch: "watch", check: "check", learning: "learning" })[route().sub]'),
     ('["watch", "Watch"], ["check", "Statement check"]].forEach(', '["watch", "Watch"], ["check", "Statement check"], ["learning", "Learning"]].forEach('),
     ('k !== "watch" && k !== "check") tabs3[k].n.textContent', 'k !== "watch" && k !== "check" && k !== "learning") tabs3[k].n.textContent'),
     ('else if (k === "check") checkTab(); else load(); }', 'else if (k === "check") checkTab(); else if (k === "learning") learningTab(); else load(); }'),
     ('      function checkTab() {\n', TAB + '      function checkTab() {\n'),
     ('      var sub = route().sub, h = HELP.filter(function (x) { return x.slug === sub; })[0];\n',
      '      var isOp = !!(typeof me !== "undefined" && me && me.platform), sub = route().sub, h = HELP.filter(function (x) { return x.slug === sub && (!x.operator || isOp); })[0];\n'),
     ('var groups = [], by = {}; HELP.forEach(function (x) { if (!by[x.group])', 'var groups = [], by = {}; HELP.forEach(function (x) { if (x.operator && !isOp) return; if (!by[x.group])'),
     ('      var i = HELP.indexOf(h), nav = el("p", "helpnav"); [[i - 1, "Before: "], [i + 1, "Next: "]].forEach(function (x) { var o = HELP[x[0]]; if (!o) return;',
      '      var i = HELP.indexOf(h), nav = el("p", "helpnav"); [[i - 1, "Before: "], [i + 1, "Next: "]].forEach(function (x) { var o = HELP[x[0]]; if (!o || (o.operator && !isOp)) return;')]
for old, new in E:
    if s.count(old) != 1:
        sys.exit("anchor mismatch, nothing written: " + old[:80])
i = s.index("    var HELP = ["); j = s.index("\n    ];", i)
if j < 0:
    sys.exit("the Help list was not found; nothing written")
for old, new in E:
    s = s.replace(old, new)
j = s.index("\n    ];", s.index("    var HELP = ["))
entry = "\n".join("     " + l for l in json.dumps(HELP, indent=1, ensure_ascii=False).splitlines())
s = s[:j] + ",\n" + entry + s[j:]
shutil.copy(p, str(p) + ".bak-20261230-learning"); p.write_text(s); print("patched", p)
