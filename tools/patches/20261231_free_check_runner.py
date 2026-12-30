#!/usr/bin/env python3
"""The free check in the job runner, the cron worker for outside sources, and the website scanner.
Idempotent, anchor-checked: on any mismatch nothing is written. Each target is backed up first."""
import pathlib, shutil, sys
T = pathlib.Path(__file__).resolve().parent.parent
EDITS = {
 "jobs.py": [
  ("    import signup\n    HANDLERS[\"system.signup\"] = signup.job\n",
   "    import signup\n    HANDLERS[\"system.signup\"] = signup.job\n    import freecheck                                                    # noqa: F401  (the free check's seven stages)\n"),
  ("        ctx = Ctx(c, job)\n        if job[\"tenant_id\"] and not job[\"kind\"].startswith(billing.FREE_KINDS):\n",
   "        ctx = Ctx(c, job)\n        import freecheck\n        freecheck.guard(ctx.side, job)                                      # a free check runs its own stages and nothing else\n        if job[\"tenant_id\"] and not job[\"kind\"].startswith(billing.FREE_KINDS):\n"),
  ("        if not billing.runs(c, owner):                                      # where work is queued: a company that may not run has nothing queued for it\n            continue\n",
   "        if not billing.runs(c, owner):                                      # where work is queued: a company that may not run has nothing queued for it\n            continue\n        if owner and c.execute(\"select is_free_check(%s)\", (owner,)).fetchone()[0]:   # a free check runs once: nothing is ever scheduled for it\n            continue\n"),
 ],
 "external.py": [
  ("        for rid, tid in todo:\n            if not billing.runs(c, tid):\n",
   "        for rid, tid in todo:\n            if c.execute(\"select is_free_check(%s)\", (tid,)).fetchone()[0]:\n                continue                                         # a free check's own stage does this, once, inside its limits\n            if not billing.runs(c, tid):\n"),
  ("            if billing.runs(c, tid):\n                read_pages(c, tid, slug)\n",
   "            if billing.runs(c, tid) and not c.execute(\"select is_free_check(%s)\", (tid,)).fetchone()[0]:\n                read_pages(c, tid, slug)\n"),
 ],
 "sources.py": [
  ("        if \"--max\" in sys.argv:\n            args += [\"--max\", sys.argv[sys.argv.index(\"--max\") + 1]]\n",
   "        if \"--max\" in sys.argv:\n            args += [\"--max\", sys.argv[sys.argv.index(\"--max\") + 1]]\n        if \"--pick\" in sys.argv:\n            args.append(\"--pick\")\n"),
 ],
 "scan.py": [
  ("    if not urls:\n        problems.append(\"no page addresses found in the sitemap\")\n",
   "    if \"--pick\" in sys.argv:\n        urls = pick(s, base, urls, limit, allowed_host)\n    if not urls:\n        problems.append(\"no page addresses found in the sitemap\")\n"),
  ("def main():\n    base, out = sys.argv[1].rstrip(\"/\"), pathlib.Path(sys.argv[2])\n",
   '''LOW = re.compile(r"/(blog|news|press|articles?|tag|tags|category|categories|author|feed|cart|basket|checkout|my-account|account|login|register|wishlist|privacy|cookies?|sitemap|search|wp-[a-z]+|page/\\d+|20\\d\\d/\\d\\d|events?|careers?|jobs?|vacanc)", re.I)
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
                if u.startswith("http") and allowed_host(u) and not re.search(r"\\.(jpe?g|png|webp|gif|pdf|zip|mp4)$", u, re.I) and "?" not in u:
                    urls.append(u)
        except Exception:
            pass
        urls = [base + "/"] + urls
    seen, out = set(), []
    for u in urls:
        k = re.sub(r"^https?://(www\\.)?", "", u).rstrip("/")
        if k not in seen:
            seen.add(k); out.append(u)
    rank = lambda iu: (0 if path(iu[1]).strip("/") == "" else 1, 1 if LOW.search(path(iu[1])) else 0, 0 if TELLING.search(path(iu[1])) else 1, path(iu[1]).strip("/").count("/"), iu[0])
    return [u for _, u in sorted(enumerate(out), key=rank)]


def main():
    base, out = sys.argv[1].rstrip("/"), pathlib.Path(sys.argv[2])
'''),
 ],
}
plan = []
for name, edits in EDITS.items():
    p = T / name; s = p.read_text(); new = s
    for a, b in edits:
        if b in new:
            continue
        if new.count(a) != 1:
            sys.exit("%s: anchor not found exactly once, nothing written anywhere: %r" % (name, a[:80]))
        new = new.replace(a, b)
    if new != s:
        plan.append((p, new))
for p, new in plan:
    shutil.copy(p, str(p) + ".bak-20261231-free"); p.write_text(new)
print("PATCH SUMMARY: %d files changed%s" % (len(plan), ": " + ", ".join(p.name for p, _ in plan) if plan else " (already applied)"))
