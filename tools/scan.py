#!/usr/bin/env python3
"""scan.py SITE OUT.json [--max N] [--delay S] [--ignore-robots] [--subdomains] [--also DOMAIN,DOMAIN] -- read a client's whole website into documents.

Reads the site's sitemaps, fetches every page slowly under an honest user agent, keeps the words a visitor
would read, and writes OUT.json: {"pages": [{kind, title, url, category, body}], "pdfs": [...], "problems": [...]}.
truth.py loads that file's pages as documents. PDFs are listed, not downloaded: fetching files is a separate decision.

Safe by construction: GET only, one request every DELAY seconds, stops after 3 refusals in a row (a site that
challenges us is telling us to stop), never retries a refused page, and respects robots.txt.
--ignore-robots reads pages robots.txt disallows: only ever on the site owner's instruction, for their own site.
--subdomains also reads addresses on the site's subdomains that its sitemaps name. --also reads further domains
the owner has named, each from its own sitemap. Addresses on any other host are never read.
Text that appears on more than 40% of pages (menus, footers, cookie notices) is removed from all of them.
"""
import collections, html, json, pathlib, re, sys, time, urllib.robotparser
from html.parser import HTMLParser
import requests

UA = "VeroContextBot/0.1 (+https://verocontext.com; site scan run for the site owner)"
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form", "template", "iframe", "select", "button"}
BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "br", "section", "article", "td", "th", "dt", "dd", "figcaption", "blockquote"}


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.title, self.in_title, self.links = [], 0, "", False, []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag == "a":
            self.links.append(dict(attrs).get("href") or "")
        if tag in BLOCK:
            self.out.append("\n")
        if tag in ("h1", "h2", "h3") and not self.skip:
            self.out.append("== ")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        if tag in BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)


def decode(r):
    """The page's text in the right character set. A server that names none gets UTF-8, not the Latin-1 the
    HTTP rule book assumes: that guess turned an em dash into three junk characters on lisclare.com/llm-info/."""
    m = re.search(r"charset=([\w-]+)", r.headers.get("content-type", ""), re.I) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", r.content[:4000], re.I)
    name = m.group(1) if m else "utf-8"
    name = name.decode() if isinstance(name, bytes) else name
    for enc in (name, "utf-8", "cp1252"):
        try:
            return r.content.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return r.content.decode("utf-8", "replace")


def sitemap_urls(s, base):
    seen, todo, urls = set(), [base + "/sitemap.xml"], []
    while todo and len(seen) < 60:
        u = todo.pop(0)
        if u in seen:
            continue
        seen.add(u)
        try:
            r = s.get(u, timeout=30)
        except requests.RequestException:
            continue
        time.sleep(1)
        locs = [html.unescape(x) for x in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)] if r.status_code == 200 else []
        for loc in locs:
            (todo if loc.endswith(".xml") else urls).append(loc)
    return list(dict.fromkeys(urls))


LOW = re.compile(r"/(blog|news|press|articles?|tag|tags|category|categories|author|feed|cart|basket|checkout|my-account|account|login|register|wishlist|privacy|cookies?|sitemap|search|wp-[a-z]+|page/\d+|20\d\d/\d\d|events?|careers?|jobs?|vacanc)", re.I)
TELLING = re.compile(r"/(products?|services?|shop|range|ranges|solutions?|about|what-we-do|sectors?|industr|warrant|deliver|faqs?|contact)", re.I)


def pick(s, base, urls, limit, allowed_host):
    """For a reading with a small page limit: which pages to spend it on. The home page first, then pages about
    what is sold and about the company, the nearest to the home page first; news, blog posts, baskets and legal
    pages last. A site with no sitemap, or a short one, is topped up from the links on its home page. Nothing
    here names a trade."""
    path = lambda u: requests.compat.urlparse(u).path or "/"
    if len(urls) < limit:
        try:
            r = s.get(base + "/", timeout=40); time.sleep(1)
            p = Text(); p.feed(decode(r))
            for h in p.links:
                u = requests.compat.urljoin(r.url, h).split("#")[0]
                if u.startswith("http") and allowed_host(u) and not re.search(r"\.(jpe?g|png|webp|gif|pdf|zip|mp4)$", u, re.I) and "?" not in u:
                    urls.append(u)
        except Exception:
            pass
        urls = [base + "/"] + urls
    seen, out = set(), []
    for u in urls:
        k = re.sub(r"^https?://(www\.)?", "", u).rstrip("/")
        if k not in seen:
            seen.add(k); out.append(u)
    rank = lambda iu: (0 if path(iu[1]).strip("/") == "" else 1, 1 if LOW.search(path(iu[1])) else 0, 0 if TELLING.search(path(iu[1])) else 1, path(iu[1]).strip("/").count("/"), iu[0])
    return [u for _, u in sorted(enumerate(out), key=rank)]


def main():
    base, out = sys.argv[1].rstrip("/"), pathlib.Path(sys.argv[2])
    arg = lambda k, d: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
    limit, delay = int(arg("--max", 600)), arg("--delay", 3)
    s = requests.Session(); s.headers["User-Agent"] = UA
    host = lambda u: (requests.compat.urlparse(u).hostname or "").lower().removeprefix("www.")
    home = host(base)
    also = [d.strip().lower().removeprefix("www.") for d in (sys.argv[sys.argv.index("--also") + 1].split(",") if "--also" in sys.argv else []) if d.strip()]
    subs, robots = "--subdomains" in sys.argv, {}

    def allowed_host(u):
        h = host(u)
        return h == home or h in also or (subs and any(h.endswith("." + d) for d in [home] + also))

    def can_fetch(u):                                         # each host has its own robots.txt
        if "--ignore-robots" in sys.argv:
            return True
        root = "{0.scheme}://{0.netloc}".format(requests.compat.urlparse(u))
        if root not in robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                rp.parse(s.get(root + "/robots.txt", timeout=20).text.splitlines()); robots[root] = rp
            except requests.RequestException:
                robots[root] = None
        return robots[root] is None or robots[root].can_fetch(UA, u)
    found = [u for b in [base] + ["https://" + d for d in also] for u in sitemap_urls(s, b)]
    problems, pages, pdfs, refused = [], [], set(), 0
    off = sum(1 for u in found if not allowed_host(u))
    if off:
        problems.append(f"{off} addresses in the sitemaps are on other hosts and were left")
    urls = [u for u in dict.fromkeys(found) if allowed_host(u) and not re.search(r"\.(jpe?g|png|webp|gif|pdf|zip|mp4)$", u, re.I)]
    if "--pick" in sys.argv:
        urls = pick(s, base, urls, limit, allowed_host)
    if not urls:
        problems.append("no page addresses found in the sitemap")
    for u in urls[:limit]:
        if not can_fetch(u):
            problems.append(f"robots.txt disallows {u}"); continue
        try:
            r = s.get(u, timeout=40)
        except requests.RequestException as e:
            problems.append(f"{u}: {type(e).__name__}"); time.sleep(delay); continue
        time.sleep(delay)
        if r.status_code in (202, 403, 429, 503) or "sgcaptcha" in r.text[:3000].lower():
            refused += 1; problems.append(f"{u}: refused ({r.status_code})")
            if refused >= 3:
                problems.append("three refusals in a row: stopped, as the site asked"); break
            continue
        refused = 0
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            problems.append(f"{u}: {r.status_code} {r.headers.get('content-type', '')[:30]}"); continue
        p = Text()
        try:
            p.feed(decode(r))
        except Exception as e:
            problems.append(f"{u}: unreadable HTML ({type(e).__name__})"); continue
        lines = [re.sub(r"[ \t\xa0]+", " ", x).strip() for x in "".join(p.out).splitlines()]
        pages.append({"url": u, "title": re.sub(r"\s+", " ", p.title).strip()[:200] or u, "lines": [x for x in lines if x and x != "=="]})
        pdfs.update(requests.compat.urljoin(u, h) for h in p.links if h.lower().split("?")[0].endswith(".pdf"))
    seen_on = collections.Counter(l for pg in pages for l in set(pg["lines"]))
    cut = max(3, 0.4 * len(pages))
    docs = []
    for pg in pages:
        body = "\n".join(l for l in pg["lines"] if seen_on[l] < cut)
        if len(body) >= 200:
            docs.append({"kind": "page", "title": pg["title"], "url": pg["url"], "category": "all", "body": body})
    out.write_text(json.dumps({"site": base, "scanned": time.strftime("%Y-%m-%d"), "pages": docs, "pdfs": sorted(pdfs), "problems": problems}, indent=1, ensure_ascii=False))
    print(f"SCAN SUMMARY: {len(urls)} addresses in the sitemap, {len(pages)} pages read, {len(docs)} kept with 200+ characters of their own, "
          f"{sum(len(d['body']) for d in docs)} characters, {len(pdfs)} PDF links seen, problems {len(problems)}")
    for x in problems[:8]:
        print("  problem:", x)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main()
