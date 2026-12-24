#!/usr/bin/env python3
"""pdf_text.py FILE.pdf [LIBDIR] -- print a PDF's text as JSON {pages, text}. Run with python3 -I: the file is untrusted.
Text only: no scripts, attachments or links are followed. Gives up on a file over 400 pages."""
import json, sys
if len(sys.argv) > 2:
    sys.path.append(sys.argv[2])     # where pypdf is installed: isolated mode hides the user site directory
from pypdf import PdfReader
r = PdfReader(sys.argv[1])
if r.is_encrypted:
    r.decrypt("")
n = len(r.pages)
if n > 400:
    sys.exit("over 400 pages")
out = []
for p in r.pages:
    try:
        out.append(p.extract_text() or "")
    except Exception:
        out.append("")
json.dump({"pages": n, "text": "\n\n".join(out)}, sys.stdout)
