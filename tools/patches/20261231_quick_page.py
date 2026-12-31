#!/usr/bin/env python3
"""The sign-up page's side: the Turnstile widget, the line under the acceptance box, and the first findings shown in
the browser that pressed the button. Idempotent, anchor-checked, backs up first."""
import pathlib, shutil, sys
APP = pathlib.Path(__file__).resolve().parents[2] / "app"
EDITS = {"start.js": [
(
'''      if (st.wording.news) $("news-text").textContent = st.wording.news;
    }''',
'''      if (st.wording.news) $("news-text").textContent = st.wording.news;
      if (st.wording.read) { $("read-line").textContent = st.wording.read; $("read-line").hidden = false; }
    }
    if (st.turnstile) {                                                    // Cloudflare's check. The server decides; this only collects the result
      var sc = document.createElement("script"); sc.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"; sc.async = true;
      sc.onload = function () { window.turnstile.ready(function () { tsId = window.turnstile.render("#human", { sitekey: st.turnstile, action: "signup" }); }); };
      document.head.appendChild(sc);
    }'''),
(
'''  $("f").addEventListener("submit", function (e) {''',
'''  var tsId = null;
  // The first look at the website, in the browser that pressed the button. A few public findings and nothing else.
  function el(tag, cls, text) { var x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; }
  function source(o) { var p = el("p", "q-src"), ok = /^https?:\\/\\//.test(o.page_url || ""), a = el(ok ? "a" : "span", null, o.page_title || o.page_url || "a page of your website"); if (ok) { a.href = o.page_url; a.target = "_blank"; a.rel = "noopener noreferrer"; } p.appendChild(document.createTextNode("From ")); p.appendChild(a); return p; }
  function showQuick(box, d) {
    box.textContent = "";
    box.appendChild(el("h2", null, "A first look at " + (d.website || "your website")));
    if (d.state === "queued" || d.state === "working") { if (!(d.facts || []).length) { box.appendChild(el("p", "q-wait", "Reading the first pages of your website\\u2026")); return false; } }
    if (d.could_not || !(d.facts || []).length) { box.appendChild(el("p", null, "Nothing worth showing was found in the first pages. Your full check starts when you open the sign-in link, and reads up to " + d.full_pages + " pages.")); return true; }
    if (d.contradiction) {
      var k = el("div", "q-clash"); k.appendChild(el("h3", null, "Two of your pages disagree"));
      ["a", "b"].forEach(function (s) { k.appendChild(el("blockquote", null, d.contradiction[s].text)); k.appendChild(source(d.contradiction[s])); });
      box.appendChild(k);
    }
    box.appendChild(el("h3", null, "What your website states"));
    d.facts.forEach(function (f) { var w = el("div", "q-fact"); w.appendChild(el("blockquote", null, f.text)); var s = source(f); s.appendChild(document.createTextNode(" \\u00b7 " + f.state)); w.appendChild(s); box.appendChild(w); });
    if (d.state === "done" && d.none_yet) box.appendChild(el("p", "q-none", "No contradiction in the first " + d.pages_read + " pages read. The full check reads up to " + d.full_pages + " pages. It also looks at other websites that describe what you sell, and at forum conversations in your field."));
    box.appendChild(el("p", "q-foot", "This is a first look, not your results. Nobody at your company has confirmed these. The full check starts when you open the sign-in link."));
    return d.state === "done" || d.state === "failed";
  }
  function watchQuick(box, q) {
    var tries = 0;
    (function ask() {
      fetch(API + "/api/signup/quick", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(q) }).then(function (r) { return r.json(); }).then(function (d) {
        if (!d || !d.state) { box.hidden = true; return; }
        box.hidden = false;
        if (!showQuick(box, d) && ++tries < 120) setTimeout(ask, 1500);
      }).catch(function () { if (++tries < 120) setTimeout(ask, 3000); });
    })();
  }
  $("f").addEventListener("submit", function (e) {'''),
(
'''    var b = $("go"); b.disabled = true;''',
'''    var human = tsId != null && window.turnstile ? window.turnstile.getResponse(tsId) : "";
    if (st.turnstile && !human) return msg("Please complete the check above the button, then press it again.", true);
    var b = $("go"); b.disabled = true;'''),
(
'''news: $("news").checked, wording: (st.wording || {}).version, fax: $("fax").value })''',
'''news: $("news").checked, wording: (st.wording || {}).version, fax: $("fax").value, human: human })'''),
(
'''        if (!r.ok) { b.disabled = false; return msg(''',
'''        if (!r.ok) { b.disabled = false; if (tsId != null && window.turnstile) window.turnstile.reset(tsId); return msg('''),
(
'''Open it to start your free check."; $("formcard").appendChild(d);''',
'''Open it to start your free check." + (r.d.later ? " Your results will follow by email." : ""); $("formcard").appendChild(d);
        if (r.d.quick) { var box = el("div", "quick"); box.id = "quick"; box.setAttribute("aria-live", "polite"); box.hidden = true; $("formcard").appendChild(box); watchQuick(box, r.d.quick); }'''),
], "start.html": [
(
'''    <label class="box"><input type="checkbox" id="news">''',
'''    <p class="read-line" id="read-line" hidden></p>
    <label class="box"><input type="checkbox" id="news">'''),
(
'''    <button class="cta" id="go" type="submit">''',
'''    <div id="human"></div>
    <button class="cta" id="go" type="submit">'''),
(
'''.msg { margin:16px 0 0;''',
'''.read-line { font-size:12.5px; color:var(--muted, #607287); margin:-4px 0 12px 28px; } #human { margin:0 0 14px; } #human:empty { display:none; }
.quick { border:1px solid var(--line); border-top:4px solid var(--blue); background:var(--card); padding:24px 28px; max-width:38em; margin:0 auto 20px; text-align:left; }
.quick h2 { font:700 20px 'Manrope',sans-serif; letter-spacing:-.035em; margin:0 0 12px; } .quick h3 { font:700 12px 'Manrope',sans-serif; letter-spacing:.08em; text-transform:uppercase; margin:18px 0 8px; }
.quick blockquote { margin:0; padding:0 0 0 12px; border-left:2px solid var(--blue); font-size:15px; } .quick .q-src { font-size:12.5px; margin:4px 0 14px 14px; opacity:.8; }
.quick .q-clash { border:1px solid #C0392B; padding:4px 16px 2px; margin:0 0 6px; } .quick .q-clash blockquote { border-left-color:#C0392B; } .quick .q-none, .quick .q-foot { font-size:13.5px; margin:14px 0 0; } .quick .q-foot { opacity:.8; }
.msg { margin:16px 0 0;'''),
]}
MARKS = {"start.js": "watchQuick", "start.html": 'id="human"'}
out = {}
for name, edits in EDITS.items():
    s = (APP / name).read_text()
    if MARKS[name] in s:
        print("already applied:", name); continue
    for old, new in edits:
        if s.count(old) != 1:
            sys.exit("ABORT, nothing written: an anchor in %s matched %d times: %s" % (name, s.count(old), old[:70]))
        s = s.replace(old, new)
    out[name] = s
for name, s in out.items():
    shutil.copy(APP / name, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/%s.before-quick" % name)
    (APP / name).write_text(s); print("patched:", name)
