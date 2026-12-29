#!/usr/bin/env python3
"""Point the product at its own modules for model calls (providers), alerts (alert), AI-engine answers (engines)
and email (mail), and stop putting the portfolio's folder on the import path. Idempotent: a file already changed is
left alone. Aborts without writing anything if an expected line is missing."""
import pathlib, re, sys
T = pathlib.Path(__file__).resolve().parents[1]
ROOT = T.parent
SWAPS = [("import orchestrator as orc", "import providers as orc"),
         ("import llm_router as lr", "import providers as lr"),
         ("import requests, llm_router as lr", "import requests, providers as lr"),
         ("import llm_router\n", "import providers as llm_router\n"),
         ("import notify\n", "import alert as notify\n"),
         ("ai_consensus as AC", "engines as AC"),
         ('txt, cost, _ = llm_router.call("content_expansion", prompt, system=system, max_tokens=max_tokens, force="deepseek")', "txt, cost = llm_router.write(prompt, system=system, max_tokens=max_tokens)"),
         ("    import sendgrid_auth_all as sg\n    d = sg.sg_get_all_authenticated_domains()", "    import mail\n    d = mail.domains()"),
         ("    import sendgrid_auth_all as sg\n    titles = manual()[1]", "    import mail\n    titles = manual()[1]"),
         ('r = requests.post(sg.SG_BASE + "/mail/send", headers=sg.SG_HEADERS, json=msg, timeout=30)', "r = mail.send(msg)"),
         ("The mail key is read inside sendgrid_auth_all.py at runtime, never here.", "The mail key is read inside mail.py at the moment of sending, never here."),
         ('; sys.path.insert(0, "/home/adrian/orchestrator")', ""),
         ('sys.path.insert(0, "/home/adrian/orchestrator")\n', "")]
files = sorted(p for p in list(T.glob("*.py")) + [ROOT / "app" / "deploy.py", ROOT / "site" / "deploy.py"] if p.exists())
out, n = {}, 0
for p in files:
    s = p.read_text(); t = s
    for a, b in SWAPS:
        t = t.replace(a, b)
    if t != s:
        out[p] = t; n += 1
left = [(p.name, m) for p, t in list(out.items()) + [(p, p.read_text()) for p in files if p not in out]
        for m in re.findall(r"import (?:orchestrator|llm_router|notify|ai_consensus|sendgrid_auth_all|dataforseo|sitemap_source)\b[^\n]*", t)
        if " as " not in m or m.split(" as ")[0].split()[-1] in ("orchestrator", "llm_router", "notify", "ai_consensus", "sendgrid_auth_all", "dataforseo", "sitemap_source") and "providers" not in m and "alert" not in m and "dfs" not in m]
left = [x for x in left if not re.search(r"import (providers|alert|dfs|engines|mail|reader)", x[1])]
if left:
    sys.exit("these borrowed imports would remain, nothing written: %s" % left)
for p, t in out.items():
    p.write_text(t)
print("changed %d files" % n if n else "already applied")
