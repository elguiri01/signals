#!/usr/bin/env python3
"""The searches could not ask for recent results only, so a weekly run paid again for the same old threads.
tracker.search takes two new arguments: "recent" (d, w, m or y: results from the last day, week, month or year,
passed to Google as its own time filter) and "limit" (at most this many searches, for a trial). Idempotent."""
import pathlib, sys
p = pathlib.Path(__file__).resolve().parents[1] / "forum.py"
s = p.read_text()
if 'ctx.args.get("recent")' in s:
    sys.exit("already applied")
edits = [('''    if ctx.args.get("routes"):
        todo = [j for j in todo if j[0] in ctx.args["routes"]]
''', '''    if ctx.args.get("routes"):
        todo = [j for j in todo if j[0] in ctx.args["routes"]]
    recent = ctx.args.get("recent") if ctx.args.get("recent") in ("d", "w", "m", "y") else None   # Google's own time filter: last day, week, month, year
    if ctx.args.get("limit"):
        todo = todo[:int(ctx.args["limit"])]
'''),
         ('''"depth": DEPTH, "priority": 1, "resolve_goto_urls": True, "tag": "k%d" % n}
                for n, (_r, q, _m) in enumerate(chunk)]
''', '''"depth": DEPTH, "priority": 1, "resolve_goto_urls": True, "tag": "k%d" % n,
                 **({"search_param": "&tbs=qdr:" + recent} if recent else {})}
                for n, (_r, q, _m) in enumerate(chunk)]
''')]
for a, b in edits:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:60]))
for a, b in edits:
    s = s.replace(a, b)
p.write_text(s)
print("applied")
