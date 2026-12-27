#!/usr/bin/env python3
"""test_watch.py -- the watch and the re-scan rules, against the real database on the made-up test company.
Everything happens in one transaction that is rolled back. No site is contacted. Costs nothing.   python3 tools/test_watch.py
"""
import hashlib, json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, rescan, watch

c = db.connect(); ok = bad = 0


def check(name, cond, extra=""):
    global ok, bad
    ok += bool(cond); bad += not cond
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", name, (" -- " + str(extra)[:260]) if extra and not cond else ""))


tid = c.execute("select id from tenant where slug='vc-test'").fetchone()[0]
has = lambda key: c.execute("select title from watch_item where tenant_id=%s and key=%s and cleared_at is null", (tid, key)).fetchone()


look = lambda: watch.look(c, live=False)
c.execute("delete from watch_item where tenant_id=%s", (tid,))
c.execute("delete from source where tenant_id=%s and kind='website'", (tid,))
sid = c.execute("insert into source (tenant_id, kind, label, config) values (%s,'website','Website',%s) returning id", (tid, json.dumps({"domain": "testwell.example.test"}))).fetchone()[0]
# ten held pages on the company's own site, each with one fact quoted from it
pages = []
ent = c.execute("select id from entity where tenant_id=%s and slug='testwell-t200'", (tid,)).fetchone()[0]
for i in range(10):
    body = "Page %d of the Testwell site. " % i + "Testwell part number %d weighs %d kilograms and is made in Leeds. " % (i, 10 + i) + "Filler sentence about nothing in particular. " * 6
    did = c.execute("insert into document (tenant_id, kind, url, title, content_hash, body, fetched_at, analysed_at) values (%s,'page',%s,%s,%s,%s, now() - interval '3 days', now() - interval '3 days') returning id",
                    (tid, "https://testwell.example.test/p%d/" % i, "Page %d" % i, hashlib.sha256(body.encode()).hexdigest(), body)).fetchone()[0]
    fid = c.execute("insert into fact (tenant_id, entity_id, statement, attribute, kind, status) values (%s,%s,%s,'product_weight','specification','draft') returning id", (tid, ent, "Testwell part %d weighs %d kg." % (i, 10 + i))).fetchone()[0]
    c.execute("insert into fact_source (tenant_id, fact_id, document_id, locator, quote) values (%s,%s,%s,'part 1',%s)", (tid, fid, did, "part number %d weighs %d kilograms" % (i, 10 + i)))
    pages.append({"url": "https://testwell.example.test/p%d/" % i, "title": "Page %d" % i, "body": body, "id": did, "fact": fid})
c.execute("select apply_policy(%s)", (tid,))                    # the facts stand the way real ones do: accepted from their document
already = [{"url": u, "title": t, "body": b} for u, t, b in c.execute("select url, title, body from document where tenant_id=%s and kind='page' and gone_at is null and url is not null and not (id = any(%s))", (tid, [p["id"] for p in pages])).fetchall()]   # the fixture's own pages are always in the scan, unchanged
scan = lambda ps, **k: dict({"scanned": "2026-12-27", "pages": [{"url": p["url"], "title": p["title"], "body": p["body"]} for p in ps] + ([] if k.get("bare") else already), "pdfs": []}, **k)
own = ["testwell.example.test"]

print("the watch")
look()
check("a website that was never re-scanned is on the watch", has("site-never"))
c.execute("update source set last_run_at=now() - interval '20 days' where id=%s", (sid,)); look()
check("once scanned, 'never' is cleared and a scan 20 days old is called stale", not has("site-never") and has("site-stale"), has("site-stale"))
c.execute("update source set last_run_at=now() where id=%s", (sid,)); look()
check("a fresh scan clears it", not has("site-stale"))
c.execute("update document set analysed_at=null where id=%s", (pages[0]["id"],)); look()
check("a document unread for more than two hours is on the watch", has("unread"), has("unread"))
c.execute("update document set analysed_at=now() where id=%s", (pages[0]["id"],)); look()
check("reading it clears the watch", not has("unread"))
n = c.execute("select count(*) from watch_item where tenant_id=%s and alerted_at is not null", (tid,)).fetchone()[0]
check("a test company never alerts the operator", n == 0, n)

print("the re-scan")
r = rescan.apply_scan(c, tid, scan(pages), own)
check("an unchanged site changes nothing", r["changed"] == 0 and r["new"] == 0 and r["missing"] == 0 and r["facts_sent_back"] == 0, r)
ch = [dict(p) for p in pages]; ch[1]["body"] = ch[1]["body"].replace("weighs 11 kilograms", "weighs 14 kilograms")
r = rescan.apply_scan(c, tid, scan(ch, scanned="27 December"), own)
st = c.execute("select check_result, check_note, status::text from fact where id=%s", (pages[1]["fact"],)).fetchone()
d = c.execute("select analysed_at, changed_at is not null, body like '%%14 kilograms%%' from document where id=%s", (pages[1]["id"],)).fetchone()
check("a changed page is stored, marked to be read again", r["changed"] == 1 and d[0] is None and d[1] and d[2], (r, d))
check("the fact it no longer states goes back to a person with the reason", st[0] == "not_stated" and "page changed" in st[1] and st[2] == "draft" and r["facts_sent_back"] == 1, st)
other = c.execute("select check_result from fact where id=%s", (pages[2]["fact"],)).fetchone()[0]
check("facts on pages that did not change are left alone", other is None, other)
look(); check("the watch shows facts sent back", has("facts-gone"), has("facts-gone"))
many = [dict(p, body=p["body"] + " A new line in the footer of every page.") for p in pages]
before = c.execute("select md5(string_agg(content_hash, '' order by url)) from document where tenant_id=%s and kind='page'", (tid,)).fetchone()[0]
r = rescan.apply_scan(c, tid, scan(many), own)
after = c.execute("select md5(string_agg(content_hash, '' order by url)) from document where tenant_id=%s and kind='page'", (tid,)).fetchone()[0]
check("when more than a quarter of pages look changed, nothing is applied", r["applied"] is False and "held" in r and before == after, r)
c.execute("update source set last_result=%s where id=%s", (json.dumps({k: v for k, v in r.items() if k != "read"}), sid)); look()
check("and the watch asks a person to look", has("site-held"))
r = rescan.apply_scan(c, tid, scan(ch + [{"url": "https://testwell.example.test/new/", "title": "New page", "body": "A new page about Testwell. " * 20}]), own)
check("a new page is stored and waits to be read", r["new"] == 1 and c.execute("select analysed_at is null from document where tenant_id=%s and url like '%%/new/'", (tid,)).fetchone()[0], r)
r1 = rescan.apply_scan(c, tid, scan(ch[:9]), own)
g1 = c.execute("select gone_at, missing_scans from document where id=%s", (pages[9]["id"],)).fetchone()
r2 = rescan.apply_scan(c, tid, scan(ch[:9]), own)
g2 = c.execute("select gone_at, missing_scans from document where id=%s", (pages[9]["id"],)).fetchone()
check("a page missing once is only counted", g1[0] is None and g1[1] == 1, g1)
check("a page missing twice running is marked gone", g2[0] is not None and r2["gone"] >= 1, (g2, r2))
r = rescan.apply_scan(c, tid, scan(ch[:3], bare=True), own, finished=False)
check("an incomplete scan marks nothing as missing", r["gone"] == 0 and c.execute("select count(*) from document where tenant_id=%s and kind='page' and url like 'https://testwell%%' and gone_at is null", (tid,)).fetchone()[0] >= 9, r)
r = rescan.apply_scan(c, tid, dict(scan(ch[:9]), pdfs=["https://testwell.example.test/files/New-Brochure.pdf"]), own)
check("a PDF we do not hold is listed, not fetched", r["new_pdfs"] == ["https://testwell.example.test/files/New-Brochure.pdf"] and not c.execute("select 1 from document where tenant_id=%s and url like '%%New-Brochure%%'", (tid,)).fetchone(), r)
c.rollback()
print("TEST SUMMARY: %d of %d passed; everything rolled back" % (ok, ok + bad))
sys.exit(1 if bad else 0)
