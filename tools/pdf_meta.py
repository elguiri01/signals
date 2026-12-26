#!/usr/bin/env python3
"""pdf_meta.py LIBDIR FILE... -- print {file: {created, modified}} from each PDF's own metadata. Run with python3 -I."""
import json, sys
sys.path.append(sys.argv[1])
from pypdf import PdfReader
out = {}
for f in sys.argv[2:]:
    try:
        m = PdfReader(f).metadata
        iso = lambda d: d.isoformat() if d else None
        out[f] = {"created": iso(m.creation_date) if m else None, "modified": iso(m.modification_date) if m else None}
    except Exception:
        out[f] = {"created": None, "modified": None}
json.dump(out, sys.stdout)
