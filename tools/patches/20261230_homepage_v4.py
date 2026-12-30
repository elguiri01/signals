#!/usr/bin/env python3
"""Wires the version 4 homepage into site/build.py behind the homepage_v4 switch, and adds the switch (off).
With the switch off and no --preview, build.py runs exactly the lines it ran before. Idempotent, anchor-checked."""
import json, pathlib, sys
site = pathlib.Path(__file__).resolve().parent.parent.parent / "site"
b = site / "build.py"; s = b.read_text()
if "homepage_v4" in s:
    sys.exit("PATCH SUMMARY: already applied")
tail = '''print("wrote", out.name, len(html), "bytes;", html.count("<svg"), "icons;", "NEW early-access form" if TERMS else "early-access form as before")\n'''
if s.count(tail) != 1 or not s.endswith(tail):
    sys.exit("anchor not found at the end of build.py, nothing written")
s += '''
# ---- Version 4 of the homepage (30 December 2026). Off unless homepage_v4 is switched on; --preview writes it to site/preview/ and never to index.html.
if PREVIEW or SW.get("homepage_v4") is True:
    import home_v4

    def v4(terms):
        copy, css, body, js = home_v4.render(CSS, ico(re.match(r"(check)(.*)", "check")), SW, terms)
        return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{home_v4.e(copy["title"])}</title>
<meta name="description" content="{home_v4.e(copy["meta_description"])}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="icon" href="/favicon.ico" sizes="48x48"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><meta name="theme-color" content="#102941">
<style>{css}</style></head><body>
{re.sub(r"\\{\\{([a-z-]+)(?::(\\d+))?\\}\\}", ico, body)}
<script>{js}</script></body></html>
"""
    if PREVIEW:
        for name, terms in (("homepage-v4.html", False), ("homepage-v4-terms.html", True)):
            (pathlib.Path(__file__).parent / "preview" / name).write_text(v4(terms))
            print("wrote preview/" + name + ";", "early-access form with acceptance" if terms else "early-access form as before")
    else:
        page = v4(SW.get("early_access_terms") is True)
        pathlib.Path(__file__).with_name("index.html").write_text(page)
        print("wrote index.html as the version 4 homepage,", len(page), "bytes")
'''
sw = site / "switches.json"; raw = sw.read_text(); d = json.loads(raw)
a = ' "early_access_terms": false,\n'
if raw.count(a) != 1:
    sys.exit("switches.json is not as expected, nothing written")
b.write_text(s); sw.write_text(raw.replace(a, a + ' "homepage_v4": false,\n'))
json.loads(sw.read_text()); print("PATCH SUMMARY: build.py and switches.json changed")
