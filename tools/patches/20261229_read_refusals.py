#!/usr/bin/env python3
"""The reading step, three faults: (1) a forum that refused its robots file was treated as having no rules, so we
went on to ask for the page; (2) a refusal was recorded as "fetch HTTPError" with no status and no kind, so nobody
could say why a forum was unread; (3) a forum that refused was asked again for every conversation in the run.
Now: an unreadable robots file means do not fetch; the status and the kind of refusal are recorded; and after three
refusals in one run a forum is left alone for the rest of it. Idempotent, anchor-checked."""
import pathlib, sys
p = pathlib.Path(__file__).resolve().parents[1] / "forum.py"
s = p.read_text()
if "def refusal(" in s:
    sys.exit("already applied")
edits = [("""@handler("tracker.read")
def read(ctx):
    import sitemap_source as SS
""", """def refusal(e):
    \"\"\"How a site turned us away, in words: the status and, where it shows, the kind of check behind it.\"\"\"
    code, h = getattr(e, "code", None), getattr(e, "headers", None) or {}
    if code is None:
        return "not reachable (%s)" % type(e).__name__
    try:
        body = e.read(2000).decode("utf8", "ignore")
    except Exception:
        body = ""
    kind = ("Cloudflare challenge" if h.get("cf-mitigated") == "challenge" or "Just a moment" in body
            else "human verification page" if re.search(r"(?i)human verification|captcha|verify you are human", body)
            else "Cloudflare block" if h.get("cf-ray") and code in (401, 403)
            else "sign-in needed" if code == 401 else "too many requests" if code == 429 else "gone" if code in (404, 410) else "")
    return ("refused: %d %s" % (code, kind)).strip()


def robots_says(SS, url, cache):
    \"\"\"(may we fetch, why not). A robots file that is absent allows everything; one we are refused, or cannot reach,
    allows nothing, because we do not know the rules.\"\"\"
    import urllib.error, urllib.robotparser
    p = urlparse(url); base = "%s://%s" % (p.scheme, p.netloc)
    if base not in cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(SS.get(base + "/robots.txt", 300_000, 12).splitlines()); cache[base] = (rp, "")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                rp.parse([]); cache[base] = (rp, "")
            else:
                cache[base] = (None, "robots file " + refusal(e))
        except Exception as e:
            cache[base] = (None, "robots file " + refusal(e))
    rp, why = cache[base]
    if rp is None:
        return False, why
    return (True, "") if rp.can_fetch(SS.UA, url) else (False, "robots disallow")


GIVE_UP_AFTER = 3                                                          # refusals from one forum in one run before it is left alone


@handler("tracker.read")
def read(ctx):
    import sitemap_source as SS
"""),
         ("""    tally = collections.Counter()
    for th, url, host, serp_date, title, snippet in rows:
        note, basis, excerpt, first, last, locked = "", "snippet", "", None, None, None
""", """    tally, robots, turned_away = collections.Counter(), {}, collections.Counter()
    for th, url, host, serp_date, title, snippet in rows:
        note, basis, excerpt, first, last, locked = "", "snippet", "", None, None, None
"""),
         ("""        else:
            try:
                if not SS.allowed(url):
                    note = "robots disallow"
                else:
""", """        elif turned_away[host] >= GIVE_UP_AFTER:
            note = "not asked: this forum refused %d times in this run" % GIVE_UP_AFTER
        else:
            try:
                may, why = robots_says(SS, url, robots)
                if not may:
                    note = why
                    turned_away[host] += why != "robots disallow"
                else:
"""),
         ("""                        note = "challenge or empty page"                    # a 200 is not proof of content
""", """                        note = "challenge or empty page"                    # a 200 is not proof of content
                        turned_away[host] += 1
"""),
         ("""            except Exception as e:
                note = "fetch " + type(e).__name__
        if not last and serp_date:""", """            except Exception as e:
                note = refusal(e)
                turned_away[host] += 1
        if not last and serp_date:""")]
for a, b in edits:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written: %r" % (s.count(a), a[:60]))
for a, b in edits:
    s = s.replace(a, b)
p.write_text(s)
print("applied")
