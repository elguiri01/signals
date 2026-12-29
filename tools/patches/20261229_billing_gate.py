#!/usr/bin/env python3
"""The payment gate goes into the job runner, in one place beside the day's spending cap: where a job starts and
again before each paid call. Schedules of a stopped company are not queued. A job stopped for payment fails without
spending, is not retried, says why, and does not page the operator (it is expected, and shown on the System page).
The two older workers ask the same gate in their per-company loops, and the hourly watch does not call a stopped
company's quiet schedules a fault. Idempotent, anchor-checked; nothing is written if any anchor is missing."""
import pathlib, sys
T = pathlib.Path(__file__).resolve().parents[1]
E = {
 "jobs.py": [
  ('''    def check_cap(self, about_to=0.0):
        cap = float(''', '''    def check_cap(self, about_to=0.0):
        billing.gate(self.side, self.tid)                                   # payment first: a company that may not run spends nothing
        cap = float('''),
  ('''        ctx = Ctx(c, job)
        n, summary, problems = fn(ctx)''', '''        ctx = Ctx(c, job)
        if job["tenant_id"] and not job["kind"].startswith(billing.FREE_KINDS):
            billing.gate(ctx.side, job["tenant_id"])                        # where a job starts; check_cap asks again before each paid call
        n, summary, problems = fn(ctx)'''),
  ('''    except Refuse as e:
        c.rollback(); state = "failed"
''', '''    except billing.Stopped as e:
        c.rollback(); state = "stopped"
        c.execute("update job set state='failed', finished_at=now(), error=%s where id=%s", (str(e)[:500], job["id"]))
    except Refuse as e:
        c.rollback(); state = "failed"
'''),
  ('''    if state == "failed":
        tell_operator(c, job["id"])
    return state''', '''    if state == "failed":
        tell_operator(c, job["id"])
    return "failed" if state == "stopped" else state'''),
  ('''    for sid, hours, weekday, last in c.execute("select id, at_hours, weekday, last_queued from job_schedule where enabled for update skip locked").fetchall():
        if weekday is not None and (now.weekday() + 1) % 7 != weekday:
            continue
''', '''    for sid, hours, weekday, last, owner in c.execute("select id, at_hours, weekday, last_queued, tenant_id from job_schedule where enabled for update skip locked").fetchall():
        if weekday is not None and (now.weekday() + 1) % 7 != weekday:
            continue
        if not billing.runs(c, owner):                                      # where work is queued: a company that may not run has nothing queued for it
            continue
'''),
  ('''    c.commit()
    return n


def reap(c):''', '''    if not c.execute("select 1 from job where kind='system.costs' and (state in ('queued','running') or created_at > now() - interval '60 minutes')").fetchone():
        enqueue(c, None, "system.costs", max_attempts=1); n += 1                 # each company's cost this month against its ceiling
    c.commit()
    return n


def reap(c):'''),
  ('''    for k, v in SCRIPTS.items():
        script(k, v)
''', '''    for k, v in SCRIPTS.items():
        script(k, v)
    HANDLERS["system.costs"] = billing.costs_job
'''),
 ],
 "uploads.py": [
  ('''        if spent >= DAILY_CAP:
            print(f"{slug}: {k} read and waiting; today's analysis cap''', '''        if not billing.runs(c, tid):
            print(f"{slug}: {k} read and waiting; this account's paid work is stopped"); continue
        if spent >= DAILY_CAP:
            print(f"{slug}: {k} read and waiting; today's analysis cap'''),
 ],
 "external.py": [
  ('''        for rid, tid in todo:
            Run(c, rid, tid, PRODUCTS).go()''', '''        for rid, tid in todo:
            if not billing.runs(c, tid):
                print("EXTERNAL: a run was asked for by a company whose paid work is stopped; left waiting"); continue
            Run(c, rid, tid, PRODUCTS).go()'''),
  ('''where s.status='tracked' and p.compared_at is null and p.read_problem=''""").fetchall():
            read_pages(c, tid, slug)''', '''where s.status='tracked' and p.compared_at is null and p.read_problem=''""").fetchall():
            if billing.runs(c, tid):
                read_pages(c, tid, slug)'''),
 ],
 "watch.py": [
  ('''        limit = dt.timedelta(days=8) if weekday is not None else dt.timedelta(hours=30)
        if last is not None and now - last > limit:''', '''        limit = dt.timedelta(days=8) if weekday is not None else dt.timedelta(hours=30)
        if last is not None and now - last > limit and billing.runs(c, tid):     # a stopped company's schedules are quiet on purpose'''),
 ],
}
IMPORTS = {"jobs.py": ("import db", "import db, billing"), "uploads.py": None, "external.py": None, "watch.py": None}
out = {}
for name, edits in E.items():
    p = T / name; s = p.read_text()
    if "billing." in s and name != "jobs.py" or (name == "jobs.py" and "billing.gate" in s):
        continue
    for a, b in edits:
        if s.count(a) != 1:
            sys.exit("%s: anchor found %d times, nothing written: %r" % (name, s.count(a), a[:70]))
        s = s.replace(a, b)
    out[p] = s
if not out:
    sys.exit("already applied")
for p, s in out.items():
    print("ready:", p.name)
import re
for p, s in list(out.items()):
    m = re.search(r"^import db\b.*$", s, re.M) or re.search(r"^from jobs import .*$", s, re.M)
    if not m:
        sys.exit("%s: no import line to add billing beside; nothing written" % p.name)
    if "billing" not in m.group(0):
        s = s[:m.end()] + "\nimport billing" + s[m.end():]
    out[p] = s
for p, s in out.items():
    p.write_text(s)
print("applied to %d files" % len(out))
