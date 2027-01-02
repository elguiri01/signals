#!/usr/bin/env python3
"""jobs.py -- the queue every piece of background work goes through.

    jobs.py work                          queue what is due, then run queued jobs until none is left (cron, every minute)
    jobs.py run COMPANY KIND [JSON]       queue one job and run it now, printing its summary
    jobs.py queue COMPANY KIND [JSON]     queue one job for the worker
    jobs.py chain COMPANY SCHEDULE        queue a schedule's steps now, as one chain
    jobs.py schedules COMPANY             give a company the standard schedules (safe to run again; keeps on/off as it is)
    jobs.py status                        what is queued, running and failed; spend this month
    jobs.py kinds                         every kind of job there is

A job is a row: queued, running, done, failed or cancelled. A step that raises is tried again later, three times by
default, then marked failed with the error, shown on the System page and sent to the operator once. A running job
beats once a minute; one that stops beating for half an hour is taken to have died and is queued again. Jobs that
share a chain run one at a time in the order they were queued, and a failed step does not stop the steps after it.
One job runs per company at a time.

Every paid call is written to the spend table by ctx.spend the moment it returns, on its own connection, so the
record survives whatever happens to the job afterwards. ctx.llm and ctx.router do this for model calls. Before each
paid call the day's spend through this queue for the company is checked against its cap
(tracker_state.config.daily_cap_usd, default 6): past it the job fails without spending and is not retried. The cap
is a guard on work that runs by itself. Set-up work a person starts by hand (reading documents, the fact check)
keeps its own per-run limits and does not count towards it.
"""
import datetime as dt, json, pathlib, subprocess, sys, threading, time, traceback, uuid
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import db                                   # noqa: E402
import billing

MAX_RUNNING, LIFETIME_S, STALE_MIN = 3, 55 * 60, 30
BACKOFF_MIN = [5, 30, 120]
DAILY_CAP = 6.00
HANDLERS = {}
DAILY = ["tracker.feeds", "tracker.reddit_scan", "tracker.read", "tracker.label", "tracker.extract", "tracker.alerts", "tracker.review", "tracker.screen",
         "tracker.rules_find", "tracker.rules_reddit", "tracker.rules_summarise", "tracker.refresh", "tracker.follow",
         "tracker.problems", "context.rebuild", "context.match_problems"]
STANDARD = [   # name, steps, hours (UTC), weekday, on from the start, note
    ("daily", DAILY, [6], None, True, "New conversations from feeds and Reddit, read, screened, and the list rebuilt; then the problems heard in them, and any page whose facts changed is rebuilt. A few cents on a quiet day; about 2 cents for each page rebuilt."),
    ("follow", ["tracker.follow"], [10, 14, 18, 22], None, True, "Have replies arrived on conversations someone replied to?"),
    ("weekly searches", [{"kind": "tracker.search", "args": {"recent": "m"}}], [4], 1, False, "Every search again on Mondays, asking only for results from the last month, so it finds new conversations and not the old ones again. About $2.30 a run for a company with 400 searches, so it is off until agreed."),
]
SCRIPTS = {   # older tools that keep their own end-of-run record in job_run; queued here so they retry and show on the System page
    "context.build": ["context.py", "build", "{slug}", "--confirm"],
    "truth.verify": ["verify_facts.py", "{slug}", "--confirm"],
}


class Refuse(Exception):
    """The job must not go on, and trying again would not help: over a spending cap, or missing settings."""


class Later(Exception):
    """Nothing went wrong: the job is waiting on someone else (a provider's queue). Run it again shortly."""
    def __init__(self, msg, minutes=5):
        super().__init__(msg); self.minutes = minutes


def handler(kind):
    def wrap(fn):
        HANDLERS[kind] = fn
        return fn
    return wrap


def side():
    s = db.connect(); s.autocommit = True
    return s


class Ctx:
    def __init__(self, c, job):
        self.c = c
        self.job_id, self.tid, self.kind, self.args = job["id"], job["tenant_id"], job["kind"], job["args"] or {}
        self.side = side()
        self.spent = 0.0
        self.tenant, self.cfg = {}, {}
        if self.tid:
            r = c.execute("select slug, name, describes, region, own_domain, country from tenant where id=%s", (self.tid,)).fetchone()
            self.tenant = dict(zip(("slug", "name", "describes", "region", "own_domain", "country"), r))
            s = c.execute("select config from tracker_state where tenant_id=%s", (self.tid,)).fetchone()
            self.cfg = (s[0] if s else {}) or {}

    def check_cap(self, about_to=0.0):
        billing.gate(self.side, self.tid)                                   # payment first: a company that may not run spends nothing
        cap = float(self.cfg.get("daily_cap_usd", DAILY_CAP))
        today = float(self.side.execute("select coalesce(sum(usd), 0) from spend where tenant_id is not distinct from %s and at >= date_trunc('day', now()) and coalesce(step, '') not like 'answers.%%'", (self.tid,)).fetchone()[0])
        if today + about_to > cap:
            raise Refuse("the day's spending cap of $%.2f would be passed ($%.2f spent today, about $%.2f more wanted); nothing spent" % (cap, today, about_to))

    def spend(self, provider, usd, what="", units=1):
        usd = float(usd or 0)
        self.side.execute("insert into spend (tenant_id, job_id, step, provider, what, units, usd) values (%s,%s,%s,%s,%s,%s,%s)",
                          (self.tid, self.job_id, self.kind, provider, what[:200], units, round(usd, 5)))
        self.spent += usd

    def llm(self, prompt, model, system, max_tokens, what=""):
        import providers as orc
        self.check_cap()
        txt, cost = orc.call_claude(prompt, model=model, system=system, max_tokens=max_tokens)
        self.spend("anthropic", cost, what or model)
        return txt

    def router(self, prompt, model, system, max_tokens, what=""):
        import providers as lr
        self.check_cap()
        txt, cost = lr.call_openrouter(prompt, model=model, system=system, max_tokens=max_tokens)
        self.spend("openrouter", cost, what or model)
        return txt


def load_handlers():
    import forum, forum_rules, forum_reddit, balances, problems, context_jobs, selftest, onboard, company, watch, rescan, variants, answers, planner, replies, learn, youtube      # noqa: F401  (each registers its kinds)

    def script(kind, argv):
        def run(ctx):
            cmd = [sys.executable, str(HERE / argv[0])] + [a.format(slug=ctx.tenant["slug"]) for a in argv[1:]]
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=3 * 3600, cwd=str(HERE.parent))
            tail = [ln for ln in (p.stdout or "").splitlines() if "SUMMARY" in ln][-1:] or (p.stdout or "").strip().splitlines()[-1:]
            if p.returncode != 0:
                raise RuntimeError(db.scrub(((p.stderr or "") + (p.stdout or "")).strip()[-400:]))
            return None, (tail[0] if tail else "finished")[:400], []
        HANDLERS[kind] = run
    for k, v in SCRIPTS.items():
        script(k, v)
    HANDLERS["system.costs"] = billing.costs_job
    HANDLERS["system.billing"] = billing.reread_job
    import signup
    HANDLERS["system.signup"] = signup.job
    import freecheck                                                    # noqa: F401  (the free check's seven stages)


def enqueue(c, tenant_id, kind, args=None, chain=None, schedule_id=None, max_attempts=3):
    return c.execute("insert into job (tenant_id, kind, args, chain, schedule_id, max_attempts) values (%s,%s,%s,%s,%s,%s) returning id",
                     (tenant_id, kind, json.dumps(args or {}), chain, schedule_id, max_attempts)).fetchone()[0]


def queue_schedule(c, sid):
    s = c.execute("select tenant_id, steps from job_schedule where id=%s", (sid,)).fetchone()
    ch = str(uuid.uuid4())
    for st in s[1]:
        enqueue(c, s[0], st["kind"], st.get("args"), chain=ch, schedule_id=sid)
    c.execute("update job_schedule set last_queued=now() where id=%s", (sid,))
    return len(s[1])


def tick(c):
    """Queue every schedule whose hour has come and that has not been queued for it. A schedule missed by more than
    six hours waits for its next hour: a morning run at tea time helps nobody."""
    now, n = dt.datetime.now(dt.timezone.utc), 0
    for sid, hours, weekday, last, owner in c.execute("select id, at_hours, weekday, last_queued, tenant_id from job_schedule where enabled for update skip locked").fetchall():
        if weekday is not None and (now.weekday() + 1) % 7 != weekday:
            continue
        if not billing.runs(c, owner):                                      # where work is queued: a company that may not run has nothing queued for it
            continue
        if owner and c.execute("select is_free_check(%s)", (owner,)).fetchone()[0]:   # a free check runs once: nothing is ever scheduled for it
            continue
        for h in hours:
            due = now.replace(hour=h, minute=0, second=0, microsecond=0)
            if due <= now < due + dt.timedelta(hours=6) and (last is None or last < due):
                if not c.execute("select 1 from job where schedule_id=%s and state in ('queued','running')", (sid,)).fetchone():
                    n += queue_schedule(c, sid)
                break
    import youtube                                                          # a connected channel is looked at once a day; a disconnected one is closed at Google
    n += youtube.due(c)
    # work that belongs to no company: the balance left with each outside service, once an hour
    if not c.execute("select 1 from job where kind='system.balances' and (state in ('queued','running') or created_at > now() - interval '60 minutes')").fetchone():
        enqueue(c, None, "system.balances", max_attempts=1); n += 1
    if not c.execute("select 1 from job where kind='system.learning' and (state in ('queued','running') or created_at > now() - interval '24 hours')").fetchone():
        enqueue(c, None, "system.learning", max_attempts=1); n += 1              # the anonymised totals, once a day
    if not c.execute("select 1 from job where kind='system.watch' and (state in ('queued','running') or created_at > now() - interval '60 minutes')").fetchone():
        enqueue(c, None, "system.watch", max_attempts=1); n += 1                 # and a look for anything that has quietly stopped
    if not c.execute("select 1 from job where kind='system.costs' and (state in ('queued','running') or created_at > now() - interval '60 minutes')").fetchone():
        enqueue(c, None, "system.costs", max_attempts=1); n += 1                 # each company's cost this month against its ceiling
    if c.execute("select early_access_sequence from signup_settings").fetchone()[0] and not c.execute("select 1 from job where kind='system.signup' and (state in ('queued','running') or created_at > now() - interval '10 minutes')").fetchone():
        enqueue(c, None, "system.signup", max_attempts=1); n += 1                # the early-access emails; never queued while the switch is off
    if now.hour == 3 and not c.execute("select 1 from job where kind='system.billing' and (state in ('queued','running') or created_at > now() - interval '20 hours')").fetchone():
        enqueue(c, None, "system.billing", max_attempts=2); n += 1               # nightly: every open subscription read again from Stripe
    c.commit()
    return n


def reap(c):
    rows = c.execute("""update job set state = case when attempts >= max_attempts then 'failed' else 'queued' end,
                               error = 'the worker stopped without finishing: no heartbeat for %s minutes',
                               finished_at = case when attempts >= max_attempts then now() end, run_after = now()
                        where state = 'running' and coalesce(heartbeat_at, started_at) < now() - make_interval(mins => %s)
                        returning id, state, kind, tenant_id""", (STALE_MIN, STALE_MIN)).fetchall()
    c.commit()
    for r in rows:
        if r[1] == "failed":
            tell_operator(c, r[0])
    return len(rows)


def claim(c, test=False):
    r = c.execute("""update job set state='running', attempts=attempts+1, started_at=now(), heartbeat_at=now(), error=''
                     where id = (select j.id from job j
                                  where j.state='queued' and j.run_after <= now() and (j.kind like 'test.%%') = %s
                                    and (j.chain is null or not exists (select 1 from job k where k.chain=j.chain and k.id<j.id and k.state in ('queued','running')))
                                    and not exists (select 1 from job k where k.state='running' and k.tenant_id is not distinct from j.tenant_id)
                                    and (select count(*) from job k where k.state='running') < %s
                                  order by j.id limit 1 for update skip locked)
                     returning id, tenant_id, kind, args, attempts, max_attempts""", (test, MAX_RUNNING)).fetchone()
    c.commit()
    return dict(zip(("id", "tenant_id", "kind", "args", "attempts", "max_attempts"), r)) if r else None


def tell_operator(c, job_id):
    try:
        r = c.execute("select j.kind, coalesce(t.name, ''), j.error from job j left join tenant t on t.id=j.tenant_id where j.id=%s", (job_id,)).fetchone()
        if r[0].startswith("test."):
            return
        import alert as notify
        notify.send("VeroContext: a job failed and will not be tried again. %s for %s: %s. It is on the System page." % (r[0], r[1] or "no company", r[2][:200]), "warning")
    except Exception:
        pass


def run_job(c, job):
    """Run one claimed job to an end state. Returns that state."""
    stop = threading.Event()
    hb = side()

    def beat():
        while not stop.wait(60):
            try:
                hb.execute("update job set heartbeat_at=now() where id=%s", (job["id"],))
            except Exception:
                pass
    threading.Thread(target=beat, daemon=True).start()
    state = "done"
    try:
        fn = HANDLERS.get(job["kind"])
        if not fn:
            raise Refuse("no such kind of job: " + job["kind"])
        ctx = Ctx(c, job)
        import freecheck
        freecheck.guard(ctx.side, job)                                      # a free check runs its own stages and nothing else
        if job["tenant_id"] and not job["kind"].startswith(billing.FREE_KINDS):
            billing.gate(ctx.side, job["tenant_id"])                        # where a job starts; check_cap asks again before each paid call
        n, summary, problems = fn(ctx)
        c.commit()
        c.execute("update job set state='done', finished_at=now(), n=%s, summary=%s, problems=%s where id=%s",
                  (n, (summary or "")[:1000], json.dumps([str(p)[:200] for p in (problems or [])][:40]), job["id"]))
    except Later as e:
        c.rollback(); state = "queued"
        waits = int((job["args"] or {}).get("_waits", 0)) + 1
        if waits > 24:
            state = "failed"
            c.execute("update job set state='failed', finished_at=now(), error=%s where id=%s", ("gave up waiting: " + str(e)[:300], job["id"]))
        else:
            c.execute("update job set state='queued', attempts=attempts-1, run_after=now() + make_interval(mins => %s), summary=%s, args = args || %s::jsonb where id=%s",
                      (e.minutes, ("waiting: " + str(e))[:400], json.dumps({"_waits": waits}), job["id"]))
    except billing.Stopped as e:
        c.rollback(); state = "stopped"
        c.execute("update job set state='failed', finished_at=now(), error=%s where id=%s", (str(e)[:500], job["id"]))
    except Refuse as e:
        c.rollback(); state = "failed"
        c.execute("update job set state='failed', finished_at=now(), error=%s where id=%s", (str(e)[:500], job["id"]))
    except Exception as e:
        c.rollback()
        err = db.scrub("%s: %s" % (type(e).__name__, str(e)))[:400] + " | " + db.scrub(traceback.format_exc().strip().splitlines()[-3].strip())[:160]
        if job["attempts"] >= job["max_attempts"]:
            state = "failed"
            c.execute("update job set state='failed', finished_at=now(), error=%s where id=%s", (err, job["id"]))
        else:
            state = "queued"
            c.execute("update job set state='queued', run_after=now() + make_interval(mins => %s), error=%s where id=%s",
                      (BACKOFF_MIN[min(job["attempts"], len(BACKOFF_MIN)) - 1], err, job["id"]))
    finally:
        stop.set()
        c.commit()
    if state == "failed":
        tell_operator(c, job["id"])
    return "failed" if state == "stopped" else state


def work():
    load_handlers()
    c = db.connect()
    queued, reaped, ran, t0 = tick(c), reap(c), 0, time.time()
    while time.time() - t0 < LIFETIME_S:
        job = claim(c)
        if not job:
            break
        st = run_job(c, job); ran += 1
        print("%s job %d %s -> %s" % (dt.datetime.now().isoformat(timespec="seconds"), job["id"], job["kind"], st), flush=True)
    if queued or reaped or ran:
        print("%s WORK SUMMARY: %d queued from schedules, %d taken back from a dead worker, %d run" % (dt.datetime.now().isoformat(timespec="seconds"), queued, reaped, ran), flush=True)


def tenant_id(c, slug):
    r = c.execute("select id from tenant where slug=%s", (slug,)).fetchone()
    if not r:
        sys.exit("no company with that short name")
    return r[0]


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "work":
        return work()
    load_handlers()
    c = db.connect()
    if a[0] == "kinds":
        print("\n".join(sorted(HANDLERS)))
    elif a[0] == "run-system":
        a = ["run", None, a[1]] + a[2:]
    if a[0] in ("queue", "run"):
        if a[2] not in HANDLERS:
            sys.exit("no such kind; see: jobs.py kinds")
        jid = enqueue(c, tenant_id(c, a[1]) if a[1] else None, a[2], json.loads(a[3]) if len(a) > 3 else {}, max_attempts=1 if a[0] == "run" else 3); c.commit()
        if a[0] == "queue":
            print("queued as job", jid); return
        r = c.execute("update job set state='running', attempts=1, started_at=now(), heartbeat_at=now() where id=%s returning id, tenant_id, kind, args, attempts, max_attempts", (jid,)).fetchone(); c.commit()
        st = run_job(c, dict(zip(("id", "tenant_id", "kind", "args", "attempts", "max_attempts"), r)))
        j = c.execute("select summary, error, problems, (select coalesce(sum(usd),0) from spend where job_id=%s) from job where id=%s", (jid, jid)).fetchone()
        print("%s job %d %s: %s | spent $%.3f%s" % (st.upper(), jid, a[2], j[0] or j[1], j[3], ("\n  " + "\n  ".join(map(str, j[2][:12]))) if j[2] else ""))
    elif a[0] == "chain":
        s = c.execute("select id from job_schedule where tenant_id=%s and name=%s", (tenant_id(c, a[1]), a[2])).fetchone() or sys.exit("no such schedule")
        print("queued", queue_schedule(c, s[0]), "steps"); c.commit()
    elif a[0] == "schedules":
        t = tenant_id(c, a[1])
        for name, steps, hours, wd, on, note in STANDARD:
            c.execute("""insert into job_schedule (tenant_id, name, steps, at_hours, weekday, enabled, note) values (%s,%s,%s,%s,%s,%s,%s)
                         on conflict (tenant_id, name) do update set steps=excluded.steps, at_hours=excluded.at_hours, weekday=excluded.weekday, note=excluded.note""",
                      (t, name, json.dumps([k if isinstance(k, dict) else {"kind": k} for k in steps]), hours, wd, on, note))
        c.commit()
        print([(r[0], r[1]) for r in c.execute("select name, enabled from job_schedule where tenant_id=%s order by name", (t,))])
    elif a[0] == "status":
        print("jobs:", dict(c.execute("select state, count(*) from job group by 1").fetchall()))
        for r in c.execute("select id, kind, state, attempts, coalesce(nullif(error,''), summary), finished_at from job order by id desc limit 15"):
            print("  %5d %-24s %-8s x%d %s" % (r[0], r[1], r[2], r[3], (r[4] or "")[:110]))
        for r in c.execute("select name, at_hours, weekday, enabled, last_queued from job_schedule order by name"):
            print("  schedule %-16s hours %s weekday %s enabled %s last %s" % r)
        print("spend this month by step:", [(s, float(u)) for s, u in c.execute("select step, round(sum(usd),2) from cost_line where at >= date_trunc('month', now()) group by 1 order by 2 desc limit 12")])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    import jobs                 # run as the module the step files import, so there is one set of handlers and exceptions
    jobs.main()
