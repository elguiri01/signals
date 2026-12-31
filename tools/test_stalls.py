#!/usr/bin/env python3
"""test_stalls.py -- a worker is killed in the middle of a stage, and everything that should follow is checked.

    python3 tools/test_stalls.py

Makes one made-up free check and one made-up paying company, really, and removes them at the end. Their jobs are
dated a day ahead so the real worker never takes them; the test moves the clock it hands to the watcher instead of
waiting. The one job that runs is a stand-in that sleeps, in its own process, and that process is killed.
Nobody is alerted and nothing is emailed: both are stood in for and counted.
"""
import datetime as dt, json, os, signal, subprocess, sys, time, uuid
import db, stalls

PASS = N = 0
def check(name, ok, detail=None):
    global PASS, N
    N += 1; PASS += bool(ok)
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or detail is None else " | " + str(detail)[:400]))

CHILD = r'''
import sys, time, datetime as dt
sys.path.insert(0, "tools")
import db, jobs, freecheck
jobs.load_handlers()
def stand_in(ctx):
    ctx.side.execute("update free_check set state='running', started_at=coalesce(started_at, now()) where tenant_id=%s", (ctx.tid,))
    freecheck.mark(ctx.side, ctx.tid, "scan", state="working", started=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), note="")
    time.sleep(600)
jobs.HANDLERS["free.scan"] = stand_in
c = db.connect()
r = c.execute("update job set state='running', attempts=1, started_at=now(), heartbeat_at=now() where id=%s returning id, tenant_id, kind, args, attempts, max_attempts", (int(sys.argv[1]),)).fetchone(); c.commit()
jobs.run_job(c, dict(zip(("id", "tenant_id", "kind", "args", "attempts", "max_attempts"), r)))
'''


def main():
    c = db.connect(); host = "stall-%s.example.test" % uuid.uuid4().hex[:8]
    told, mailed = [], []
    send = lambda m, level="info": told.append((level, m))
    notify = lambda _c, tid, which: (mailed.append((str(tid), which)), "email sent")[1]
    tid = pid = None
    try:
        made = c.execute("select free_check_create(null, 'Stall Test Dryers', %s, true)", (host,)).fetchone()[0]
        fid, tid, chain = c.execute("select id, tenant_id, chain from free_check where host=%s and test", (host,)).fetchone()
        c.execute("update job set run_after = now() + interval '1 day' where chain=%s", (chain,))            # the real worker never takes these
        c.execute("update free_quick set state='done', finished_at=now() where tenant_id=%s", (tid,))
        c.execute("update free_check set start_after = now() - interval '1 minute' where id=%s", (fid,)); c.commit()
        only = [str(tid)]
        T = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)
        at = lambda s: T + dt.timedelta(seconds=s)
        look = lambda s: stalls.sweep(c, now=at(s), send=send, notify=notify, only=only)
        stages = lambda s: {x["key"]: x for x in c.execute("select free_check_stages(f, %s) from free_check f where id=%s", (at(s), fid)).fetchone()[0]}
        job = lambda kind: c.execute("select id, state, run_after, error from job where chain=%s and kind=%s order by id desc limit 1", (chain, kind)).fetchone()
        st0 = c.execute("select free_check_stages(f) from free_check f where id=%s", (fid,)).fetchone()[0]
        check("a new check: seven stages, each waiting, none late", made.get("ok") and [x["state"] for x in st0] == ["waiting"] * 7 and not any(x["slow"] or x["stalled"] for x in st0), st0)

        # ---- the worker is killed mid-stage
        jid = job("free.scan")[0]
        child = subprocess.Popen([sys.executable, "-c", CHILD, str(jid)], cwd=str(__import__("pathlib").Path(__file__).resolve().parents[1]), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE); pid = child.pid
        for _ in range(60):
            time.sleep(0.5); c.commit()
            if c.execute("select stages->0->>'state' from free_check where id=%s", (fid,)).fetchone()[0] == "working":
                break
        check("a real worker process took the first stage and the page shows it working", c.execute("select stages->0->>'state' from free_check where id=%s", (fid,)).fetchone()[0] == "working" and child.poll() is None, child.stderr.read() if child.poll() is not None else None)
        os.kill(pid, signal.SIGKILL); child.wait(); pid = None; c.commit()
        check("the worker is killed mid-stage: the job is left marked running, with nobody behind it", job("free.scan")[1] == "running")
        c.execute("update job set started_at=%s, heartbeat_at=%s where id=%s", (at(-400), at(-10), jid)); c.commit()
        s = stages(0)["scan"]
        check("past its expected time and still alive: the page says it is taking longer than usual, not that it stopped", s["slow"] is True and s["stalled"] is False, s)
        check("the watcher does nothing to a stage that is only slow", look(0) == [] and told == [])
        c.execute("update job set started_at=%s, heartbeat_at=%s where id=%s", (at(-400), at(-200), jid)); c.commit()
        s = stages(0)["scan"]
        check("no heartbeat for longer than allowed: the page shows the stage as stopped", s["stalled"] is True and s["slow"] is False, s)
        did = look(0); j = job("free.scan")
        check("the watcher puts the dead job back in the queue: tried once more", j[1] == "queued" and any("tried once more" in d for d in did), did)
        check("nobody is told for a first retry", told == [] and mailed == [])
        check("the page no longer shows it stopped", stages(1)["scan"]["stalled"] is False)
        # a worker takes it again and dies again
        c.execute("update job set state='running', attempts=2, started_at=%s, heartbeat_at=%s where id=%s", (at(300), at(300), jid)); c.commit()
        did = look(700); j = job("free.scan"); sg = stages(700)
        check("it stalls again: the stage is marked failed, with why", j[1] == "failed" and "stalled twice" in j[3] and sg["scan"]["state"] == "failed", (j, did))
        check("the operator is told, once, with the company and the stage", len(told) == 1 and "Stall Test Dryers" in told[0][1] and "Reading your website" in told[0][1], told)
        check("the person is emailed once that results will be late or partial", mailed == [(str(tid), "late")])
        check("the page says which part is missing and that we have been told", sg["scan"]["missing"] is True and sg["scan"]["told"] is True)
        nxt = job("free.facts")
        check("the later stages still run: nothing ahead of the next stage holds the chain", nxt[1] == "queued" and not c.execute("select 1 from job k where k.chain=%s and k.id < %s and k.state in ('queued','running')", (chain, nxt[0])).fetchone())
        check("what was found before the failure can still be read", c.execute("select free_check_results(%s, 3)", (tid,)).fetchone()[0] is not None)

        # ---- queued and never picked up: the worker is down
        s = stages(700 + 86400)["facts"]
        check("a stage that is due and that nothing has picked up shows as stopped", s["stalled"] is True, s)
        did = look(700 + 86400)
        check("it is reported, not failed and not retried: a retry cannot start a worker", job("free.facts")[1] == "queued" and c.execute("select what, retried_at, failed_at from stall_item where tenant_id=%s and kind='free.facts' and cleared_at is null", (tid,)).fetchone() == ("not_picked_up", None, None), did)
        check("the operator is not told a second time for the same check", len(told) == 1 and len(mailed) == 1, told)
        check("but the page shows that we know", stages(700 + 86400)["facts"]["told"] is True)

        # ---- a stage finished and the next was never queued
        c.execute("update job set state='done', finished_at=now() where id=%s", (job("free.facts")[0],))
        c.execute("""update free_check set stages = (select jsonb_agg(case when x.s->>'key'='facts' then x.s || jsonb_build_object('state','done','finished', %s::text) else x.s end order by x.o) from jsonb_array_elements(stages) with ordinality x(s,o)) where id=%s""", (at(700 + 86400).isoformat(), fid))
        c.execute("delete from job where chain=%s and kind='free.check'", (chain,)); c.commit()
        look(700 + 86400)                                                                        # the mended stage leaves the list
        check("a stage that got through is taken off the list", not c.execute("select 1 from stall_item where tenant_id=%s and kind='free.facts' and cleared_at is null", (tid,)).fetchone())
        s = stages(700 + 86400 + 400)["check"]
        check("the stage before finished and the next has no job at all: the page shows it stopped", s["stalled"] is True, s)
        did = look(700 + 86400 + 400)
        check("the watcher queues the missing stage", job("free.check") is not None and job("free.check")[1] == "queued" and any("not_queued" in d for d in did), did)
        check("one notice to the operator for the whole check, through all of this", len(told) == 1)

        # ---- the retry button (an operator made up inside a transaction that is rolled back)
        item = c.execute("select id from stall_item where tenant_id=%s and kind='free.scan' and cleared_at is null", (tid,)).fetchone()[0]
        op = str(uuid.uuid4())
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(uuid.uuid4()), "role": "authenticated"}),)); c.execute("set local role authenticated")
        try:
            c.execute("select stall_retry(%s)", (item,)); refused = False
        except Exception:
            refused = True
        c.rollback()
        check("someone who is not the operator cannot press retry, or read the list", refused)
        c.execute("insert into platform_admin (user_id) values (%s)", (op,)); c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": op, "role": "authenticated"}),)); c.execute("set local role authenticated")
        lst = c.execute("select stall_list()").fetchone()[0]; mine = [x for x in lst if x["id"] == item]
        r = c.execute("select stall_retry(%s)", (item,)).fetchone()[0]; c.execute("reset role")
        after = c.execute("select state from job where id=%s", (jid,)).fetchone()[0], c.execute("select stages->0->>'state' from free_check where id=%s", (fid,)).fetchone()[0], c.execute("select cleared_at is not null from stall_item where id=%s", (item,)).fetchone()[0]
        c.rollback()
        check("the operator's list shows the company, the stage, how long, the last error and that it failed", mine and mine[0]["company"] == "Stall Test Dryers" and mine[0]["stage"] == "Reading your website" and mine[0]["failed"] and "stalled twice" in mine[0]["error"] and mine[0]["seconds"] >= 0, mine)
        check("retry queues the failed stage again, shows it waiting, and takes it off the list", r.get("ok") and after == ("queued", "waiting", True), (r, after))

        # ---- a paying company's set-up
        told.clear()
        ptid = c.execute("insert into tenant (slug, name, billed_to, kind, settings) values (%s, 'Stall Test Engineers', 'company', 'test', %s) returning id", ("vc-stall-" + uuid.uuid4().hex[:8], json.dumps({"signup": {"test": True}}))).fetchone()[0]
        pj = c.execute("insert into job (tenant_id, kind, args, run_after, max_attempts) values (%s, 'truth.rescan', '{}'::jsonb, %s, 2) returning id", (ptid, at(0))).fetchone()[0]; c.commit()
        only.append(str(ptid))
        check("a paying company's first job, on time: nothing is flagged", look(60) == [] and told == [])
        did = look(400)
        check("due and not picked up: the operator is told at once, marked as a paying customer", len(told) == 1 and "PAYING CUSTOMER" in told[0][1] and "Stall Test Engineers" in told[0][1] and told[0][0] == "error", told)
        check("nothing of theirs was stopped or failed", c.execute("select state from job where id=%s", (pj,)).fetchone()[0] == "queued")
        c.execute("update job set state='running', attempts=1, started_at=%s, heartbeat_at=%s where id=%s", (at(500), at(500), pj)); c.commit()
        look(1500)
        check("its worker dies: the job goes back in the queue, with its tries untouched", c.execute("select state, attempts from job where id=%s", (pj,)).fetchone() == ("queued", 0))
        c.execute("update job set state='running', attempts=1, started_at=%s, heartbeat_at=%s where id=%s", (at(1600), at(1600), pj)); c.commit()
        look(2600)
        check("it dies again: still never marked failed by the watcher. A paying customer's work is not given up", c.execute("select state from job where id=%s", (pj,)).fetchone()[0] in ("running", "queued"))
        check("one notice for the set-up, not one a retry", len(told) == 1, told)
        c.execute("insert into platform_admin (user_id) values (%s)", (op,)); c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": op, "role": "authenticated"}),)); c.execute("set local role authenticated")
        ss = c.execute("select setup_stalls(%s)", (ptid,)).fetchone()[0]; top = c.execute("select stall_list()").fetchone()[0][0]; c.execute("reset role"); c.rollback()
        check("the company's own page is told which part is late and that we know", ss and ss[0]["label"] == "Reading your website" and ss[0]["told"] is True, ss)
        check("on the operator's list the paying company comes first", top["paying"] is True and top["company"] == "Stall Test Engineers", top)
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(uuid.uuid4()), "role": "authenticated"}),)); c.execute("set local role authenticated")
        other = c.execute("select setup_stalls(%s)", (ptid,)).fetchone()[0]; c.execute("reset role"); c.rollback()
        check("a person from another company is shown nothing about it", other == [])
        c.execute("delete from entitlement where tenant_id=%s", (ptid,)); c.execute("delete from tenant where id=%s", (ptid,)); c.commit()
    finally:
        c.rollback()
        if pid:
            try: os.kill(pid, signal.SIGKILL)
            except Exception: pass
        if tid:
            for t in ("spend", "free_quick", "free_check", "entitlement"):
                c.execute("delete from %s where tenant_id=%%s" % t, (tid,))
            c.execute("delete from tenant where id=%s", (tid,))
        c.execute("delete from tenant where slug like 'vc-stall-%%' and kind='test'")
        c.commit()
        left = c.execute("select (select count(*) from tenant where own_domain=%s or slug like 'vc-stall-%%'), (select count(*) from free_quick where host=%s)", (host, host)).fetchone()
        check("the made-up companies are removed", left == (0, 0), left)
    print("\nSTALLS: %d of %d passed" % (PASS, N))
    sys.exit(0 if PASS == N else 1)


if __name__ == "__main__":
    main()
