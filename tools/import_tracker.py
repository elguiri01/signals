#!/usr/bin/env python3
"""import_tracker.py DIR [--commit] -- bring one client's tracker data into the database.

DIR is a tracker folder holding tenant.json, threads.db and learned/<tenant>.json. Imports the tenant,
its pain points (the tracker's themes), the entities on its watch list with their aliases, the communities,
the on-topic threads with what was read from them, and the screen's keep / drop verdicts.
Safe to run again: every row is matched on its natural key and updated. Without --commit it runs and rolls
back, printing what it would have written.

Not imported: marks and relevance rules (they need a signed-in member to belong to, and there are none
yet), and threads the tracker judged off topic.
"""
import json, pathlib, re, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db

KIND = {"own_brand": ("brand", "own"), "own_product": ("product", "own"), "supplied_brand": ("brand", "supplied"),
        "supplied_product": ("product", "supplied")}
ON_TOPIC = ("brand_mention", "product_question", "problem_question")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def place(url, host):
    m = re.search(r"reddit\.com/(r/[^/]+)", url)
    if m:
        return "reddit.com/" + m.group(1)
    m = re.search(r"healthunlocked\.com/([^/]+)", url)
    return "healthunlocked.com/" + m.group(1) if m else host


def main(d, commit):
    d = pathlib.Path(d)
    T = json.loads((d / "tenant.json").read_text())
    s = sqlite3.connect(f"file:{d / 'threads.db'}?mode=ro", uri=True)
    s.row_factory = sqlite3.Row
    c = db.connect()
    n = {}
    try:
        tid = c.execute("""insert into tenant (slug, name, describes, region, own_domain) values (%s,%s,%s,%s,%s)
                           on conflict (slug) do update set name=excluded.name, describes=excluded.describes,
                           region=excluded.region, own_domain=excluded.own_domain returning id""",
                        (T["tenant"], T["company"], T["describes"], T["region"], T["own_domain"])).fetchone()[0]
        pp = {}
        for t in T["themes"]:
            pp[t["id"]] = c.execute("""insert into pain_point (tenant_id, slug, name, coverage, status) values (%s,%s,%s,%s,'active')
                                       on conflict (tenant_id, slug) do update set name=excluded.name, coverage=excluded.coverage
                                       returning id""", (tid, t["id"], t["name"], t.get("coverage") or "unknown")).fetchone()[0]
        n["pain points"] = len(pp)
        ents = []
        for e in T["entities"]:
            kind, rel = KIND.get(e["kind"], ("product", "other"))
            eid = c.execute("""insert into entity (tenant_id, kind, relation, name, slug, status) values (%s,%s,%s,%s,%s,'active')
                               on conflict (tenant_id, slug) do update set kind=excluded.kind, relation=excluded.relation,
                               name=excluded.name returning id""", (tid, kind, rel, e["name"], slug(e["name"]))).fetchone()[0]
            for a in e["aliases"]:
                c.execute("insert into entity_alias values (%s,%s,%s) on conflict do nothing", (tid, eid, a))
            ents.append((eid, re.compile(r"(?i)(?<![A-Za-z])(" + "|".join(re.escape(a) for a in e["aliases"]) + r")(?![A-Za-z])")))
        n["entities"] = len(ents)
        feeds = {f["host"]: f["url"] for f in T.get("feeds", [])}
        refused = set(T.get("feeds_refused", {}))
        rows = s.execute(f"""select t.*, g.question, g.pain_point, g.theme, sc.verdict, sc.reason as drop_reason, sc.why
                             from threads t join signals g on g.url=t.url left join screen sc on sc.url=t.url
                             where t.label in ({','.join('?' * len(ON_TOPIC))}) and coalesce(t.uk,'') <> 'no'""", ON_TOPIC).fetchall()
        comm, links = {}, 0
        for r in rows:
            pl = place(r["url"], r["host"])
            if pl not in comm:
                host = pl.split("/")[0]
                access = "api" if host == "reddit.com" else "feed" if host in feeds else "refused" if host in refused else "search"
                comm[pl] = c.execute("""insert into community (tenant_id, place, access, feed_url, watched, found_by)
                                        values (%s,%s,%s,%s,%s,'tracker import') on conflict (tenant_id, place) do update
                                        set access=excluded.access, feed_url=excluded.feed_url returning id""",
                                     (tid, pl, access, feeds.get(host), access in ("feed", "api"))).fetchone()[0]
            th = c.execute("""insert into thread (tenant_id, community_id, url, title, excerpt, first_post, last_post, closed,
                              question, pain, pain_point_id, answered, has_error, verdict, drop_reason)
                              values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                              on conflict (tenant_id, url) do update set title=excluded.title, excerpt=excluded.excerpt,
                              last_post=excluded.last_post, closed=excluded.closed, question=excluded.question, pain=excluded.pain,
                              pain_point_id=excluded.pain_point_id, answered=excluded.answered, has_error=excluded.has_error,
                              verdict=excluded.verdict, drop_reason=excluded.drop_reason returning id""",
                           (tid, comm[pl], r["url"], r["title"] or "", (r["excerpt"] or r["snippet"] or "")[:2600],
                            (r["first_post"] or None) and r["first_post"][:10], (r["last_post"] or None) and r["last_post"][:10],
                            bool(r["closed"]), r["question"] or "", r["pain_point"] or "", pp.get(r["theme"]),
                            r["answered"] if r["answered"] in ("yes", "partly", "no") else "unknown", bool(r["has_error"]),
                            r["verdict"], (f"{r['drop_reason']}: {r['why']}" if r["verdict"] == "drop" else ""))).fetchone()[0]
            text = " ".join(str(r[k] or "") for k in ("title", "snippet", "excerpt"))
            for eid, pat in ents:
                if pat.search(text):
                    c.execute("insert into thread_entity values (%s,%s,%s) on conflict do nothing", (tid, th, eid)); links += 1
        n.update({"communities": len(comm), "threads": len(rows), "thread-entity links": links})
        chk = c.execute("""select count(*), count(*) filter (where verdict='keep'), count(*) filter (where verdict='drop'),
                           count(*) filter (where pain_point_id is not null) from thread where tenant_id=%s""", (tid,)).fetchone()
        print(f"IMPORT SUMMARY {T['tenant']}: " + ", ".join(f"{v} {k}" for k, v in n.items()))
        print(f"  in the database for this tenant: {chk[0]} threads ({chk[1]} keep, {chk[2]} drop, {chk[3]} tied to a pain point)")
        if commit:
            c.commit(); print("  committed")
        else:
            c.rollback(); print("  rolled back: re-run with --commit to keep it")
    except Exception as e:
        c.rollback(); sys.exit("IMPORT FAILED, nothing kept: " + db.scrub(e).splitlines()[0])
    finally:
        c.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], "--commit" in sys.argv)
