#!/usr/bin/env python3
"""Set-up moves from the bottom of the menu (under Forum tracking) to second place, under Home. Its address stays
#/set-up. The Help entry moves to "Start here" to match. Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = P.read_text()
if '{ label: "Set-up", open: setupPage },' in s:
    sys.exit("already applied")
E = [('''    var tabs = [{ label: "Home", open: homePage },
''', '''    var tabs = [{ label: "Home", open: homePage },
                { label: "Set-up", open: setupPage },
'''),
     ('''                { label: "How the list is made", group: "Forum tracking", open: trackerStory },
                { label: "Set-up", group: "Forum tracking", open: setupPage }];''', '''                { label: "How the list is made", group: "Forum tracking", open: trackerStory }];'''),
]
for a, b in E:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:60]))
    s = s.replace(a, b)
# Help: the Set-up entry moves to sit after Home, in "Start here". The list is rewritten only if writing it back
# unchanged reproduces the file exactly, so nothing else in it can move.
import json, re
m = re.search(r'var HELP = (\[.*?\n\s*\]);', s, re.S)
H = json.loads(m.group(1))
pre = re.search(r'\n( *)\]$', m.group(1)).group(1)
dump = lambda L: json.dumps(L, indent=1, ensure_ascii=True).replace("\n", "\n" + pre)
if dump(H) != m.group(1):
    sys.exit("help: the list is not in the form this patch can rewrite safely; nothing written")
e = [h for h in H if h["slug"] == "set-up"][0]; H.remove(e); e["group"] = "Start here"
H.insert([h["slug"] for h in H].index("home") + 1, e)
s = s[:m.start(1)] + dump(H) + s[m.end(1):]
P.write_text(s); print("applied")
