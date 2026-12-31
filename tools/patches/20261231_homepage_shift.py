#!/usr/bin/env python3
"""The shift section on the current homepage, below the product panel (Adrian, 31 December 2026). Behind the switch
homepage_shift, which ships off: with it off index.html is written exactly as before. --preview writes
preview/homepage-shift.html. The section's words come from homepage-copy-draft.json through home_v4.shift_section,
the same code the version 4 page uses, so nothing is typed twice.
Idempotent, anchor-checked, backs up nothing it does not change, writes nothing on any mismatch."""
import json, pathlib, sys
S = pathlib.Path(__file__).resolve().parents[2] / "site"
b, h, w = S / "build.py", S / "home_v4.py", S / "switches.json"
bs, hs, ws = b.read_text(), h.read_text(), w.read_text()
if "homepage_shift" in bs:
    sys.exit("already applied")
# home_v4: the section and its styles become things build.py can ask for on their own
css_a = ".fv-shift-body p + p { margin-top:18px; }"
i = hs.index(css_a) if hs.count(css_a) == 1 else -1
j = hs.index("\n", hs.index(".fv-cite {", i)) if i >= 0 else -1
q_a = '    q = re.match(r\'^(.*?)"([^"]+)"\\s*(.*)$\', c["shift_body"], re.S)\n'
sec_a = '<section class="fv-container fv-section" id="shift"><div class="fv-intro"><div><div class="fv-kicker">{e(c["shift_kicker"])}</div><h2>{em(c["shift_h2"])}</h2></div><div class="fv-intro-body fv-shift-body">{shift}</div></div></section>'
k = hs.index(q_a) if hs.count(q_a) == 1 else -1
k2 = hs.index("after))\n", k) + len("after))\n") if k >= 0 else -1
def_a = "def render(css, js_check, sw, terms, live_visual, live_rotate):\n"
out_a, body_a = "out.write_text(html)\n", 'if TERMS:\n'
if min(i, j, k, k2) < 0 or hs.count(sec_a) != 1 or hs.count(def_a) != 1 or bs.count(out_a) != 1 or bs.count(body_a) != 1 or '"homepage_v4": false' not in ws:
    sys.exit("anchor mismatch; nothing written")
shift_css = hs[i:j]
block = hs[k:k2]
fn = ('SHIFT_CSS = r"""' + shift_css + '"""\n\n\ndef shift_section(c):\n    src = c["_sources"]\n' + block +
      '    return \'<section class="fv-container fv-section" id="shift"><div class="fv-intro"><div><div class="fv-kicker">%s</div><h2>%s</h2></div><div class="fv-intro-body fv-shift-body">%s</div></div></section>\' % (e(c["shift_kicker"]), em(c["shift_h2"]), shift)\n\n\n')
hs = hs[:k] + "    shift_html = shift_section(c)\n" + hs[k2:]
hs = hs.replace(sec_a, "{shift_html}").replace(def_a, fn + def_a)
bs = bs.replace(body_a, "BASE_HTML = html\n" + body_a, 1).replace(out_a, '''# The shift section on the current homepage, below the product panel. Off unless homepage_shift is switched on.
def add_shift(h):
    import home_v4
    copy = json.loads(pathlib.Path(__file__).with_name("homepage-copy-draft.json").read_text())
    a = '<section class="fv-container fv-quote-section">'
    if h.count(a) != 1 or h.count("</style></head>") != 1:
        sys.exit("ABORT: the place for the shift section was not found; nothing written.")
    return h.replace("</style></head>", home_v4.SHIFT_CSS + "\\n</style></head>").replace(a, re.sub(r"\\{\\{([a-z-]+)(?::(\\d+))?\\}\\}", ico, home_v4.shift_section(copy)) + a)


if PREVIEW:
    (pathlib.Path(__file__).parent / "preview" / "homepage-shift.html").write_text(add_shift(BASE_HTML))
    print("wrote preview/homepage-shift.html; the current homepage with the shift section")
elif SW.get("homepage_shift") is True:
    html = add_shift(html)
''' + out_a)
ws = ws.replace('"homepage_v4": false', '"homepage_v4": false,\n  "homepage_shift": false')
json.loads(ws)
h.write_text(hs); b.write_text(bs); w.write_text(ws); print("patched build.py, home_v4.py and switches.json")
