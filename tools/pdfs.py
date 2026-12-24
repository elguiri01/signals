#!/usr/bin/env python3
"""pdfs.py SCAN.json OUTDIR [--confirm] [--delay S] -- fetch the PDFs a site scan saw linked, and read their text.

Downloading files is a separate decision from reading pages, so this is its own step and needs --confirm.
Same manners as scan.py: GET only, an honest user agent, one request every DELAY seconds, only the scanned
site's own host, stops after 3 refusals in a row. A file already fetched is not fetched again.
The files are untrusted: they are saved under OUTDIR/files with a hashed name, never executed, and their text is
pulled out by pdf_text.py in a separate isolated process with a time limit.
Writes OUTDIR/pdfs.json: {"docs": [{kind, title, url, category, body, pages}], "problems": [...]}.
"""
import hashlib, json, pathlib, re, subprocess, sys, time, urllib.parse
import requests

UA = "VeroContextBot/0.1 (+https://verocontext.com; document scan run for the site owner)"
MAX_BYTES = 40 * 1024 * 1024
HERE = pathlib.Path(__file__).parent
import pypdf
LIB = str(pathlib.Path(pypdf.__file__).parent.parent)


def main():
    scan, out = json.loads(pathlib.Path(sys.argv[1]).read_text()), pathlib.Path(sys.argv[2])
    delay = float(sys.argv[sys.argv.index("--delay") + 1]) if "--delay" in sys.argv else 3
    host = urllib.parse.urlparse(scan["site"]).netloc.removeprefix("www.")
    urls = [u for u in scan["pdfs"] if urllib.parse.urlparse(u).netloc.removeprefix("www.") == host]
    print(f"{len(scan['pdfs'])} PDF links, {len(urls)} on {host}")
    if "--confirm" not in sys.argv:
        print("nothing fetched: add --confirm"); return
    files = out / "files"; files.mkdir(parents=True, exist_ok=True)
    s = requests.Session(); s.headers["User-Agent"] = UA
    docs, problems, refused, fetched, size = [], [], 0, 0, 0
    for u in urls:
        f = files / (hashlib.sha256(u.encode()).hexdigest()[:20] + ".pdf")
        if not f.exists():
            if refused >= 3:
                problems.append(f"{u}: not tried, the site refused three in a row"); continue
            try:
                with s.get(u, timeout=60, stream=True) as r:
                    if r.status_code in (403, 429, 503):
                        refused += 1; problems.append(f"{u}: refused ({r.status_code})"); time.sleep(delay); continue
                    refused = 0
                    if r.status_code != 200:
                        problems.append(f"{u}: {r.status_code}"); time.sleep(delay); continue
                    data = b""
                    for part in r.iter_content(65536):
                        data += part
                        if len(data) > MAX_BYTES:
                            break
                if len(data) > MAX_BYTES:
                    problems.append(f"{u}: over 40 MB, left"); time.sleep(delay); continue
                if not data.startswith(b"%PDF"):
                    problems.append(f"{u}: not a PDF"); time.sleep(delay); continue
                f.write_bytes(data); fetched += 1
            except requests.RequestException as e:
                problems.append(f"{u}: {type(e).__name__}"); time.sleep(delay); continue
            time.sleep(delay)
        size += f.stat().st_size
        try:
            p = subprocess.run([sys.executable, "-I", str(HERE / "pdf_text.py"), str(f), LIB], capture_output=True, text=True, timeout=120)
            got = json.loads(p.stdout) if p.returncode == 0 else None
        except (subprocess.TimeoutExpired, ValueError):
            got = None
        if not got:
            problems.append(f"{u}: could not be read"); continue
        body = re.sub(r"[ \t]+\n", "\n", got["text"]).strip()
        if len(re.sub(r"\s", "", body)) < 200:
            problems.append(f"{u}: no text layer ({got['pages']} pages, probably scanned images)"); continue
        title = urllib.parse.unquote(u.rsplit("/", 1)[-1])[:-4]
        docs.append({"kind": "pdf", "title": title, "url": u, "category": "website", "body": body, "pages": got["pages"]})
    (out / "pdfs.json").write_text(json.dumps({"site": scan["site"], "fetched": time.strftime("%Y-%m-%d"), "docs": docs, "problems": problems}, indent=1, ensure_ascii=False))
    print(f"PDF SUMMARY: {len(urls)} links, {fetched} fetched now, {len(docs)} with text, {sum(d['pages'] for d in docs)} pages, "
          f"{sum(len(d['body']) for d in docs)} characters, {size / 1e6:.0f} MB held, problems {len(problems)}")
    for x in problems[:12]:
        print("  problem:", x)


if __name__ == "__main__":
    main()
