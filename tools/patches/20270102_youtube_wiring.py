#!/usr/bin/env python3
"""Wire YouTube in: the worker's route and its two Google secrets at deploy, and the job runner's handler and daily
queue. Idempotent, anchor-checked, backs up first."""
import pathlib, shutil, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
EDITS = {"app/worker.js": ("youtubeRoute", [
 ('import { signupRoute, signupPaid } from "./signup.js";', 'import { signupRoute, signupPaid } from "./signup.js";\nimport { youtubeRoute } from "./youtube.js";'),
 ('    const joined = await signupRoute(req, env, url, { SUPA, KEY });\n    if (joined) return joined;', '    const joined = await signupRoute(req, env, url, { SUPA, KEY });\n    if (joined) return joined;\n    const tube = await youtubeRoute(req, env, url, { SUPA, KEY });\n    if (tube) return tube;')]),
 "app/deploy.py": ("GOOGLE_CLIENT_ID", [
 ('''    files = {"metadata": ("metadata.json", json.dumps(meta), "application/json"),''',
  '''    try:                                        # the Google client for YouTube, if Adrian has placed it: {"google_youtube": {"client_id": "...", "client_secret": "..."}}. Never printed
        with open(db.KEYS) as f:
            gy = json.load(f).get("google_youtube") or {}
    except Exception:
        gy = {}
    if gy.get("client_id") and gy.get("client_secret"):
        meta["bindings"] += [{"type": "secret_text", "name": "GOOGLE_CLIENT_ID", "text": gy["client_id"]}, {"type": "secret_text", "name": "GOOGLE_CLIENT_SECRET", "text": gy["client_secret"]}]
    print("youtube:", "Google client handed to the worker" if any(b["name"] == "GOOGLE_CLIENT_ID" for b in meta["bindings"]) else "not set: no channel can be connected")
    files = {"metadata": ("metadata.json", json.dumps(meta), "application/json"),'''),
 ('''             "signup.js": ("signup.js", (HERE / "signup.js").read_text(), "application/javascript+module"),''',
  '''             "signup.js": ("signup.js", (HERE / "signup.js").read_text(), "application/javascript+module"),
             "youtube.js": ("youtube.js", (HERE / "youtube.js").read_text(), "application/javascript+module"),''')]),
 "tools/jobs.py": ("youtube", [
 ('answers, planner, replies, learn ', 'answers, planner, replies, learn, youtube '),
 ('''    # work that belongs to no company: the balance left with each outside service, once an hour''',
  '''    import youtube                                                          # a connected channel is looked at once a day; a disconnected one is closed at Google
    n += youtube.due(c)
    # work that belongs to no company: the balance left with each outside service, once an hour''')]),
}
out = {}
for name, (mark, edits) in EDITS.items():
    s = (ROOT / name).read_text()
    if mark in s:
        print("already applied:", name); continue
    for old, new in edits:
        if s.count(old) != 1:
            sys.exit("ABORT, nothing written: an anchor in %s matched %d times: %s" % (name, s.count(old), old[:70]))
        s = s.replace(old, new)
    out[name] = s
for name, s in out.items():
    shutil.copy(ROOT / name, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/%s.before-youtube" % name.replace("/", "_"))
    (ROOT / name).write_text(s); print("patched:", name)
