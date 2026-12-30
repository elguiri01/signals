#!/usr/bin/env python3
"""test_freecheck.py -- the free check's limits. Nothing is read from any website and nothing is spent: the scanner
and the paid steps are stood in for. Everything made here lives in one transaction that is rolled back."""
import json, sys, pathlib, types
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, jobs, billing

real = db.connect(); results = []


class Held:
    """The test's one connection, handed to code that would commit: here nothing is ever committed."""
    def __init__(self, c): self._c = c
    def execute(self, *a, **k): return self._c.execute(*a, **k)
    def cursor(self, *a, **k): return self._c.cursor(*a, **k)
    def commit(self): pass
    def rollback(self): pass
    autocommit = True


c = Held(real); jobs.side = lambda: c
jobs.load_handlers()
import freecheck, forum
freecheck.tell = lambda m: told.append(m)
told = []


def check(name, ok, detail=""):
    results.append(bool(ok)); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)[:400]) if detail and not ok else ""))


def person(email, site, company="Test Fittings"):
    r = c.execute("select signup_submit(%s)", (json.dumps({"form": "signup", "choice": "free", "email": email, "name": "Pat Example", "company": company, "website": site,
                                                             "accept": True, "wording": "su-1", "site_answers": True, "network": "t-" + email}),)).fetchone()[0]
    assert r.get("ok"), r
    return r["person"]


def job(tid, kind, args=None):
    jid = c.execute("insert into job (tenant_id, kind, args, state) values (%s,%s,%s,'running') returning id", (tid, kind, json.dumps(args or {}))).fetchone()[0]
    return {"id": jid, "tenant_id": tid, "kind": kind, "args": args or {}, "attempts": 1, "max_attempts": 2}


def stage(tid, key):
    j = job(tid, "free." + key)
    return jobs.HANDLERS["free." + key](jobs.Ctx(c, j))


def st(tid, key):
    return next(s for s in c.execute("select stages from free_check where tenant_id=%s", (tid,)).fetchone()[0] if s["key"] == key)


try:
    c.execute("update signup_settings set terms_version='t-test', privacy_version='p-test', signup_open=true, signup_paid_open=true, free_checks_day=2, free_pages=5, free_searches=3")
    print("making a check")
    p1 = person("pat@first-fittings.test", "https://www.first-fittings.test/")
    r = c.execute("select free_check_create(%s)", (p1,)).fetchone()[0]; t1 = r.get("tenant")
    row = c.execute("select t.billed_to, t.own_domain, e.source, e.questions_week, e.deep_lines, e.cost_ceiling_usd, f.limits, f.state from tenant t join entitlement e on e.tenant_id=t.id join free_check f on f.tenant_id=t.id where t.id=%s", (t1,)).fetchone()
    check("a free check is an ordinary company, billed to nobody, with its limits in the entitlements record", r["ok"] and row[:5] == ("nobody", "first-fittings.test", "free_check", 0, 0) and float(row[5]) == 10, (r, row))
    check("the limits are copied when the check is made", row[6]["pages"] == 5 and row[6]["searches"] == 3 and row[6]["rows"] == 3 and row[6]["keep_days"] == 60, row[6])
    kinds = [k for k, in c.execute("select kind from job where tenant_id=%s order by id", (t1,)).fetchall()]
    check("seven stages are queued as one chain, and nothing else", kinds == ["free." + k for k in ("scan", "facts", "check", "setup", "forums", "outside", "finish")], kinds)
    check("the person is not made a member: nothing of the company is readable by them through the app's own tables", not c.execute("select 1 from member where tenant_id=%s", (t1,)).fetchone() and not c.execute("select 1 from invite where tenant_id=%s", (t1,)).fetchone())
    again = c.execute("select free_check_create(%s)", (p1,)).fetchone()[0]
    check("asking again for the same person starts nothing new", again["why"] == "already_started" and again["tenant"] == t1 and c.execute("select count(*) from job where tenant_id=%s", (t1,)).fetchone()[0] == 7, again)
    p2 = person("sam@first-fittings.test", "first-fittings.test/about", "First Fittings Again")
    r2 = c.execute("select free_check_create(%s)", (p2,)).fetchone()[0]
    check("a second check for the same website is refused", r2 == {"ok": False, "why": "already_checked", "host": "first-fittings.test"} and not c.execute("select tenant_id from signup_person where id=%s", (p2,)).fetchone()[0], r2)
    c.execute("update tenant set own_domain='harrow-pike.test' where slug='vc-test-engineers'")
    p3 = person("kim@harrow-pike.test", "harrow-pike.test")
    r3 = c.execute("select free_check_create(%s)", (p3,)).fetchone()[0]
    check("a website that is already a customer's is refused", r3["why"] == "already_customer", r3)
    p4 = person("lee@second-fittings.test", "second-fittings.test"); p5 = person("ana@third-fittings.test", "third-fittings.test")
    r4 = c.execute("select free_check_create(%s)", (p4,)).fetchone()[0]; r5 = c.execute("select free_check_create(%s)", (p5,)).fetchone()[0]
    late = c.execute("select (start_after at time zone 'utc')::date - (now() at time zone 'utc')::date, (select min(run_after) > now() + interval '1 minute' from job where tenant_id=%s) from free_check where tenant_id=%s", (r5["tenant"], r5["tenant"])).fetchone()
    check("past the day's limit the next check is queued for the first day with room, and told when", r4["queued"] is False and r5["queued"] is True and late == (1, True), (r4, r5, late))
    pp = c.execute("select signup_submit(%s)", (json.dumps({"form": "signup", "choice": "paid", "email": "paid@elsewhere.test", "name": "Pat Example", "company": "Paid Co", "website": "paid-co.test",
                                                              "accept": True, "wording": "su-1", "site_answers": True, "network": "t-paid"}),)).fetchone()[0]["person"]
    check("a person who chose the paid plan cannot be given a free check", c.execute("select free_check_create(%s)", (pp,)).fetchone()[0]["why"] == "not_a_free_signup")

    print("nothing else runs")
    for kind in ("answers.run", "answers.questions", "planner.plan", "context.build", "tracker.search", "truth.rescan"):
        try:
            freecheck.guard(c, {"tenant_id": t1, "kind": kind}); ok = False
        except jobs.Refuse as e:
            ok = "free check" in str(e)
        check("a %s job for a free check is refused before it starts" % kind, ok)
    lis = c.execute("select id from tenant where slug='vc-test-dryers'").fetchone()[0]
    freecheck.guard(c, {"tenant_id": lis, "kind": "answers.run"}); freecheck.guard(c, {"tenant_id": t1, "kind": "free.scan"}); freecheck.guard(c, {"tenant_id": None, "kind": "system.costs"})
    check("its own stages, another company's jobs and the system's jobs are let through", True)
    c.execute("insert into job_schedule (tenant_id, name, steps, at_hours, enabled) select %s, 'stray', steps, at_hours, true from job_schedule limit 1", (t1,))
    before = c.execute("select count(*) from job where tenant_id=%s", (t1,)).fetchone()[0]
    c.execute("update job_schedule set last_queued=null, at_hours=array[extract(hour from now() at time zone 'utc')::int], weekday=null where tenant_id=%s", (t1,))
    jobs.tick(c)
    check("a schedule that somehow belongs to a free check queues nothing", c.execute("select count(*) from job where tenant_id=%s", (t1,)).fetchone()[0] == before)

    print("the page limit")
    import subprocess

    def fake_scan(argv, **k):
        out = pathlib.Path(argv[4]); asked.append(argv)
        out.write_text(json.dumps({"site": "x", "scanned": "2026-12-30", "pdfs": [], "problems": [],
                                   "pages": [{"kind": "page", "title": "Page %d" % i, "url": "https://first-fittings.test/p%d/" % i, "category": "all", "body": ("Page %d states a fact. " % i) * 20} for i in range(40)]}))
        return types.SimpleNamespace(returncode=0, stdout="SCAN SUMMARY: 40 pages", stderr="")
    asked, keep = [], subprocess.run
    freecheck.subprocess.run = fake_scan
    n, summary, _ = stage(t1, "scan")
    freecheck.subprocess.run = keep
    held = c.execute("select count(*) from document where tenant_id=%s", (t1,)).fetchone()[0]
    check("the scanner is asked for no more than the limit", asked and asked[0][asked[0].index("--max") + 1] == "5" and "--pick" in asked[0], asked[:1])
    check("and when it returns more, no more than the limit is kept", held == 5 and n == 5, (held, summary))
    check("the stage shows as done to anyone watching", st(t1, "scan")["state"] == "done" and c.execute("select state from free_check where tenant_id=%s", (t1,)).fetchone()[0] == "running", st(t1, "scan"))
    n2, s2, _ = stage(t1, "scan")
    check("the website is read once: a second run of the stage reads nothing", n2 == 5 and "already held" in s2 and len(asked) == 1, s2)

    print("the cost stop")
    c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (%s,'free.facts','anthropic','stand-in',1,9.20)", (t1,))
    ran = []
    freecheck.run = lambda ctx, argv, timeout=3600: ran.append(str(argv[1])) or "SUMMARY"
    freecheck.day_cap = lambda ctx, about_to=0.0: None
    c.execute("insert into fact (tenant_id, entity_id, statement, attribute, status) select %s, e.id, 'Fact ' || g, 'other', 'draft' from entity e, generate_series(1, 2000) g where e.tenant_id=%s limit 2000", (t1, t1))
    stage(t1, "check")
    lim_arg = [a for a in ran if a.isdigit()] if False else None
    check("under the stop, the stage in hand runs to its end", st(t1, "check")["state"] == "done" and not told, st(t1, "check"))
    c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (%s,'free.check','anthropic','stand-in',1,1.10)", (t1,))
    n, summary, _ = stage(t1, "setup")
    fc = c.execute("select state, stop_reason from free_check where tenant_id=%s", (t1,)).fetchone()
    check("at the stop, the next stage is not started", n == 0 and "cost stop" in summary and st(t1, "setup")["state"] == "skipped", (summary, st(t1, "setup")))
    check("the check is marked stopped with the reason, and the operator is told once", fc[0] == "stopped" and "10.00" in fc[1] and len(told) == 1 and "cost stop" in told[0], (fc, told))
    stage(t1, "forums"); stage(t1, "outside")
    check("no later stage starts either, and the operator is not told again", st(t1, "forums")["state"] == "skipped" and st(t1, "outside")["state"] == "skipped" and len(told) == 1, told)
    n, summary, _ = stage(t1, "finish")
    fin = c.execute("select state, counts, keep_until::date - now()::date, operator_told_at is not null from free_check where tenant_id=%s", (t1,)).fetchone()
    check("it still finishes: what it has is counted and shown, and kept for the stated days", fin[0] == "stopped" and fin[1]["pages"] == 5 and fin[1]["facts"] == 2000 and fin[1]["facts_not_checked"] == 2000 and fin[2] == 60 and fin[3], fin)
    check("the operator is told it finished, with the counts and the cost", len(told) == 2 and "2000 facts" in told[1] and "$10.30" in told[1], told[-1:])
    c.execute("update entitlement set cost_ceiling_usd=1 where tenant_id=%s", (lis,))
    c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (%s,'answers.run','openrouter','stand-in',1,50)", (lis,))
    stand = billing.gate(c, lis)
    check("a paying company past its cost ceiling is not stopped", stand["runs"] is True and stand["cost_level"] == "over", stand)

    print("how much checking is started")
    p6 = person("jo@fourth-fittings.test", "fourth-fittings.test"); t6 = c.execute("select free_check_create(%s)", (p6,)).fetchone()[0]["tenant"]
    c.execute("insert into fact (tenant_id, entity_id, statement, attribute, status) select %s, e.id, 'Fact ' || g, 'other', 'draft' from entity e, generate_series(1, 9000) g where e.tenant_id=%s", (t6, t6))
    del ran[:]; calls = []
    freecheck.run = lambda ctx, argv, timeout=3600: calls.append([str(a) for a in argv]) or "SUMMARY"
    _, _, probs = stage(t6, "check")
    v = next(a for a in calls if a[0].endswith("verify_facts.py"))
    check("no more facts are sent for checking than fit under the stop, and the rest are said to be unchecked", int(v[v.index("--limit") + 1]) == 4375 and any("left unchecked" in p for p in probs), (v, probs))

    print("the searches")
    c.execute("update tracker_state set config = config || %s::jsonb where tenant_id=%s", (json.dumps({"community_patterns": ["forum"], "care_terms": "fitting"}), t6))
    for i in range(12):
        c.execute("insert into search_query (tenant_id, route, q, meta) values (%s,'pain',%s,%s)", (t6, "search number %d" % i, json.dumps({"theme": "t%d" % (i % 4)})))
    seen = {}
    jobs.HANDLERS["tracker.search"] = lambda ctx: seen.update(search=dict(ctx.args)) or (0, "stand-in", [])
    jobs.HANDLERS["tracker.read"] = lambda ctx: (0, "stand-in", [])
    jobs.HANDLERS["tracker.label"] = lambda ctx: (0, "stand-in", [])
    jobs.HANDLERS["onboard.places"] = lambda ctx: (0, "stand-in", [])
    stage(t6, "forums")
    check("the search pass is asked for the capped number, on the one route", seen["search"] == {"routes": ["pain"], "limit": 3}, seen)
    for i in range(3):
        c.execute("insert into search_run (tenant_id, route, query, run_date, ok) values (%s,'pain',%s,current_date,true)", (t6, "search number %d" % i))
    stage(t6, "forums")
    check("run again after its searches were made, it posts none", seen["search"] == {"routes": ["none"]}, seen)
finally:
    real.rollback()
left = real.execute("select (select count(*) from free_check where host like '%%-fittings.test'), (select signup_open or signup_paid_open from signup_settings), (select free_pages from signup_settings)").fetchone()
check("nothing made here was kept, and sign-up is closed", left == (0, False, 50), left)
print("TEST SUMMARY: %d of %d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
