#!/usr/bin/env python3
"""versions.py COMPANY [--dates SCAN.json PDFDIR SUPPLIED_ROOT] -- document dates, and pairs that look like two versions.

Dates (with --dates): a web page's last-modified date from the site's sitemaps; a PDF's created and modified
dates from its own metadata, read in an isolated process. Dates are what the document says, not checked.

Pairs: two documents of the same kind are proposed as versions of one document when
their names are the same once version marks are removed (_03, -2, v4, FINAL, a date) and their text overlaps.
Shared text alone is not used: on Lisclare it proposed 100 pairs, most of them sibling manuals (clip and loop).
So a new version that was also renamed is missed.
The newer is the one with the later date of its own; failing that the higher version mark; failing that the one
read later. Nothing is retired here: a reviewer decides each pair on the Documents page. Pairs already decided
are never proposed again. Costs nothing: no model is used.
"""
import hashlib, html, json, pathlib, re, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import requests
import db

HERE = pathlib.Path(__file__).parent


def stem(title):
    """The name with every digit, separator and version word taken out. Two versions of one document share it;
    sibling documents (the clip and the loop manual, the Ultra and the Ultima) differ by a real word and do not."""
    t = re.sub(r"(?i)(?<![a-z])(final|copy|issue|rev|version|v|jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december)(?![a-z])", "", re.sub(r"[\d_]+", " ", title))
    return re.sub(r"[^a-z]+", "", t.lower())


def mark(title):
    nums = [int(x) for x in re.findall(r"\d+", title[len(title) // 2:]) if len(x) <= 4]
    return nums


def shingles(body):
    w = re.findall(r"[a-z0-9]+", body.lower())
    return {hash(" ".join(w[i:i + 5])) for i in range(0, max(0, len(w) - 4))}


def dates(c, tid, scan, pdfdir, root):
    n = {"pages": 0, "website PDFs": 0, "supplied PDFs": 0}
    site = json.loads(pathlib.Path(scan).read_text())["site"]
    s = requests.Session(); s.headers["User-Agent"] = "VeroContextBot/0.1 (+https://verocontext.com; site scan run for the site owner)"
    todo, seen, last = [site + "/sitemap.xml"], set(), {}
    while todo and len(seen) < 60:
        u = todo.pop(0)
        if u in seen:
            continue
        seen.add(u)
        try:
            x = s.get(u, timeout=30).text
        except requests.RequestException:
            continue
        for block in re.findall(r"<(?:url|sitemap)>(.*?)</(?:url|sitemap)>", x, re.S):
            loc = re.search(r"<loc>\s*([^<\s]+)", block); mod = re.search(r"<lastmod>\s*([^<\s]+)", block)
            if not loc:
                continue
            loc = html.unescape(loc.group(1))
            if loc.endswith(".xml"):
                todo.append(loc)
            elif mod:
                last[loc] = mod.group(1)
    for did, url in c.execute("select id, url from document where tenant_id=%s and kind='page' and url is not null", (tid,)).fetchall():
        if url in last:
            c.execute("update document set source_modified_at=%s where id=%s", (last[url], did)); n["pages"] += 1
    import pypdf
    lib = str(pathlib.Path(pypdf.__file__).parent.parent)
    files = {}
    for did, url, sp in c.execute("select id, url, storage_path from document where tenant_id=%s and kind='pdf'", (tid,)).fetchall():
        if url:
            f = pathlib.Path(pdfdir) / (hashlib.sha256(url.encode()).hexdigest()[:20] + ".pdf"); k = "website PDFs"
        else:
            p = pathlib.Path(root) / (sp or "x"); f = p.parent.parent / "pdfs" / (p.stem + ".pdf"); k = "supplied PDFs"
        if f.exists():
            files[str(f)] = (did, k)
    names = list(files)
    for i in range(0, len(names), 40):
        p = subprocess.run([sys.executable, "-I", str(HERE / "pdf_meta.py"), lib] + names[i:i + 40], capture_output=True, text=True, timeout=600)
        for f, m in (json.loads(p.stdout) if p.returncode == 0 else {}).items():
            if m["created"] or m["modified"]:
                c.execute("update document set source_created_at=%s, source_modified_at=%s where id=%s", (m["created"], m["modified"] or m["created"], files[f][0])); n[files[f][1]] += 1
    c.commit(); print("DATES SUMMARY:", n, f"({len(last)} addresses with a date in the sitemaps)")


def pairs(c, tid):
    docs = c.execute("""select id, kind::text, title, body, coalesce(source_modified_at, source_created_at), fetched_at from document
                        where tenant_id=%s and gone_at is null and kind in ('pdf','upload') and length(body) > 400""", (tid,)).fetchall()
    done = {(str(a), str(b)) for a, b in c.execute("select older_id, newer_id from document_version where tenant_id=%s", (tid,))}
    sh = {d[0]: shingles(d[3]) for d in docs}; st = {d[0]: stem(d[2]) for d in docs}
    new = 0
    for i, a in enumerate(docs):
        for b in docs[i + 1:]:
            sa, sb = sh[a[0]], sh[b[0]]
            if not sa or not sb:
                continue
            over = len(sa & sb) / min(len(sa), len(sb))
            same_name = st[a[0]] == st[b[0]] and len(st[a[0]]) >= 6
            if not (same_name and over >= 0.35):                 # shared text alone is not enough: sibling manuals share most of theirs
                continue
            if a[4] and b[4] and a[4] != b[4]:
                old, newer, how = (a, b, "its own date is later") if a[4] < b[4] else (b, a, "its own date is later")
            elif mark(a[2]) != mark(b[2]) and same_name:
                old, newer, how = (a, b, "its version mark is higher") if mark(a[2]) < mark(b[2]) else (b, a, "its version mark is higher")
            else:
                old, newer, how = (a, b, "we read it later") if a[5] <= b[5] else (b, a, "we read it later")
                if a[5] == b[5]:
                    how = "we cannot tell which is newer, so check both"
            if (str(old[0]), str(newer[0])) in done or (str(newer[0]), str(old[0])) in done:
                continue
            share = len(sh[old[0]] & sh[newer[0]]) / len(sh[old[0]])
            why = "The two have the same name apart from the version mark" + f", and {round(100 * share)}% of the older text is also in the newer. The newer is chosen because {how}."
            c.execute("insert into document_version (tenant_id, older_id, newer_id, why, similarity) values (%s,%s,%s,%s,%s) on conflict do nothing", (tid, old[0], newer[0], why, round(share, 3)))
            new += 1
    c.commit()
    print(f"VERSIONS SUMMARY: {len(docs)} documents compared, {new} new pairs proposed, {c.execute('select count(*) from document_version where tenant_id=%s and status=%s', (tid, 'open')).fetchone()[0]} open")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    c = db.connect()
    r = c.execute("select id from tenant where slug=%s", (sys.argv[1],)).fetchone()
    if not r:
        sys.exit("no such company")
    if "--dates" in sys.argv:
        i = sys.argv.index("--dates"); dates(c, r[0], sys.argv[i + 1], sys.argv[i + 2], sys.argv[i + 3])
    pairs(c, r[0])
