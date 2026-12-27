#!/usr/bin/env python3
"""test_jobs.py -- the queue's promises, tested on the live database with jobs of kind test.* that the real worker
never touches and that are deleted at the end. No company's data is read or changed.
"""
import json, sys, pathlib, uuid
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, jobs

c = db.connect()
results = []


def check(name, ok, detail=""):
    results.append(ok); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)) if detail and not ok else ""))


def state(j):
    return c.execute("select state, attempts, error, summary, run_after > now() from job where id=%s", (j,)).fetchone()


calls = []
jobs.HANDLERS["test.ok"] = lambda ctx: (calls.append(ctx.job_id) or 3, "fine", ["one problem"])
jobs.HANDLERS["test.boom"] = lambda ctx: 1 / 0
jobs.HANDLERS["test.refuse"] = lambda ctx: (_ for _ in ()).throw(jobs.Refuse("over the cap"))
jobs.HANDLERS["test.later"] = lambda ctx: (_ for _ in ()).throw(jobs.Later("provider not ready", 7))


def spender(ctx):
    ctx.spend("test", 0.0123, "one call")
    raise RuntimeError("died after paying")
jobs.HANDLERS["test.spend"] = spender

try:
    c.execute("delete from spend where step like 'test.%'"); c.execute("delete from job where kind like 'test.%'"); c.commit()
    ch = str(uuid.uuid4())
    a = jobs.enqueue(c, None, "test.boom", chain=ch, max_attempts=2); b = jobs.enqueue(c, None, "test.ok", chain=ch); d = jobs.enqueue(c, None, "test.ok", chain=ch); c.commit()
    j = jobs.claim(c, test=True)
    check("the first job in a chain is claimed first", j and j["id"] == a, j)
    check("nothing else runs while one job of the same owner is running", jobs.claim(c, test=True) is None)
    st = jobs.run_job(c, j)
    s = state(a)
    check("a step that raises goes back to the queue for later", st == "queued" and s[0] == "queued" and s[4] and "ZeroDivisionError" in s[2], s)
    check("the rest of the chain waits for it", jobs.claim(c, test=True) is None)
    c.execute("update job set run_after=now() where id=%s", (a,)); c.commit()
    j = jobs.claim(c, test=True); st = jobs.run_job(c, j)
    check("after its last try it is marked failed, with the error kept", st == "failed" and state(a)[0] == "failed" and state(a)[1] == 2, state(a))
    j = jobs.claim(c, test=True)
    check("a failed step does not stop the steps after it", j and j["id"] == b, j)
    st = jobs.run_job(c, j); r = c.execute("select state, n, summary, problems from job where id=%s", (b,)).fetchone()
    check("a finished job keeps its count, summary and problems", st == "done" and r[1] == 3 and r[2] == "fine" and r[3] == ["one problem"], r)
    jobs.run_job(c, jobs.claim(c, test=True))
    check("the chain ran in order", calls == [b, d], calls)
    e = jobs.enqueue(c, None, "test.refuse"); c.commit()
    st = jobs.run_job(c, jobs.claim(c, test=True)); s = state(e)
    check("a refusal (a spending cap) fails at once and is not retried", st == "failed" and s[1] == 1 and "over the cap" in s[2], s)
    f = jobs.enqueue(c, None, "test.later"); c.commit()
    st = jobs.run_job(c, jobs.claim(c, test=True)); s = state(f)
    check("waiting on a provider is not a failure and uses up no try", st == "queued" and s[1] == 0 and s[4] and "provider not ready" in s[3], s)
    c.execute("update job set state='cancelled' where id=%s", (f,)); c.commit()
    g = jobs.enqueue(c, None, "test.spend", max_attempts=1); c.commit()
    st = jobs.run_job(c, jobs.claim(c, test=True))
    kept = c.execute("select count(*), sum(usd) from spend where job_id=%s", (g,)).fetchone()
    check("money spent by a job that then died is still on record", st == "failed" and kept[0] == 1 and float(kept[1]) == 0.0123, kept)
    h = jobs.enqueue(c, None, "test.ok", max_attempts=2); c.commit()
    jobs.claim(c, test=True)
    c.execute("update job set heartbeat_at = now() - interval '45 minutes' where id=%s", (h,)); c.commit()
    jobs.reap(c)
    check("a job whose worker died is queued again", state(h)[0] == "queued" and "heartbeat" in state(h)[2], state(h))
    j = jobs.claim(c, test=True); c.execute("update job set heartbeat_at = now() - interval '45 minutes' where id=%s", (h,)); c.commit(); jobs.reap(c)
    check("and marked failed once its tries are used up", state(h)[0] == "failed", state(h))
    i = jobs.enqueue(c, None, "test.nosuch"); c.commit()
    st = jobs.run_job(c, jobs.claim(c, test=True))
    check("an unknown kind of job fails with a plain reason", st == "failed" and "no such kind" in state(i)[2], state(i))
finally:
    c.rollback()
    c.execute("delete from spend where step like 'test.%'"); c.execute("delete from job where kind like 'test.%'"); c.commit()
print("TEST SUMMARY: %d of %d passed; the test jobs were deleted" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
