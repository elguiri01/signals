#!/usr/bin/env python3
"""The Billing page links straight to the line picker, which sits at the foot of Set-up at the bottom of the menu
and was hard to find. Arriving by that link scrolls to the picker. Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = P.read_text()
if "vc-billing-lines" in s:
    sys.exit("already applied")
E = [('''        p.appendChild(tb);
        p.appendChild(el("p", "hint", "A limit is met when something new is made:''', '''        p.appendChild(tb);
        var pick = el("a", "btn small", "Choose the lines followed in depth"); pick.id = "vc-billing-lines"; pick.href = "#/set-up/lines"; p.appendChild(pick);
        p.appendChild(el("p", "hint", "A limit is met when something new is made:'''),
     ('''      rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (!p.isConnected) return; if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "The lines could not be loaded."))); return; } draw(r.data); });''',
      '''      rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (!p.isConnected) return; if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "The lines could not be loaded."))); return; } draw(r.data); if (route().sub === "lines") setTimeout(function () { p.scrollIntoView({ block: "start" }); }, 600); });''')]
for a, b in E:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:60]))
    s = s.replace(a, b)
P.write_text(s); print("applied")
