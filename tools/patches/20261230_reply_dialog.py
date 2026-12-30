#!/usr/bin/env python3
"""Adds "Draft a reply" to each conversation on the Forum list, with its dialog, and the Help text for it.
Idempotent, anchor-checked: any anchor not found exactly once and nothing is written."""
import pathlib, sys
p = pathlib.Path(__file__).resolve().parent.parent.parent / "app" / "app.js"; s = p.read_text()
if "reply_request" in s:
    sys.exit("PATCH SUMMARY: already applied")
EDITS = []
EDITS.append(('''      function card(r) {
        var k = el("div", "fthread"), h = el("a", "ftitle", r.title || r.url)''', r'''      // ---- A draft reply, asked for by a person for one conversation. We write it from the company's accepted public facts; a person posts it.
      function reply(r) {
        var rpcR = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
        var dlg = document.createElement("dialog"), bar = el("div", "dlg-bar"), x = el("button", "linkish", "Close"), body = el("div", "rulesbody"), timer = null;
        dlg.className = "reader"; dlg.setAttribute("data-vc", "reply"); x.type = "button"; x.addEventListener("click", function () { dlg.close(); }); dlg.addEventListener("close", function () { clearTimeout(timer); dlg.remove(); });
        bar.appendChild(el("b", null, "Draft a reply")); bar.appendChild(x); dlg.appendChild(bar); dlg.appendChild(body); body.appendChild(el("p", "empty", "Loading\u2026")); document.body.appendChild(dlg); dlg.showModal();
        function load() { clearTimeout(timer); rpcR("reply_view", { p_thread: r.id }).then(function (z) { if (!dlg.isConnected) return; if (!z.ok) { body.textContent = ""; body.appendChild(el("p", "notice", fail(z, "That could not be loaded."))); return; } show(z.data); }); }
        function show(v) {
          body.textContent = ""; var ds = v.drafts || [], cur = ds[0] || null, t = el("a", null, r.title || r.url); t.href = r.url; t.target = "_blank"; t.rel = "noopener noreferrer";
          var hp = el("h3"); hp.appendChild(t); body.appendChild(hp); if (r.question) body.appendChild(el("p", "fq", r.question));
          body.appendChild(el("p", "hint", v.place + ": " + (v.stance === "prohibited" ? "this forum's rules do not allow a company to post." : v.headline || "nobody has read this forum's rules yet. Read them yourself before you post.")));
          if (cur && cur.state === "writing") { body.appendChild(el("p", "notice", "Writing the draft. This takes about a minute; you can close this and come back.")); timer = setTimeout(load, 4000); return; }
          if (cur && cur.state === "written") {
            var ta = document.createElement("textarea"), acts = el("div", "docacts"), note = el("span", "note", ""), posted = cur.status === "posted";
            ta.rows = 11; ta.style.width = "100%"; ta.value = cur.body; ta.setAttribute("aria-label", "The draft reply"); ta.setAttribute("data-vc", "reply-body"); ta.readOnly = posted || !v.may; body.appendChild(ta);
            body.appendChild(el("p", "hint", posted ? "Recorded as posted. It is kept as it was." : "A draft, written from your accepted facts. Read it against the conversation, change what you like, then post it yourself, in your own name. We never post anything." + (cur.names_products ? "" : " It names none of your products.") + (cur.with_disclosure ? "" : " It leaves out the line saying who you work for, because your company has already replied in this conversation.")));
            var btn = function (label, cls, fn) { var b = el("button", cls, label); b.type = "button"; b.addEventListener("click", fn); acts.appendChild(b); return b; };
            if (!posted && v.may) {
              btn("Copy", "btn small", function () { var done = function () { note.textContent = "Copied."; }; if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(ta.value).then(done, function () { ta.select(); note.textContent = "Select the text and copy it."; }); else { ta.select(); note.textContent = "Select the text and copy it."; } });
              btn("Save my changes", "btn small ghost", function () { note.textContent = ""; rpcR("reply_save", { p_draft: cur.id, p_body: ta.value }).then(function (z) { note.textContent = z.ok ? "Saved." : fail(z, "That could not be saved."); }); });
              if (v.may_post) btn("I have posted this", "btn small ghost", function () { note.textContent = ""; rpcR("reply_save", { p_draft: cur.id, p_body: ta.value }).then(function (z) { if (!z.ok) { note.textContent = fail(z, "That could not be saved."); return; } rpcR("reply_posted", { p_draft: cur.id }).then(function (y) { if (!y.ok) { note.textContent = fail(y, "That could not be recorded."); return; } r.mark = "commented"; dlg.close(); draw(); }); }); });
              btn("Discard", "linkish", function () { rpcR("reply_discard", { p_draft: cur.id }).then(function (z) { if (!z.ok) { note.textContent = fail(z, "That could not be discarded."); return; } load(); }); });
            }
            acts.appendChild(note); body.appendChild(acts);
            if (!v.may_post && !posted) body.appendChild(el("p", "hint", "Only a person at " + c.name + " can post a reply and mark it as posted."));
            if ((cur.facts || []).length) { body.appendChild(el("h3", null, "The facts it rests on")); var ul = el("ul"); cur.facts.forEach(function (f) { ul.appendChild(el("li", null, f)); }); body.appendChild(ul); }
            if (posted) return;
          }
          if (cur && (cur.state === "none" || cur.state === "failed")) body.appendChild(el("p", "notice", (cur.state === "none" ? "We did not write a draft: " : "The draft was not written: ") + (cur.reason || "no reason was recorded") + "."));
          if (!v.may) { body.appendChild(el("p", "hint", "Only a person at " + c.name + " who is allowed to engage, or its agency, can ask for a draft.")); return; }
          if (v.stance === "prohibited") return;
          body.appendChild(el("h3", null, cur && cur.state === "written" ? "Write it again" : "Ask for a draft"));
          var l1 = el("label", "fcheck"), names = document.createElement("input"), l2 = el("label", "fcheck"), keep = document.createElement("input"), go = el("button", "btn small", cur && cur.state === "written" ? "Write another draft" : "Write a draft"), gnote = el("span", "note", ""), ga = el("div", "docacts");
          names.type = keep.type = "checkbox"; names.checked = !!v.names_products; names.setAttribute("data-vc", "reply-names"); keep.setAttribute("data-vc", "reply-keep"); l1.style.display = l2.style.display = "block";
          l1.appendChild(names); l1.appendChild(document.createTextNode(" This reply may name our products")); l2.appendChild(keep); l2.appendChild(document.createTextNode(" Use this choice for every draft on " + v.place));
          body.appendChild(l1); body.appendChild(l2); body.appendChild(el("p", "hint", "Unless you tick the first box, a draft describes the kind of thing that helps and names no product, brand or company. No draft ever carries a web address."));
          if (v.first) { var dp = el("p", "hint", "It will open with: \u201c" + v.disclosure + "\u201d "), ed = el("button", "linkish", "Change this line"); ed.type = "button"; if (v.may_post) dp.appendChild(ed); body.appendChild(dp);
            ed.addEventListener("click", function () { var inp = document.createElement("input"), ok = el("button", "btn small", "Save"), en = el("span", "note", ""); inp.type = "text"; inp.maxLength = 300; inp.value = v.disclosure; inp.style.width = "100%"; inp.setAttribute("aria-label", "The line that says who you work for"); dp.textContent = ""; dp.appendChild(inp); dp.appendChild(ok); dp.appendChild(en); ok.type = "button";
              ok.addEventListener("click", function () { rpcR("reply_disclosure_set", { p_tenant: c.id, p_text: inp.value }).then(function (z) { if (!z.ok) { en.textContent = " " + fail(z, "That could not be saved."); return; } load(); }); }); }); }
          else body.appendChild(el("p", "hint", "Your company has already replied in this conversation, so the draft leaves out the line saying who you work for."));
          go.type = "button"; go.setAttribute("data-vc", "reply-go"); ga.appendChild(go); ga.appendChild(gnote); body.appendChild(ga);
          go.addEventListener("click", function () { go.disabled = true; gnote.textContent = ""; rpcR("reply_request", { p_thread: r.id, p_names_products: names.checked, p_remember: keep.checked }).then(function (z) { go.disabled = false; if (!z.ok) { gnote.textContent = fail(z, "That could not be asked for."); return; } if (z.data && z.data.ok === false) { gnote.textContent = z.data.message || "No draft can be written for this conversation."; return; } load(); }); });
        }
        load();
      }
      function card(r) {
        var k = el("div", "fthread"), h = el("a", "ftitle", r.title || r.url)'''))
EDITS.append(('''        if (r.mark) mk("Undo", function () { save(null); }, "linkish");
        else { if (!asAgency) mk("I have replied", function () { save("commented"); }, "btn small");''', '''        if (r.mark) mk("Undo", function () { save(null); }, "linkish");
        else { if (r.verdict !== "drop") mk("Draft a reply", function () { reply(r); }, "btn small").setAttribute("data-vc", "reply-open");
          if (!asAgency) mk("I have replied", function () { save("commented"); }, "btn small ghost");'''))
EDITS.append(('''       "Click the title to open the conversation. Reply there yourself, in your own name, saying who you work for.",''', '''       "Click the title to open the conversation. Reply there yourself, in your own name, saying who you work for.",
       "If you want a start, click Draft a reply. We write a short draft from your accepted facts, and only for the conversation you picked. It takes about a minute. Change it as you like, copy it, and post it yourself.",
       "A draft names none of your products unless you tick This reply may name our products. Tick Use this choice for every draft on this forum to keep that as your rule for the forum. It starts off for every forum.",
       "The first reply your company makes in a conversation opens with a line saying who you work for. Someone at your company can change that line from the same window.",'''))
EDITS.append(('''       "We never post anything, and nobody at your agency can mark a conversation as replied to. Only someone at your company replies.",''', '''       "We never post anything, and nobody at your agency can mark a conversation as replied to. Only someone at your company replies. Your agency can ask for a draft and edit it for you.",
       "We write no draft when your facts do not answer the question, and we say so. Every sentence of a draft rests on a fact you have accepted, and the facts are listed under it.",'''))
for a, b in EDITS:
    if s.count(a) != 1:
        sys.exit("anchor not found exactly once, nothing written: " + a[:70])
for a, b in EDITS:
    s = s.replace(a, b)
p.with_suffix(".js.bak").write_text(p.read_text()); p.write_text(s); print("PATCH SUMMARY: app.js changed, backup beside it")
