#!/usr/bin/env python3
"""The picker could be walked through by clicking in one spot: when a paid upgrade finished, the offer vanished,
the page moved, and the next click landed on another line's row, then on "See the price", then on "Confirm".
Three changes: only the tick box and the line's name toggle it (not the whole row); the picker ignores clicks for
two seconds after it redraws following a payment; and the confirm button names the line being bought.
Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = P.read_text()
if "vc-picker-settle" in s:
    sys.exit("already applied")
E = [('''          row.style.display = "block"; row.appendChild(cb);''', '''          row.style.display = "table"; row.appendChild(cb);'''),
     ('''        p.textContent = ""; p.appendChild(el("h2", null, "Lines followed in depth"));
        var lines = d.lines || [],''', '''        p.textContent = ""; p.appendChild(el("h2", null, "Lines followed in depth"));
        if (said && /^Added and paid/.test(said)) { p.style.pointerEvents = "none"; p.setAttribute("data-vc-picker-settle", "1"); setTimeout(function () { p.style.pointerEvents = ""; p.removeAttribute("data-vc-picker-settle"); }, 2000); }
        var lines = d.lines || [],'''),
     ('''var yes = el("button", "btn", "Confirm and pay " + money(q.due_today, q.currency)), no''', '''var yes = el("button", "btn", "Add " + name(l.key) + " and pay " + money(q.due_today, q.currency)), no''')]
for a, b in E:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:60]))
    s = s.replace(a, b)
P.write_text(s); print("applied")
