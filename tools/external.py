#!/usr/bin/env python3
"""External sources: other websites that describe a company's products.

Three searches, then people decide which sites to follow (a fourth way is adding one by hand in the app):
  1. cited    which pages AI answers cite for a product (the AI Overview on a search for the product name)
  2. search   which other sites rank for the product name and mention it (the same search, so one charge for both)
  3. links    which sites link to the company's pages (DataForSEO backlinks)

  external.py run                      do any refresh a person asked for in the app (cron, every five minutes)
  external.py discover COMPANY [--max N]   run it now for one company; not counted against the plan

Nothing is read from the outside sites here: only search results and link data. Every charge goes to dfs_spend and
job_run. One run stops at CAP dollars. DataForSEO credentials are read inside dataforseo.py, never here.
"""
import json
import re
import sqlite3
import sys
from urllib.parse import urlsplit

import requests

sys.path.insert(0, "/home/adrian/orchestrator")
import db                      # noqa: E402
import dataforseo as D         # noqa: E402

CAP = 1.00                     # dollars for one run
PRODUCTS = 40                  # searches for one run
UK = 2826
SKIP = re.compile(r"(^|\.)(google\.[a-z.]+|gstatic\.com|bing\.com|facebook\.com|instagram\.com|x\.com|twitter\.com|pinterest\.[a-z.]+|linkedin\.com|tiktok\.com)$")


def host(u):
    h = (urlsplit(u if "//" in u else "//" + u).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def toks(s):
    return [t for t in re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)", " ", s.lower())) if len(t) > 1 or t.isdigit()]


class Run:
    def __init__(self, c, rid, tid, limit):
        self.c, self.rid, self.tid, self.limit = c, rid, tid, limit
        self.spent, self.problems, self.pages, self.counts = 0.0, [], {}, {}
        self.h = D.headers()
        self.led = sqlite3.connect(D.DB)
        t = c.execute("select name, slug from tenant where id=%s", (tid,)).fetchone()
        self.company, self.slug = t
        s = c.execute("select config from source where tenant_id=%s and kind='website' limit 1", (tid,)).fetchone()
        cfg = s[0] if s else {}
        self.own = [host(d) for d in [cfg.get("domain") or ""] + list(cfg.get("extra_domains") or []) if d]

    def step(self, text):
        self.c.execute("update external_run set step=%s where id=%s", (text, self.rid)); self.c.commit()

    def charge(self, endpoint, cost):
        self.spent += cost
        D.record(self.led, endpoint + "[verocontext-external:%s]" % self.slug, 1, "live", cost)

    def ours(self, d):
        return any(d == o or d.endswith("." + o) for o in self.own)

    def note(self, url, title, how, entity=None, links_to=None):
        d = host(url)
        if not d or self.ours(d) or SKIP.search(d) or not re.match(r"https?://", url) or len(url) > 2000:
            return
        p = self.pages.setdefault(url, {"domain": d, "title": "", "how": set(), "entity": None, "links_to": None})
        p["how"].add(how); p["title"] = p["title"] or (title or "")[:300]; p["entity"] = p["entity"] or entity; p["links_to"] = p["links_to"] or links_to

    # 1 and 2: one search per product gives the AI answer's citations and the other sites that rank.
    def searches(self):
        rows = self.c.execute("""select e.id, e.name, count(f.id), e.relation::text from entity e left join fact f on f.entity_id = e.id and f.status <> 'retired'
                                 where e.tenant_id=%s and e.kind='product' and e.relation in ('own','supplied') and e.status='active'
                                 group by 1,2,4 order by 3 desc, 2""", (self.tid,)).fetchall()
        seen, todo = set(), []
        for eid, name, _, rel in rows:
            base = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", " ", name)).strip()
            if len(base) < 4 or base.lower() in seen:
                continue
            seen.add(base.lower()); todo.append((eid, base, rel))
        todo = todo[:self.limit]
        self.names = [(eid, toks(base)) for eid, base, _ in [(e, re.sub(r"\([^)]*\)", " ", n), 0) for e, n, _, _ in rows] if len(toks(base)) > 1]
        # The company's own products are searched with its name: "Junior Bed" alone is every junior bed on sale.
        # A product it supplies carries its maker's name and is described by other sellers, so it is searched as it is.
        asks = {}
        for eid, name, rel in todo:
            asks.setdefault("%s %s" % (name, self.company) if rel == "own" or len(name.split()) == 1 else name, (eid, name))
        if len(asks) * 0.004 > CAP - self.spent:
            self.problems.append("the searches were not run: they would pass the spending limit"); return False
        self.step("Searching for %d products. This takes about twenty minutes" % len(asks))
        # The queued mode: one request for all of them, a third of the price of asking one at a time, and the result
        # addresses come back as real addresses. Asked one at a time, most came back as redirect tokens and 7 of 40 failed.
        out = D.serp_tasks(self.h, list(asks), location=UK, depth=20, fallback=False, load_async_ai_overview=True, poll_s=15, timeout_s=1200)
        done = answers = 0
        for q, (eid, name) in asks.items():
            res, err = out.get(q) or (None, "no answer")
            if D.TASK_LAST_COST.get(q) is not None:
                self.spent += D.TASK_LAST_COST[q]; D.record(self.led, "serp/organic[verocontext-external:%s]" % self.slug, 1, "standard", D.TASK_LAST_COST[q])
            if not res:
                self.problems.append("the search for %s did not come back (%s)" % (name, db.scrub(str(err))[:80])); continue
            done += 1
            items = res.get("items") or []
            aio = next((x for x in items if x.get("type") == "ai_overview"), None)
            refs = list((aio or {}).get("references") or [])
            for b in (aio or {}).get("items") or []:
                refs += b.get("references") or []
            answers += bool(aio)
            want = toks(name)
            named = lambda text: all(re.search(r"(^| )%s" % re.escape(t), " ".join(toks(text))) for t in want)
            for r in refs:
                if r.get("url") and "google.com/goto" not in r["url"]:
                    self.note(r["url"], r.get("title"), "ai", eid if named((r.get("title") or "") + " " + (r.get("text") or "") + " " + r["url"]) else None)
            for x in items:
                if x.get("type") == "organic" and x.get("url") and (x.get("rank_group") or 99) <= 10 and "google.com/goto" not in x["url"] \
                        and named((x.get("title") or "") + " " + (x.get("description") or "") + " " + x["url"]):      # the page names the product
                    self.note(x["url"], x.get("title"), "search", eid)
        self.counts.update(products_searched=done, ai_answers=answers)
        return done > 0

    # 3: who links to the company's pages.
    def links(self):
        if not self.own:
            self.problems.append("no website is set up, so links to it could not be looked up"); return False
        if self.spent >= CAP:
            self.problems.append("links were not looked up: the spending limit was reached"); return False
        self.step("Looking up sites that link to %s" % self.own[0])
        try:
            j = requests.post(D.API + "/backlinks/backlinks/live", headers=self.h, timeout=300,
                              json=[{"target": self.own[0], "limit": 1000, "mode": "as_is", "include_subdomains": True,
                                     "backlinks_status_type": "live", "order_by": ["domain_from_rank,desc"]}]).json()
            self.charge("backlinks/backlinks", j.get("cost") or 0.05)
            if j.get("status_code") != 20000:
                raise RuntimeError(j.get("status_message") or "error")
            items = j["tasks"][0]["result"][0].get("items") or []
        except Exception as e:
            self.problems.append("links could not be looked up: %s" % db.scrub(str(e))[:100]); return False
        per, kept = {}, 0
        for it in items:
            u, to = it.get("url_from") or "", it.get("url_to") or ""
            d = host(u)
            # Most links to any site are directories, scrapers and paid articles. A linking page is kept only when its
            # own title names one of the products, which is what a listing or a review does.
            title = " " + " ".join(toks(it.get("page_from_title") or "")) + " "
            eid = next((e for e, want in getattr(self, "names", []) if all((" " + t) in title for t in want)), None)
            if not eid or (it.get("backlink_spam_score") or 0) > 30 or per.get(d, 0) >= 60:
                continue
            per[d] = per.get(d, 0) + 1; kept += 1
            self.note(u, it.get("page_from_title"), "link", eid, to[:500])
        self.counts.update(links_read=len(items), links_kept=kept)
        return True

    def save(self, did_search, did_links):
        self.step("Saving what was found")
        c, doms = self.c, {}
        for url, p in self.pages.items():
            d = doms.setdefault(p["domain"], {"ai": 0, "search": 0, "link": 0})
            for k in p["how"]:
                d[k] += 1
        if did_search:
            c.execute("update external_source set ai_citations=0, search_hits=0 where tenant_id=%s", (self.tid,))
        if did_links:
            c.execute("update external_source set links=0 where tenant_id=%s", (self.tid,))
        ids, new = {}, 0
        for dom, n in doms.items():
            if not re.match(r"^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?\.[a-z]{2,24}$", dom):
                continue
            r = c.execute("""insert into external_source (tenant_id, domain, ai_citations, search_hits, links) values (%s,%s,%s,%s,%s)
                             on conflict (tenant_id, domain) do update set last_seen=now(),
                               ai_citations = case when %s then excluded.ai_citations else external_source.ai_citations end,
                               search_hits  = case when %s then excluded.search_hits  else external_source.search_hits end,
                               links        = case when %s then excluded.links        else external_source.links end
                             returning id, (xmax = 0)""", (self.tid, dom, n["ai"], n["search"], n["link"], did_search, did_search, did_links)).fetchone()
            ids[dom] = r[0]; new += bool(r[1])
        for url, p in self.pages.items():
            if p["domain"] in ids:
                c.execute("""insert into external_page (tenant_id, source_id, url, title, entity_id, found_by, links_to) values (%s,%s,%s,%s,%s,%s,%s)
                             on conflict (tenant_id, url) do update set last_seen=now(), title = case when excluded.title <> '' then excluded.title else external_page.title end,
                               entity_id = coalesce(external_page.entity_id, excluded.entity_id), links_to = coalesce(excluded.links_to, external_page.links_to),
                               found_by = (select array_agg(distinct x) from unnest(external_page.found_by || excluded.found_by) x)""",
                          (self.tid, ids[p["domain"]], url, p["title"], p["entity"], sorted(p["how"]), p["links_to"]))
        self.counts.update(sites=len(ids), new_sites=new, pages=len(self.pages))

    def go(self):
        c = self.c
        c.execute("update external_run set status='running', started_at=now() where id=%s", (self.rid,)); c.commit()
        try:
            a = self.searches(); b = self.links(); self.save(a, b)
            status = "done" if (a or b) else "failed"
        except Exception as e:
            c.rollback(); status = "failed"; self.problems.append("stopped by a fault: %s" % db.scrub(str(e))[:160])
        c.execute("update external_run set status=%s, step='', finished_at=now(), counts=%s, spent_usd=%s, problems=%s where id=%s",
                  (status, json.dumps(self.counts), round(self.spent, 4), json.dumps(self.problems[:30]), self.rid))
        c.execute("insert into job_run (tenant_id, step, n, spent_usd, problems) values (%s,'external',%s,%s,%s)",
                  (self.tid, len(self.pages), round(self.spent, 4), json.dumps(self.problems[:30])))
        c.commit()
        print("EXTERNAL SUMMARY: %s %s; %s; spent $%.3f; problems: %s" % (self.slug, status, json.dumps(self.counts), self.spent, self.problems or "none"))


def main():
    a = sys.argv[1:]
    c = db.connect()
    c.execute("update external_run set status='failed', finished_at=now(), step='', problems='[\"the search stopped before it finished\"]' where status='running' and started_at < now() - interval '45 minutes'"); c.commit()
    if a[:1] == ["run"]:
        todo = c.execute("select id, tenant_id from external_run where status='queued' order by requested_at").fetchall()
        for rid, tid in todo:
            Run(c, rid, tid, PRODUCTS).go()
        if not todo:
            print("EXTERNAL SUMMARY: nothing asked for")
    elif a[:1] == ["discover"] and len(a) >= 2:
        t = c.execute("select id from tenant where slug=%s", (a[1],)).fetchone()
        if not t:
            sys.exit("no company with that short name")
        rid = c.execute("insert into external_run (tenant_id) values (%s) returning id", (t[0],)).fetchone()[0]; c.commit()
        Run(c, rid, t[0], int(a[a.index("--max") + 1]) if "--max" in a else PRODUCTS).go()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
