#!/usr/bin/env python3
"""A refresh keeps the company that was open. The page always opened the first company by name, so anyone with more
than one was sent to the first on every reload. The choice is now remembered in this browser, per person.
Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"; s = P.read_text()
if "vc.company." in s:
    sys.exit("already applied")
E = [('''            sel.addEventListener("change", function () { holder.textContent = ""; navHolder.textContent = ""; workspace(companies[sel.value], me, holder, navHolder); }); nav.appendChild(sel);
          }
          nav.appendChild(navHolder); box.appendChild(holder); workspace(companies[0], me, holder, navHolder);''',
'''            sel.value = String(first);
            sel.addEventListener("change", function () { try { localStorage.setItem(CKEY, companies[sel.value].id); } catch (e) {} holder.textContent = ""; navHolder.textContent = ""; workspace(companies[sel.value], me, holder, navHolder); }); nav.appendChild(sel);
          }
          nav.appendChild(navHolder); box.appendChild(holder); workspace(companies[first], me, holder, navHolder);'''),
     ('''          if (companies.length > 1) {
            var sel = document.createElement("select"); sel.className = "pick";''',
'''          var CKEY = "vc.company." + uid, first = 0, was = null;      // a refresh keeps the company that was open
          try { was = localStorage.getItem(CKEY); } catch (e) {}
          companies.forEach(function (c, i) { if (c.id === was) first = i; });
          if (companies.length > 1) {
            var sel = document.createElement("select"); sel.className = "pick";''')]
for a, b in E:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written" % s.count(a))
    s = s.replace(a, b)
P.write_text(s); print("applied")
