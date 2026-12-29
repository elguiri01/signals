#!/usr/bin/env python3
"""The "Send to VeroContext" bookmark button: drawn as the brand's own pill with the logo, and offered at the top of
the Forum list as well as in the dialog, so a person finds it before they need it. Idempotent, anchor-checked."""
import pathlib, sys
root = pathlib.Path(__file__).resolve().parents[2] / "app"
js, html = (root / "app.js").read_text(), (root / "index.html").read_text()
if "vcsend" in js:
    sys.exit("already applied")
A1 = '''var bp = el("p"), a = el("a", "btn small ghost", "Send to VeroContext"); a.setAttribute("href", marklet); a.addEventListener("click", function (e) { e.preventDefault(); });
          bp.appendChild(a); body.appendChild(bp);'''
B1 = '''var bp = el("p"); bp.appendChild(sendBtn()); body.appendChild(bp);'''
A2 = '''      window.addEventListener("message", window._vcRead);
'''
B2 = A2 + '''      function sendBtn() { var a = el("a", "vcsend"), im = document.createElement("img"); im.src = "/favicon.svg"; im.alt = ""; im.width = 20; im.height = 20; a.appendChild(im); a.appendChild(document.createTextNode("Send to VeroContext"));
        a.setAttribute("href", marklet); a.title = "Drag me to your bookmarks bar"; a.addEventListener("click", function (e) { e.preventDefault(); a.classList.add("nudge"); setTimeout(function () { a.classList.remove("nudge"); }, 600); }); return a; }
      (function () { var lead = pane.querySelector("p.lead"), box = el("div", "vcsendbox"), tx = el("div"); if (!lead) return;
        box.appendChild(sendBtn()); tx.appendChild(el("b", null, "Read a conversation for us, in one click. ")); tx.appendChild(document.createTextNode("Some forums turn automated readers away, so we only see the search result. Drag this button to your bookmarks bar once. Then, on any conversation from this list, click it and confirm: we sort it again from the full text."));
        box.appendChild(tx); lead.parentNode.insertBefore(box, lead.nextSibling); })();
'''
A3 = '''.notice { margin-top:16px;'''
B3 = '''.vcsend { display:inline-flex; align-items:center; gap:9px; padding:8px 18px 8px 9px; border-radius:999px; background:var(--amber); color:var(--ink); font-weight:700; font-size:14px; text-decoration:none; cursor:grab; box-shadow:0 2px 0 rgba(16,41,65,.25); white-space:nowrap; transition:transform .15s; }
.vcsend:hover { transform:translateY(-1px); } .vcsend.nudge { transform:translateY(-6px); } .vcsend img { display:block; border-radius:50%; background:var(--ink); padding:2px; }
.vcsendbox { display:flex; align-items:center; gap:18px; margin:16px 0 6px; padding:14px 16px; border:1px solid var(--line); background:#fff; font-size:13.5px; line-height:1.5; color:#415D79; } .vcsendbox b { color:var(--ink); }
@media (max-width:700px) { .vcsendbox { flex-direction:column; align-items:flex-start; } }
''' + A3
for src, a in ((js, A1), (js, A2), (html, A3)):
    if src.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (src.count(a), a[:60]))
(root / "app.js").write_text(js.replace(A1, B1).replace(A2, B2))
(root / "index.html").write_text(html.replace(A3, B3))
print("applied")
