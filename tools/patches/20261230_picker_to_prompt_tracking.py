#!/usr/bin/env python3
"""The product line picker moves from Set-up to the Prompt tracking overview: product lines are not known until the
first passes on a new company have run, and following one in depth is a Prompt tracking matter. When every product
line is already followed, the picker says so instead of showing nothing. Idempotent, anchor-checked."""
import json, pathlib, re, sys
R = pathlib.Path(__file__).resolve().parents[2]
P = R / "app" / "app.js"; s = P.read_text()
if "#/prompt-tracking/lines" in s:
    sys.exit("already applied")
def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written" % (name, s.count(a)))
    return s.replace(a, b)
s = once(s, '''      var deepHost = el("div"); pane.appendChild(deepHost); linePicker(deepHost);\n''', "", "set-up")
i = s.find("    function promptOverview() {\n"); j = s.find("\n    function ", i + 10)
if i < 0 or j < 0 or not s[:j].endswith("      });\n    }"):
    sys.exit("overview: end of the page not found, nothing written")
s = s[:j - len("\n    }")] + '''\n      var deepHost = el("div"); pane.appendChild(deepHost); linePicker(deepHost);   // which product lines are followed in depth, and adding more\n    }''' + s[j:]
s = once(s, 'pick.href = "#/set-up/lines";', 'pick.href = "#/prompt-tracking/lines";', "billing link")
s = once(s, '''        if (d.unpaid && d.unpaid.pay_url) {''', '''        if (d.limit && d.room === 0) p.appendChild(el("p", "hint", "Every product line you have is followed in depth, so there is nothing more to add. When a new product line is accepted at Set-up, it can be added here."));
        if (d.unpaid && d.unpaid.pay_url) {''', "nothing to add")
m = re.search(r'var HELP = (\[.*?\n\s*\]);', s, re.S); H = json.loads(m.group(1))
pre = re.search(r'\n( *)\]$', m.group(1)).group(1); dump = lambda L: json.dumps(L, indent=1, ensure_ascii=True).replace("\n", "\n" + pre)
if dump(H) != m.group(1):
    sys.exit("help: the list is not in the form this patch can rewrite safely; nothing written")
su = [h for h in H if h["slug"] == "set-up"][0]; pt = [h for h in H if h["slug"] == "prompt-tracking"][0]
moved = [n for n in su["notes"] if n.startswith(("At the foot of the page, Product lines followed", "To follow more than your plan holds", "Unticking a product line stops"))]
if len(moved) != 3:
    sys.exit("help: the three picker notes were not found; nothing written")
su["notes"] = [n for n in su["notes"] if n not in moved]
pt["steps"] = pt["steps"] + ["At the foot of the page, Product lines followed in depth lists every product line. Tick the ones to follow in depth, up to the number your plan holds. Ticking never buys anything."]
pt["notes"] = pt["notes"] + moved[1:]
s = s[:m.start(1)] + dump(H) + s[m.end(1):]
T1 = R / "tools" / "selftest.py"; t1 = T1.read_text()
t1 = once(t1, 'pg.goto(base + "#/set-up"); pg.wait_for_timeout(2500); picker =', 'pg.goto(base + "#/prompt-tracking"); pg.wait_for_timeout(2500); picker =', "selftest")
t1 = once(t1, '"the Set-up page shows the lines that can be followed in depth, each with a tick box"', '"the Prompt tracking overview shows the product lines that can be followed in depth, each with a tick box"', "selftest name")
T2 = R / "tools" / "test_upgrade_dialog.py"; t2 = once(T2.read_text(), 'pg.goto(base + "#/set-up/lines")', 'pg.goto(base + "#/prompt-tracking/lines")', "dialog test")
P.write_text(s); T1.write_text(t1); T2.write_text(t2); print("applied")
