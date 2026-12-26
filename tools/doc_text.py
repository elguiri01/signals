#!/usr/bin/env python3
"""doc_text.py FILE [LIBDIR] -- print an uploaded document's text as JSON {type, pages, text}. Run with python3 -I.

The file is untrusted. Text only: nothing in it is executed, no links or embedded files are followed.
Reads PDF (text layer), Word .docx, and plain text (.txt, .md, .csv). The type is decided from the file's own
first bytes, not its name. Gives up on a PDF over 400 pages or a Word file that unpacks to more than 60 MB.
"""
import json, re, sys, zipfile
if len(sys.argv) > 2:
    sys.path.append(sys.argv[2])      # where pypdf is installed: isolated mode hides the user site directory
path = sys.argv[1]
head = open(path, "rb").read(8)
if head.startswith(b"%PDF"):
    from pypdf import PdfReader
    r = PdfReader(path)
    if r.is_encrypted:
        r.decrypt("")
    if len(r.pages) > 400:
        sys.exit("over 400 pages")
    out = []
    for p in r.pages:
        try:
            out.append(p.extract_text() or "")
        except Exception:
            out.append("")
    res = {"type": "pdf", "pages": len(r.pages), "text": "\n\n".join(out)}
    try:
        m = r.metadata
        res["created"] = m.creation_date.isoformat() if m and m.creation_date else None
        res["modified"] = m.modification_date.isoformat() if m and m.modification_date else None
    except Exception:
        pass
elif head.startswith(b"PK"):
    z = zipfile.ZipFile(path)
    if "word/document.xml" not in z.namelist():
        sys.exit("not a Word document")
    if sum(i.file_size for i in z.infolist()) > 60 * 1024 * 1024:
        sys.exit("unpacks too large")
    x = z.read("word/document.xml").decode("utf-8", "replace")
    x = re.sub(r"</w:p>|<w:br[^>]*/>", "\n", x); x = re.sub(r"</w:tc>", " | ", x); x = re.sub(r"<[^>]+>", "", x)
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        x = x.replace(a, b)
    res = {"type": "docx", "pages": None, "text": x}
    if "docProps/core.xml" in z.namelist():
        core = z.read("docProps/core.xml").decode("utf-8", "replace")
        for key, tag in (("created", "dcterms:created"), ("modified", "dcterms:modified")):
            m = re.search(r"<%s[^>]*>(\d{4}-\d{2}-\d{2}T[\d:]{8}Z?)</%s>" % (tag, tag), core)
            res[key] = m.group(1) if m else None
else:
    raw = open(path, "rb").read()
    if b"\x00" in raw[:4000]:
        sys.exit("not a text file")
    res = {"type": "text", "pages": None, "text": raw.decode("utf-8", "replace")}
json.dump(res, sys.stdout)
