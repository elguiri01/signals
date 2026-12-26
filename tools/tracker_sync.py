#!/usr/bin/env python3
"""Put a company's forum list into the database, where the app reads it, and bring the app's marks back.

  tracker_sync.py DIR [--commit]      DIR is the company's tracker folder. Without --commit it rolls back.

Writes communities (with the summary of each one's posting rules), every on-topic conversation with the screen's
verdict, why it is worth a look, which search found it, and the products it names. A conversation the tracker no
longer lists is kept but marked not listed, so a mark on it is never lost. Does not touch the company, its pain
points or its products. Marks made in the app are copied into the tracker's own file so it learns from them.
Run after the daily scan. No model, no spend.
"""
import collections, json, pathlib, re, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db                                   # noqa: E402


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    d = pathlib.Path(a[0]).resolve(); sys.path.insert(0, str(d))
    import dash, tracker as tk, forum_rules as fr
    T = json.loads((d / "tenant.json").read_text())
    s = sqlite3.connect(d / "threads.db"); s.row_factory = sqlite3.Row
    c = db.connect()
    try:
        tid = c.execute("select id from tenant where slug=%s", (T["tenant"],)).fetchone()[0]
        pp = {r[0]: r[1] for r in c.execute("select slug, id from pain_point where tenant_id=%s", (tid,))}
        als = collections.defaultdict(list)
        for eid, al in c.execute("""select a.entity_id, a.alias from entity_alias a join entity e on e.id=a.entity_id
                                    where a.tenant_id=%s and e.status='active' and length(a.alias) > 3""", (tid,)):
            als[eid].append(al)
        pats = [(eid, re.compile(r"(?i)(?<![A-Za-z])(" + "|".join(re.escape(x) for x in v) + r")(?![A-Za-z])")) for eid, v in als.items()]
        rules = fr.for_dashboard(); feeds = {f["host"]: f["url"] for f in T.get("feeds", [])}; refused = set(T.get("feeds_refused", {}))
        why = collections.defaultdict(list)
        for rule, u in s.execute("SELECT rule, url FROM alerts WHERE url IS NOT NULL"):
            if rule in dash.WHY and dash.WHY[rule] not in why[u]:
                why[u].append(dash.WHY[rule])
        routes = collections.defaultdict(set)
        for u, r in s.execute("SELECT DISTINCT url, route FROM hits"):
            routes[u].add({"bank": "a question search", "site": "a forum topic search", "brand": "a brand search", "pain": "a pain point search", "reddit": "Reddit", "feed": "the forum's feed"}.get(r, r))
        scr = {u: (v, reason, w) for u, v, reason, w in s.execute("SELECT url, verdict, reason, why FROM screen")}
        rows = [r for r in tk.joined(s, T) if r["on_topic"]]
        comm, n_links, n_rules = {}, 0, 0
        c.execute("update thread set listed=false where tenant_id=%s", (tid,))
        for r in rows:
            pl = dash.place(r["url"], r["host"])
            if pl not in comm:
                host = pl.split("/")[0]
                access = "api" if host == "reddit.com" else "feed" if host in feeds else "refused" if host in refused else "search"
                ru = rules["forums"].get(rules["keys"].get(pl))
                n_rules += bool(ru)
                comm[pl] = c.execute("""insert into community (tenant_id, place, access, feed_url, watched, found_by, rules) values (%s,%s,%s,%s,%s,'tracker',%s)
                                        on conflict (tenant_id, place) do update set access=excluded.access, feed_url=excluded.feed_url, rules=excluded.rules
                                        returning id""", (tid, pl, access, feeds.get(host), access in ("feed", "api"), json.dumps(ru) if ru else None)).fetchone()[0]
            v = scr.get(r["url"])
            drop = (f"{v[1]}: {v[2]}" if v[1] != "Rule" else f"By a rule you accepted ({v[2]})") if v and v[0] == "drop" else ""
            found = sorted(routes.get(r["url"], set())) or [{"reddit": "Reddit", "feed": "the forum's feed"}.get(r["basis"], "search")]
            th = c.execute("""insert into thread (tenant_id, community_id, url, title, excerpt, first_post, last_post, closed, question, pain, pain_point_id,
                              pain_note, answered, has_error, verdict, drop_reason, flags, found_by, names, listed)
                              values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true)
                              on conflict (tenant_id, url) do update set community_id=excluded.community_id, title=excluded.title, excerpt=excluded.excerpt,
                              last_post=excluded.last_post, closed=excluded.closed, question=excluded.question, pain=excluded.pain, pain_point_id=excluded.pain_point_id,
                              pain_note=excluded.pain_note, answered=excluded.answered, has_error=excluded.has_error, verdict=excluded.verdict,
                              drop_reason=excluded.drop_reason, flags=excluded.flags, found_by=excluded.found_by, names=excluded.names, listed=true returning id""",
                           (tid, comm[pl], r["url"], r["title"] or "", (r["excerpt"] or r["snippet"] or "")[:2600],
                            (r["first_post"] or None) and r["first_post"][:10], (r["last_post"] or None) and r["last_post"][:10],
                            bool(r["closed"]) or (bool(r["last_post"]) and not r["open"]), r["question"] or "", r["pain_point"] or "", pp.get(r["theme"]),
                            (r["new_theme"] or "") if r["theme"] == "new" else "", r["answered"] if r["answered"] in ("yes", "partly", "no") else "unknown",
                            bool(r["has_error"]), v[0] if v else None, drop, why.get(r["url"], []), ", ".join(found), [e["name"] for e in r["ents"] if e.get("kind") in ("product", "brand") and e.get("name")][:6])).fetchone()[0]
            text = " ".join(str(r[k] or "") for k in ("title", "snippet", "excerpt"))
            for eid, pat in pats:
                if pat.search(text):
                    c.execute("insert into thread_entity values (%s,%s,%s) on conflict do nothing", (tid, th, eid)); n_links += 1
        chk = c.execute("""select count(*) filter (where listed), count(*) filter (where listed and verdict is distinct from 'drop'),
                           count(*) filter (where listed and verdict='drop'), count(*) filter (where not listed) from thread where tenant_id=%s""", (tid,)).fetchone()
        # marks made in the app, back into the tracker's file, so its screen learns from them
        marks = c.execute("""select t.url, m.status::text, m.reason, m.note, coalesce(u.email, 'someone'), m.marked_at from mark m join thread t on t.id=m.thread_id
                             left join auth.users u on u.id=m.marked_by where m.tenant_id=%s""", (tid,)).fetchall()
        print("SYNC SUMMARY %s: %d listed (%d shown, %d dropped by the screen), %d no longer listed; %d places, %d with posting rules; %d product links; %d marks from the app"
              % (T["tenant"], chk[0], chk[1], chk[2], chk[3], len(comm), n_rules, n_links, len(marks)))
        if "--commit" in a:
            c.commit()
            have = {u for (u,) in s.execute("SELECT url FROM marks WHERE by LIKE 'app:%'")}
            for u, st, reason, note, by, at in marks:
                s.execute("INSERT OR REPLACE INTO marks VALUES (?,?,?,?,?,?,(SELECT reviewed FROM marks WHERE url=?))", (u, st, reason, note, "app:" + by, at.isoformat(timespec="seconds"), u))
            for u in have - {m[0] for m in marks}:
                s.execute("DELETE FROM marks WHERE url=? AND by LIKE 'app:%'", (u,))
            s.commit(); print("  committed")
        else:
            c.rollback(); print("  rolled back: add --commit to keep it")
    except Exception as e:
        c.rollback(); sys.exit("SYNC FAILED, nothing kept: " + db.scrub(str(e)).splitlines()[0])


if __name__ == "__main__":
    main()
