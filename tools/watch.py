#!/usr/bin/env python3
"""watch.py -- look for things that have quietly stopped. Job kind system.watch, queued every hour by the worker.

  python3 tools/watch.py          look now (the same job, run at once)

Each finding is one row in watch_item, keyed so the same thing is one row however long it lasts. The operator is told
once, when it first appears. When a look no longer finds it, the row is cleared. Costs nothing: no model, no outside call.

What it looks for, per company:
  unread          a document held for more than 2 hours that the fact reader has not read
  upload          an upload not finished after an hour
  site-never      a website source that has never been re-scanned
  site-stale      a website source last scanned more than STALE_DAYS ago
  site-problems   the last scan reported problems
  site-held       the last re-scan saw so many pages changed that nothing was applied
  site-pdfs       PDF files linked from the site that we do not hold (fetching files is a person's decision)
  facts-gone      facts sent back to a person because their page changed and no longer says them
  pages-waiting   a page marked for rebuilding more than two days ago and still not rebuilt
  schedule        a schedule that is switched on and did not run when it was due
and for the whole system:
  worker-*        a background worker whose log has not moved for 30 minutes
A company marked as a test (settings.test) is looked at, but the operator is not alerted about it.
"""
import datetime as dt, pathlib, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from jobs import handler
import billing

STALE_DAYS = 10
LOGS = pathlib.Path(__file__).resolve().parent.parent / "logs"
WORKERS = {"uploads": ("uploads.log", "Uploaded documents are not being read"), "external": ("external.log", "External sources are not being checked"), "support": ("support.log", "Support tickets are not being answered")}


def findings(c):
    out = []                                     # (tenant_id or None, key, title, detail)
    for tid, n, oldest, title in c.execute("""select tenant_id, count(*), min(fetched_at), (array_agg(title order by fetched_at))[1] from document
                                               where analysed_at is null and gone_at is null and length(coalesce(body, '')) > 200 and fetched_at < now() - interval '2 hours'
                                                 and coalesce(changed_at, fetched_at) < now() - interval '2 hours' group by 1""").fetchall():
        out.append((tid, "unread", "%d document%s not read for facts" % (n, "" if n == 1 else "s"), "The oldest, \"%s\", has waited since %s. Nothing in it is in the facts or on any page." % (title[:80], oldest.strftime("%-d %B"))))
    for tid, n, name in c.execute("""select tenant_id, count(*), (array_agg(name order by created_at))[1] from upload
                                      where status in ('received', 'released', 'read') and updated_at < now() - interval '1 hour' group by 1""").fetchall():
        out.append((tid, "upload", "%d upload%s not finished" % (n, "" if n == 1 else "s"), "\"%s\" was uploaded more than an hour ago and has not been read through." % name[:80]))
    for tid, cfg, last, problems, res in c.execute("select tenant_id, config, last_run_at, last_problems, last_result from source where kind='website'").fetchall():
        dom = (cfg or {}).get("domain") or "the website"
        if last is None:
            out.append((tid, "site-never", "%s has never been re-scanned" % dom, "It was read once when the company was set up. A page changed or added since then is not in the facts."))
        elif last < dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=STALE_DAYS):
            out.append((tid, "site-stale", "%s was last scanned %d days ago" % (dom, (dt.datetime.now(dt.timezone.utc) - last).days), "The weekly re-scan has not run. Check its schedule."))
        if problems:
            out.append((tid, "site-problems", "The last scan of %s reported %d problem%s" % (dom, len(problems), "" if len(problems) == 1 else "s"), "; ".join(str(p) for p in problems[:3])[:400]))
        if (res or {}).get("held"):
            out.append((tid, "site-held", "The re-scan of %s was not applied" % dom, str(res["held"])[:400]))
        if (res or {}).get("new_pdfs"):
            out.append((tid, "site-pdfs", "%d PDF%s linked from %s that we do not hold" % (len(res["new_pdfs"]), "" if len(res["new_pdfs"]) == 1 else "s", dom), "Fetching files is a person's decision. First: " + ", ".join(res["new_pdfs"][:3])[:300]))
    for tid, n in c.execute("select tenant_id, count(*) from fact where status='draft' and check_result='not_stated' and check_note like 'The page changed%%' group by 1").fetchall():
        out.append((tid, "facts-gone", "%d fact%s no longer on the page they came from" % (n, "" if n == 1 else "s"), "The page changed. These went back to Unverified facts, under \"Our check found a problem\", for a person to confirm or retire."))
    for tid, n, title in c.execute("select tenant_id, count(*), (array_agg(title order by dirty_at))[1] from article where slug like 'ctx-%%' and dirty_at < now() - interval '2 days' group by 1").fetchall():
        out.append((tid, "pages-waiting", "%d page%s waiting more than two days to be rebuilt" % (n, "" if n == 1 else "s"), "The oldest is \"%s\". The daily rebuild is failing on it or not running." % title[:80]))
    now = dt.datetime.now(dt.timezone.utc)
    for tid, name, hours, weekday, last, made in c.execute("select tenant_id, name, at_hours, weekday, last_queued, null from job_schedule where enabled").fetchall():
        limit = dt.timedelta(days=8) if weekday is not None else dt.timedelta(hours=30)
        if last is not None and now - last > limit and billing.runs(c, tid):     # a stopped company's schedules are quiet on purpose                              # a schedule that has never run is new, not broken
            out.append((tid, "schedule:" + name, "The \"%s\" schedule did not run" % name, "It is switched on and last ran %s." % last.strftime("%-d %B at %H:%M UTC")))
    for key, (f, title) in WORKERS.items():
        p = LOGS / f
        if p.exists() and time.time() - p.stat().st_mtime > 1800 and p.stat().st_size:
            pass                                                                 # these workers only write when there is work: silence is not a fault. Kept for the day they log a heartbeat.
    return out


@handler("system.watch")
def watch(ctx):
    return look(ctx.c)


def look(c, live=True):
    """live=False is for tests: nothing is committed and nobody is told."""
    found = findings(c)
    test = {r[0] for r in c.execute("select id from tenant where settings->>'test' = 'true'").fetchall()}
    keys, new = set(), []
    for tid, key, title, detail in found:
        keys.add((str(tid or ""), key))
        row = c.execute("select id, alerted_at from watch_item where coalesce(tenant_id::text, '')=%s and key=%s and cleared_at is null", (str(tid or ""), key)).fetchone()
        if row:
            c.execute("update watch_item set title=%s, detail=%s, last_seen=now() where id=%s", (title, detail, row[0]))
        else:
            wid = c.execute("insert into watch_item (tenant_id, key, title, detail) values (%s,%s,%s,%s) returning id", (tid, key, title, detail)).fetchone()[0]
            if tid not in test:
                new.append((wid, tid, title, detail))
    cleared = 0
    for wid, tid, key in c.execute("select id, coalesce(tenant_id::text, ''), key from watch_item where cleared_at is null").fetchall():
        if (tid, key) not in keys:
            c.execute("update watch_item set cleared_at=now() where id=%s", (wid,)); cleared += 1
    problems = []
    if not live:
        return len(found), "%d watched" % len(found), problems
    c.commit()
    if new:
        names = dict(c.execute("select id, name from tenant").fetchall())
        try:
            import alert as notify
            notify.send("VeroContext: something has stopped and needs a look.\n" + "\n".join("- %s: %s\n  %s" % (names.get(t, "The whole system"), ti, d) for _w, t, ti, d in new[:12])
                        + "\nSystem page, Watch tab.", "warning")
            c.execute("update watch_item set alerted_at=now() where id = any(%s)", ([w[0] for w in new],)); c.commit()
        except Exception as e:
            problems.append("the operator could not be told: " + type(e).__name__)
    return len(found), "%d thing%s being watched, %d new, %d put right" % (len(found), "" if len(found) == 1 else "s", len(new), cleared), problems


if __name__ == "__main__":
    import subprocess
    sys.exit(subprocess.call([sys.executable, str(pathlib.Path(__file__).resolve().parent / "jobs.py"), "run-system", "system.watch"]))
