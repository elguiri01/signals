#!/usr/bin/env python3
"""The version 4 homepage uses the circle image of the live page, unchanged (Adrian, 30 December 2026). build.py hands
home_v4 the image's markup and its word-rotating script, cut from the live page's own source, so neither is typed twice.
Idempotent, anchor-checked, backs up the target, writes nothing on a mismatch."""
import pathlib, shutil, sys
p = pathlib.Path(__file__).resolve().parents[2] / "site" / "build.py"; s = p.read_text()
if "LIVE_VISUAL" in s:
    sys.exit("already applied")
a = '        copy, css, body, js = home_v4.render(CSS, ico(re.match(r"(check)(.*)", "check")), SW, terms)\n'
b = "    import home_v4\n"
if s.count(a) != 1 or s.count(b) != 1:
    sys.exit("anchor mismatch; nothing written")
src = pathlib.Path(__file__).resolve().parents[2].joinpath("site", "build.py").read_text()
s = s.replace(b, b + '''    _src = pathlib.Path(__file__).read_text()
    _i = _src.index('<div class="fv-visual"'); LIVE_VISUAL = _src[_i:_src.index("</section>", _i)]
    _k = _src.index("(function () {\\n  var el = document.getElementById('fv-rotate')"); LIVE_ROTATE = _src[_k:_src.index("})();", _k) + 5]
''').replace(a, a.replace("SW, terms)", "SW, terms, LIVE_VISUAL, LIVE_ROTATE)"))
shutil.copy(p, str(p) + ".bak-20261230-visual"); p.write_text(s); print("patched", p)
