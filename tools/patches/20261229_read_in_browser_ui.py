#!/usr/bin/env python3
"""Forum list: a conversation we could not read says so, and the person can hand us what the page says, by pasting
it or with a bookmark button that sends it from their own browser. Idempotent, anchor-checked."""
import json, pathlib, sys
p = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = p.read_text()
if "supply_thread_text" in s:
    sys.exit("already applied")
A1 = '''      function card(r) {
        var k = el("div", "fthread"), h = el("a", "ftitle", r.title || r.url), meta = el("div", "fmeta"), q = el("button", "qmark", "?"), acts = el("div", "facts"), msg = el("span", "note");'''
B1 = '''      // ---- A page we could not read: the person hands us what it says, pasted or sent from their own browser.
      var normUrl = function (u) { try { var a = new URL(u); return a.hostname.replace(/^www\\./, "").toLowerCase() + a.pathname.replace(/\\/+$/, ""); } catch (e) { return String(u || ""); } };
      var marklet = "javascript:(function(){var o='" + location.origin + "',m=document.querySelector('main,[role=main],article');if(!m||(m.innerText||'').length<500)m=document.body;var ds=[].slice.call(document.querySelectorAll('time[datetime]'),0,400).map(function(t){return t.getAttribute('datetime')}),d={vc:1,url:location.href,title:document.title,text:(m.innerText||'').slice(0,40000),dates:ds},w=window.open(o+'/#/forum-list','verocontext'),n=0,i=setInterval(function(){if(++n>60)clearInterval(i);try{w.postMessage(d,o)}catch(e){}},500);window.addEventListener('message',function(e){if(e.origin===o&&e.data&&e.data.vc==='got')clearInterval(i)})})();";
      function supply(r, sent) {
        var dlg = document.createElement("dialog"), bar = el("div", "dlg-bar"), x = el("button", "linkish", "Close"), body = el("div", "rulesbody"), note = el("p", "note", ""), ok = el("button", "btn small", sent ? "Add this to the conversation" : "Add it"), ta = document.createElement("textarea");
        dlg.className = "reader"; x.type = ok.type = "button"; x.addEventListener("click", function () { dlg.close(); }); dlg.addEventListener("close", function () { dlg.remove(); });
        bar.appendChild(el("b", null, "What the page says")); bar.appendChild(x); dlg.appendChild(bar); dlg.appendChild(body);
        if (!r) { body.appendChild(el("p", "notice", "That page is not a conversation on this company's list, so there is nothing to add it to.")); if (sent) body.appendChild(el("p", "hint", sent.url)); document.body.appendChild(dlg); dlg.showModal(); return; }
        body.appendChild(el("h3", null, r.title || r.url));
        if (sent) { body.appendChild(el("p", null, "Your browser sent us the text of this page. Check it is the conversation, then add it.")); var pre = el("p", "fq", sent.text.replace(/\\s+/g, " ").slice(0, 700) + (sent.text.length > 700 ? "\\u2026" : "")); body.appendChild(pre); }
        else { body.appendChild(el("p", null, "This forum turns automated readers away, so what we know comes from the search result. You can read it, because you are a normal visitor. Open the conversation, select the whole page (Ctrl+A), copy it (Ctrl+C) and paste it here."));
          ta.rows = 9; ta.style.width = "100%"; ta.setAttribute("aria-label", "The text of the page"); ta.placeholder = "Paste the page here"; body.appendChild(ta); }
        var acts2 = el("div", "docacts"); acts2.appendChild(ok); acts2.appendChild(note); body.appendChild(acts2);
        ok.addEventListener("click", function () { var text = sent ? sent.text : ta.value; if (text.trim().length < 300) { note.textContent = "That is too short to be the conversation. Copy the whole page."; return; } ok.disabled = true; note.textContent = "";
          authed(function (tk) { return call("/rest/v1/rpc/supply_thread_text", { method: "POST", body: { p_thread: r.id, p_text: text.slice(0, 40000), p_dates: sent && Array.isArray(sent.dates) ? sent.dates.filter(function (d) { return typeof d === "string"; }).slice(0, 400) : [] } }, tk); }).then(function (z) {
            ok.disabled = false; if (!z.ok) { note.textContent = fail(z, "That could not be added."); return; }
            r.basis = "page"; r.read_at = new Date().toISOString(); if (z.data && z.data.last_post) r.last_post = z.data.last_post; dlg.close(); draw(); }); });
        if (!sent) { body.appendChild(el("h3", null, "Faster: a button in your browser")); var bp = el("p"), a = el("a", "btn small ghost", "Send to VeroContext"); a.setAttribute("href", marklet); a.addEventListener("click", function (e) { e.preventDefault(); });
          bp.appendChild(a); body.appendChild(bp); body.appendChild(el("p", "hint", "Drag this button to your bookmarks bar, once. Then, on any conversation from this list, click it: the page's text comes here and you confirm it. It sends only the page you are looking at, only when you click, and only to VeroContext.")); }
        document.body.appendChild(dlg); dlg.showModal();
      }
      if (window._vcRead) window.removeEventListener("message", window._vcRead);
      window._vcRead = function (e) { var d = e.data; if (!d || d.vc !== 1 || typeof d.url !== "string" || typeof d.text !== "string" || !/^https?:\\/\\//.test(e.origin)) return;
        try { e.source.postMessage({ vc: "got" }, e.origin); } catch (x) {}
        var key = d.url + "|" + d.text.length; if (window._vcLast === key || !list.isConnected) return; window._vcLast = key;
        var tries = 0, go = function () { if (!rows) { if (++tries < 40) setTimeout(go, 300); return; } var n = normUrl(d.url), hit = rows.filter(function (r) { var m = normUrl(r.url); return m === n || n.indexOf(m + "/") === 0 || m.indexOf(n + "/") === 0; })[0];
          supply(hit || null, { url: d.url, text: d.text.slice(0, 40000), dates: d.dates }); }; go(); };
      window.addEventListener("message", window._vcRead);
''' + A1
A2 = '''        if (r.verdict === "drop" && r.mark !== "relevant") k.appendChild(el("p", "fdrop", "We filtered this out. " + r.drop_reason));'''
B2 = '''        if (r.read_at) k.appendChild(el("p", "hint", "Read in a person\\u2019s browser on " + dt(r.read_at) + ". It is sorted again from the full text in the next morning run."));
        else if (r.basis === "snippet") { var nr = el("p", "hint", "We could not read this page ourselves, so this rests on the search result alone. "), nb = el("button", "linkish", "Add what the page says"); nb.type = "button"; nb.addEventListener("click", function () { supply(r); }); nr.appendChild(nb); k.appendChild(nr); }
''' + A2
for a in (A1, A2):
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:70]))
s = s.replace(A1, B1).replace(A2, B2)
H1 = '''       "Click the title to open the conversation. Reply there yourself, in your own name, saying who you work for.",'''
H2 = H1 + '''
       "Some forums turn automated readers away, so a conversation may say it rests on the search result alone. Click Add what the page says and paste the page, or use the Send to VeroContext bookmark button. It is then sorted again from the full text in the next morning run.",'''
if s.count(H1) != 1:
    sys.exit("help anchor found %d times, nothing written" % s.count(H1))
s = s.replace(H1, H2)
p.write_text(s)
print("applied")
