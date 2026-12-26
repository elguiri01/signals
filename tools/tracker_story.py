#!/usr/bin/env python3
"""Write down what goes into a company's forum list, step by step, so the app can show it.

  tracker_story.py DIR      DIR is the company's tracker folder (tenant.json, sources.json, threads.db)

Reads the tracker's own files and counts, changes nothing in them, and saves one snapshot in tenant.settings -> 'tracker'.
Run after the daily scan. No model, no spend.
"""
import collections, datetime as dt, json, pathlib, re, sqlite3, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db                       # noqa: E402


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    d = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(d))
    import dash, discover, tracker as tk            # the tracker's own code, so the counts are its counts
    T = json.loads((d / "tenant.json").read_text()); S = json.loads((d / "sources.json").read_text())
    c = sqlite3.connect(d / "threads.db"); c.row_factory = sqlite3.Row
    one = lambda q: c.execute(q).fetchone()[0]
    qs = discover.questions(); banks = collections.Counter(b for b, _, _ in qs)
    labels = dict(c.execute("select label, count(*) from threads group by 1").fetchall())
    basis = dict(c.execute("select basis, count(*) from threads group by 1").fetchall())
    on_topic = sum(labels.get(k, 0) for k in tk.ON_TOPIC)
    items = dash.build_items(c, T); shown = [i for i in items if not i["drop"]]
    reasons = collections.Counter(i["drop"].split(":")[0] for i in items if i["drop"])
    names = {t["name"]: t["id"] for t in T["themes"]}
    by_theme = collections.Counter(names.get(i["theme"], "new" if i["theme"] else "none") for i in shown)
    pq = json.loads((d / "pain-queries.json").read_text())["queries"] if (d / "pain-queries.json").exists() else []
    last = one("select max(run_date) from searches")
    by_route = dict(c.execute("select route, count(*) from searches where run_date=? group by 1", (last,)).fetchall())
    found_by = dict(c.execute("select route, count(distinct url) from hits group by 1").fetchall())
    words = [re.sub(r"\\b|\\|[()?]", "", w).replace("  ", " ").strip() for w in re.split(r"\|(?![^(]*\))", T["care_terms"])]
    snap = {
        "as_of": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "list_url": dash.url_for(T),
        "describes": T["describes"], "region": T["region"], "open_months": T["open_months"],
        "themes_note": "Written by the agency on 21 December 2026 from the content gaps list and the product files. Nobody at the company has reviewed them.",
        "search": {"questions": len(qs), "banks": dict(banks), "examples": [q for _, _, q in qs[:6]],
                   "site_topics": S["site_topics"], "brand_terms": S["brand_terms"],
                   "sites_searched": [s["name"] for s in S["sources"] if s.get("site_search")],
                   "searches_run": sum(by_route.values()), "last_search": last, "site_searches": by_route.get("site", 0) + by_route.get("brand", 0),
                   "pain_queries": len(pq), "pain_examples": [x["q"] for x in pq[::max(1, len(pq) // 8)]][:8], "found_by_route": found_by,
                   "reddit_queries": T["reddit"]["queries"], "subreddits": T["reddit"]["subreddits"],
                   "feeds": [f["host"] for f in T["feeds"]], "feeds_refused": T.get("feeds_refused", {})},
        "filter_words": [w for w in words if w][:40],
        "names": [{"name": e["name"], "kind": e["kind"], "aliases": e["aliases"]} for e in T["entities"]],
        "funnel": {"found": one("select count(*) from threads"), "from_reddit": basis.get("reddit", 0), "from_search": basis.get("snippet", 0) + basis.get("page", 0),
                   "from_feeds": basis.get("feed", 0), "place_excluded": labels.get("excluded", 0), "off_topic": labels.get("off_topic", 0),
                   "for_a_person": labels.get("route_to_person", 0), "on_topic": on_topic,
                   "product_question": labels.get("product_question", 0), "problem_question": labels.get("problem_question", 0), "brand_mention": labels.get("brand_mention", 0),
                   "outside_region": on_topic - len(items), "candidates": len(items), "screened_out": dict(reasons), "shown": len(shown),
                   "open": sum(1 for i in shown if i["open"] == "yes"), "names_a_product": sum(1 for i in shown if i["ents"])},
        "by_theme": dict(by_theme),
        "learned": {"rules": len(dash.load_store(T)["rules"]), "examples": len(dash.load_store(T)["examples"]), "marks": one("select count(*) from marks")},
        "last_scan": one("select max(at) from runs"),
        "guidelines": json.loads((d / "forum_rules" / "GUIDELINES.json").read_text()) if (d / "forum_rules" / "GUIDELINES.json").exists() else None,
    }
    p = db.connect()
    n = p.execute("update tenant set settings = jsonb_set(coalesce(settings, '{}'::jsonb), '{tracker}', %s::jsonb) where slug=%s", (json.dumps(snap), T["tenant"])).rowcount
    p.commit()
    f = snap["funnel"]
    print("TRACKER STORY: %s saved=%d; found %d, on topic %d, candidates %d, shown %d (%d open); themes %s" % (T["tenant"], n, f["found"], f["on_topic"], f["candidates"], f["shown"], f["open"], dict(by_theme.most_common(4))))


if __name__ == "__main__":
    main()
