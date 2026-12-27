#!/usr/bin/env python3
"""forum_import.py DIR [--commit] -- one-off: bring a client's whole tracker folder into the product database.

DIR is the old tracker folder (tenant.json, sources.json, pain-queries.json, threads.db, forum_rules/, digests/,
learned/). Everything the folder knew is written to the tracker's own tables: settings, the sources register, the
kept searches, every conversation with what was read from it, every search and what it found, alerts, digests, the
forums' rules, and the spend the folder recorded. Safe to run again: rows are matched on their natural keys.
Without --commit it runs and rolls back. The folder is read, never changed.
"""
import datetime as dt, json, pathlib, sqlite3, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db

FAMILIES = ["slings", "hoists", "beds", "mattresses", "stand_aids", "other", "none"]


def day(s):
    try:
        return dt.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def ts(s):
    try:
        t = dt.datetime.fromisoformat(str(s)) if s else None
        return t.replace(tzinfo=dt.timezone.utc) if t and t.tzinfo is None else t
    except ValueError:
        return None


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    d = pathlib.Path(a[0]).resolve(); sys.path.insert(0, str(d))
    T, S = json.loads((d / "tenant.json").read_text()), json.loads((d / "sources.json").read_text())
    s = sqlite3.connect("file:%s?mode=ro" % (d / "threads.db"), uri=True); s.row_factory = sqlite3.Row
    c = db.connect()
    tid = (c.execute("select id from tenant where slug=%s", (T["tenant"],)).fetchone() or sys.exit("no such company"))[0]
    cur = c.cursor()
    # settings
    cfg = {k: T[k] for k in ("care_terms", "open_months", "feeds", "feeds_refused", "entities", "alerts", "reddit") if k in T}
    cfg.update(site_topics=S["site_topics"], brand_terms=S["brand_terms"], community_patterns=S["community_patterns"], status_values=S["status_values"], families=FAMILIES,
               daily_cap_usd=6.0, themes_note="Written by the agency on 21 December 2026 from the content gaps list and the product files. Nobody at the company has reviewed them.")
    c.execute("insert into tracker_state (tenant_id, config) values (%s,%s) on conflict (tenant_id) do update set config=excluded.config, updated_at=now()", (tid, json.dumps(cfg)))
    for x in S["sources"]:
        meta = {k: v for k, v in x.items() if k not in ("host", "name", "audience", "site_search", "status", "fetch")}
        c.execute("""insert into tracker_source (tenant_id, host, name, audience, site_search, status, fetch_rule, meta) values (%s,%s,%s,%s,%s,%s,%s,%s)
                     on conflict (tenant_id, host) do update set name=excluded.name, audience=excluded.audience, site_search=excluded.site_search, status=excluded.status,
                     fetch_rule=excluded.fetch_rule, meta=excluded.meta""",
                  (tid, x["host"], x.get("name", ""), x.get("audience", ""), bool(x.get("site_search")), x.get("status", "unread"), str(x.get("fetch", "")), json.dumps(meta)))
    # the kept searches
    import discover
    qs, seen = [], set()
    for bank, section, q in discover.questions():
        if q.lower() not in seen:
            seen.add(q.lower()); qs.append((tid, "bank", q, json.dumps({"bank": bank, "section": section})))
    pq = d / "pain-queries.json"
    for x in (json.loads(pq.read_text())["queries"] if pq.exists() else []):
        qs.append((tid, "pain", x["q"], json.dumps({k: v for k, v in x.items() if k != "q"})))
    cur.executemany("insert into search_query (tenant_id, route, q, meta) values (%s,%s,%s,%s) on conflict (tenant_id, route, q) do update set meta=excluded.meta, active=true", qs)
    # conversations
    sig = {r["url"]: r for r in s.execute("select * from signals")}
    scr = {r["url"]: r for r in s.execute("select * from screen")}
    fol = {r["url"]: r for r in s.execute("select * from follow")}
    slugs = dict(c.execute("select slug, id from pain_point where tenant_id=%s", (tid,)).fetchall())
    rows = []
    for r in s.execute("select * from threads"):
        g, v, f = sig.get(r["url"]), scr.get(r["url"]), fol.get(r["url"])
        rows.append((tid, r["url"], r["host"] or "", bool(r["registered"]), r["title"] or "", r["snippet"] or "", ts(r["first_seen"]) or dt.datetime.now(dt.timezone.utc), day(r["last_seen"]),
                     day(r["serp_date"]), bool(r["fetched"]), r["basis"] or "", r["fetch_note"] or "", r["excerpt"] or "", day(r["first_post"]), day(r["last_post"]),
                     None if r["closed"] is None else bool(r["closed"]), r["label"], r["family"], r["uk"], r["answered"] if r["answered"] in ("yes", "partly", "no") else "unknown",
                     bool(r["has_error"]), r["reason"] or "", r["score"], r["score_parts"], ts(r["triaged_at"]),
                     (g["question"] or "") if g else "", (g["pain_point"] or "") if g else "", g["theme"] if g else None, (g["new_theme"] or "") if g else "",
                     (g["entities"] or "[]") if g else "[]", ts(g["extracted_at"]) if g else None, slugs.get(g["theme"]) if g else None,
                     v["verdict"] if v else None, (v["reason"] or "") if v else "", (v["why"] or "") if v else "", (v["rule"] or "") if v else "", v["version"] if v else None,
                     (v["model"] or "") if v else "", ts(v["at"]) if v else None,
                     f["comments"] if f else None, ts(f["checked"]) if f else None, ts(f["changed"]) if f else None, ts(f["notified"]) if f else None))
    rows = [tuple(x.replace("\x00", "") if isinstance(x, str) else x for x in r) for r in rows]      # a page can carry a NUL byte; the database will not
    cols = """tenant_id, url, host, registered, title, snippet, first_seen, last_seen, serp_date, fetched, basis, fetch_note, excerpt, first_post, last_post, locked, label, family, uk,
              answered, has_error, reason, score, score_parts, triaged_at, question, pain, theme, new_theme, entities, extracted_at, pain_point_id, verdict, screen_reason, screen_why,
              screen_rule, screen_version, screen_model, screened_at, follow_comments, follow_checked, follow_changed, follow_notified"""
    names = [x.strip() for x in cols.split(",")]
    cur.executemany("insert into thread (%s) values (%s) on conflict (tenant_id, url) do update set %s" % (
        cols, ", ".join(["%s"] * len(names)), ", ".join("%s=excluded.%s" % (n, n) for n in names[2:])), rows)
    ids = dict(c.execute("select url, id from thread where tenant_id=%s", (tid,)).fetchall())
    cur.executemany("""insert into thread_hit (tenant_id, run_date, route, query, meta, thread_id, position) values (%s,%s,%s,%s,%s,%s,%s)
                       on conflict (tenant_id, run_date, route, query, thread_id) do update set position=excluded.position""",
                    [(tid, day(h["run_date"]), h["route"], h["query"], h["meta"] or "{}", ids[h["url"]], h["position"]) for h in s.execute("select * from hits") if h["url"] in ids])
    cur.executemany("""insert into search_run (tenant_id, run_date, route, query, ok, n_organic, n_community, own_position, has_aio, error) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (tenant_id, run_date, route, query) do nothing""",
                    [(tid, day(r["run_date"]), r["route"], r["query"], bool(r["ok"]), r["n_organic"], r["n_community"], r["own_position"],
                      None if r["has_aio"] is None else bool(r["has_aio"]), r["error"]) for r in s.execute("select * from searches")])
    cur.executemany("insert into tracker_alert (tenant_id, key, rule, thread_id, subject, raised, digest) values (%s,%s,%s,%s,%s,%s,%s) on conflict (tenant_id, key) do nothing",
                    [(tid, r["key"], r["rule"], ids.get(r["url"]), r["subject"] or "", day(r["raised"]) or dt.date.today(), r["digest"] or "") for r in s.execute("select * from alerts")])
    n_dig = 0
    for p in sorted((d / "digests").glob("DIGEST-*.md")) + sorted((d / "learned").glob("REVIEW-*.md")):
        tag = p.stem[len("DIGEST-"):] if p.stem.startswith("DIGEST-") else p.stem
        c.execute("insert into tracker_digest (tenant_id, tag, body) values (%s,%s,%s) on conflict (tenant_id, tag) do nothing", (tid, tag, p.read_text())); n_dig += 1
    # the forums' own rules, shared by every company
    n_rules, SUM = 0, ("stance", "headline", "must", "must_not", "ask_first", "evidence", "quotes_dropped", "gaps", "read_as")
    for p in sorted((d / "forum_rules").glob("*.json")):
        x = json.loads(p.read_text())
        if "key" not in x:
            continue
        raw = d / "forum_rules" / "raw" / (x["key"] + ".txt")
        summ = {k: x[k] for k in SUM if k in x} or None
        c.execute("""insert into forum_rules (key, place, status, how, sources, tried, read_on, text_hash, raw, summary, summary_of, summarised_on, override)
                     values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (key) do update set place=excluded.place, status=excluded.status, how=excluded.how,
                     sources=excluded.sources, tried=excluded.tried, read_on=excluded.read_on, text_hash=excluded.text_hash, raw=excluded.raw, summary=excluded.summary,
                     summary_of=excluded.summary_of, summarised_on=excluded.summarised_on, override=excluded.override""",
                  (x["key"], x.get("place", x["key"]), x.get("status", "not_read"), x.get("how", ""), json.dumps(x.get("sources", [])), json.dumps(x["tried"]) if x.get("tried") else None,
                   day(x.get("read_on")), x.get("text_hash"), raw.read_text() if raw.exists() else None, json.dumps(summ) if summ else None, x.get("summary_of"),
                   day(x.get("summarised_on")), json.dumps(x["override"]) if x.get("override") else None))
        n_rules += 1
    g = d / "forum_rules" / "GUIDELINES.json"
    if g.exists():
        c.execute("""insert into forum_rules (key, place, status, how, summary) values ('_guidelines', 'general guidelines for every forum', 'read', 'written by the agency', %s)
                     on conflict (key) do update set summary=excluded.summary""", (g.read_text(),))
    # what the folder recorded spending, so the history is in one place
    c.execute("delete from spend where tenant_id=%s and provider='imported'", (tid,))
    runs = [(tid, "tracker." + r["step"].replace(":", "_"), "imported", "from the old tracker's own record", r["n"] or 0, r["spent"], ts(r["at"])) for r in s.execute("select * from runs") if r["spent"]]
    runs += [(tid, "tracker.label", "imported", "from the run log of 26 December 2026; the old step kept no record", 440, 0.254, ts("2026-12-26T19:00:00")),
             (tid, "tracker.rules_summarise", "imported", "from the run log of 26 December 2026; the old step kept no record", 5, 0.068, ts("2026-12-26T19:09:00"))]
    cur.executemany("insert into spend (tenant_id, step, provider, what, units, usd, at) values (%s,%s,%s,%s,%s,%s,%s)", runs)
    chk = c.execute("""select count(*), count(*) filter (where extracted_at is not null), count(*) filter (where verdict is not null),
                       (select count(*) from thread_hit where tenant_id=%s), (select count(*) from search_run where tenant_id=%s), (select count(*) from tracker_alert where tenant_id=%s),
                       (select count(*) from search_query where tenant_id=%s), (select count(*) from tracker_source where tenant_id=%s)
                       from thread where tenant_id=%s""", (tid,) * 6).fetchone()
    old = [s.execute("select count(*) from " + t).fetchone()[0] for t in ("threads", "signals", "screen", "hits", "searches", "alerts")]
    print("IMPORT SUMMARY %s: conversations %d (folder %d), read for their question %d (%d), screened %d (%d), search hits %d (%d), searches %d (%d), alerts %d (%d); "
          "%d kept searches, %d sources, %d forums' rules, %d digests, $%.2f of recorded spend" % (
              T["tenant"], chk[0], old[0], chk[1], old[1], chk[2], old[2], chk[3], old[3], chk[4], old[4], chk[5], old[5], chk[6], chk[7], n_rules, n_dig, sum(r[5] for r in runs)))
    if "--commit" in a:
        c.commit(); print("  committed")
    else:
        c.rollback(); print("  rolled back: add --commit to keep it")


if __name__ == "__main__":
    main()
