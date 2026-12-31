#!/usr/bin/env python3
"""test_freecheck.py -- the free check's limits. Nothing is read from any website and nothing is spent: the scanner
and the paid steps are stood in for. Everything made here lives in one transaction that is rolled back."""
import json, sys, pathlib, types, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, jobs, billing
_w = db.connect(); WORDING = _w.execute("select version from consent_wording where form='signup' and current").fetchone()[0]; _w.close()   # the form's current wording, whatever its version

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
                                                             "accept": True, "wording": WORDING, "site_answers": True, "network": "t-" + email}),)).fetchone()[0]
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
                                                              "accept": True, "wording": WORDING, "site_answers": True, "network": "t-paid"}),)).fetchone()[0]["person"]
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

    print("what the person sees")
    import uuid

    def as_user(uid):
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(uid), "role": "authenticated"}),))

    def nobody():
        c.execute("select set_config('request.jwt.claims', '', true)")
    u7 = uuid.uuid4(); E7 = "vic@seventh-fittings.test"
    c.execute("insert into auth.users (id, instance_id, aud, role, email, email_confirmed_at) values (%s, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', %s, now())", (u7, E7))
    p7 = person(E7, "seventh-fittings.test", "Seventh Fittings")
    check("before the person signs in, nothing exists for them and nothing is queued", c.execute("select tenant_id from signup_person where id=%s", (p7,)).fetchone()[0] is None)
    as_user(u7); d = c.execute("select free_check_mine()").fetchone()[0]; nobody()
    t7 = c.execute("select tenant_id from signup_person where id=%s", (p7,)).fetchone()[0]
    check("signing in is what starts the check: the company is made and its stages queued", d and d["state"] == "queued" and t7 and len(d["stages"]) == 7 and all(s_["state"] == "waiting" for s_ in d["stages"]) and d["results"] is None and c.execute("select count(*) from job where tenant_id=%s", (t7,)).fetchone()[0] == 7, d)
    check("the stages are sent as a name, a state and whether it is late, stopped or missing, and nothing about cost", all(set(s_) == {"key", "label", "state", "slow", "stalled", "missing", "told"} for s_ in d["stages"]) and "cost" not in json.dumps(d), d["stages"][:1])
    as_user(u7); c.execute("select free_check_mine()"); nobody()
    check("looking again starts nothing more, and a second look within the half hour is one visit", c.execute("select count(*) from job where tenant_id=%s", (t7,)).fetchone()[0] == 7 and c.execute("select visits from free_check where tenant_id=%s", (t7,)).fetchone()[0] == 1)
    org = c.execute("select id from entity where tenant_id=%s", (t7,)).fetchone()[0]
    doc = c.execute("insert into document (tenant_id, kind, url, title, content_hash, body, fetched_at) values (%s,'page','https://seventh-fittings.test/a/','Page A','h','body',now()) returning id", (t7,)).fetchone()[0]
    prods = [c.execute("insert into entity (tenant_id, kind, relation, name, slug, status) values (%s,'product','own',%s,%s,'active') returning id", (t7, "Fitting %d" % i, "fitting-%d" % i)).fetchone()[0] for i in range(6)]
    for i in range(40):
        f = c.execute("insert into fact (tenant_id, entity_id, statement, attribute, value_num, status, check_result, checked_at) values (%s,%s,%s,%s,%s,'draft',%s,%s) returning id",
                      (t7, prods[i % 6], "SECRETFACT-%02d weighs %d kg" % (i, i), "product_weight" if i % 2 else "feature", i if i % 2 else None, "ok" if i < 25 else ("not_stated" if i >= 37 else None), dt.datetime.now() if (i < 25 or i >= 37) else None)).fetchone()[0]
        c.execute("insert into fact_source (tenant_id, fact_id, document_id, quote) values (%s,%s,%s,%s)", (t7, f, doc, "SECRETQUOTE-%02d" % i))
    fa = [r[0] for r in c.execute("select id from fact where tenant_id=%s order by statement limit 10", (t7,)).fetchall()]
    for i in range(5):
        c.execute("insert into fact_conflict (tenant_id, fact_a, fact_b, note) values (%s,%s,%s,%s)", (t7, fa[i], fa[i + 5], "SECRETCONFLICT-%d" % i))
    for i in range(7):
        sid = c.execute("insert into external_source (tenant_id, domain, ai_citations, search_hits, links) values (%s,%s,%s,%s,0) returning id", (t7, "secretsite%d.test" % i, i, i)).fetchone()[0]
        pg = c.execute("insert into external_page (tenant_id, source_id, url, title) values (%s,%s,%s,'t') returning id", (t7, sid, "https://secretsite%d.test/p" % i)).fetchone()[0]
        c.execute("insert into external_conflict (tenant_id, page_id, fact_id, their_statement, their_quote, note) values (%s,%s,%s,%s,'q',%s)", (t7, pg, fa[i], "SECRETTHEIRS-%d" % i, "SECRETOUTSIDE-%d" % i))
    for i in range(12):
        c.execute("insert into thread (tenant_id, url, title, host, label, score, listed) values (%s,%s,%s,'forum.test','problem_question',%s,true)", (t7, "https://forum.test/t/%d" % i, "SECRETTHREAD-%02d" % i, i))
    for i in range(9):
        c.execute("insert into pain_point (tenant_id, slug, name, description, status) values (%s,%s,%s,'d','active')", (t7, "pp-%d" % i, "SECRETPAIN-%d" % i))
    c.execute("update free_check set first_results_at=now(), state='done' where tenant_id=%s", (t7,))
    as_user(u7); d = c.execute("select free_check_mine()").fetchone()[0]
    mine = c.execute("select (select count(*) from fact where tenant_id=%s), (select count(*) from thread where tenant_id=%s), (select count(*) from tenant where id=%s)", (t7, t7, t7)).fetchone()
    nobody(); res, raw = d["results"], json.dumps(d)
    want = {"facts_checked": 25, "facts_unchecked": 12, "contradictions_inside": 5, "contradictions_outside": 7, "outside_sources": 7, "conversations": 12, "pain_points": 9}
    check("each kind carries its true count", {k: res[k]["count"] for k in want} == want, {k: res[k]["count"] for k in res})
    check("and three rows, no more, whatever the count", all(len(res[k]["rows"]) == 3 for k in want), {k: len(res[k]["rows"]) for k in res})
    import re as _re
    seen = {k: len(set(_re.findall(k + r"-\d+", raw))) for k in ("SECRETFACT", "SECRETCONFLICT", "SECRETOUTSIDE", "SECRETTHREAD", "SECRETPAIN", "secretsite\d")}
    check("the whole answer holds no hidden row: at most three of each kind appear anywhere in it", seen["SECRETCONFLICT"] == 3 and seen["SECRETOUTSIDE"] == 3 and seen["SECRETTHREAD"] == 3 and seen["SECRETPAIN"] == 3 and seen["SECRETFACT"] <= 6 + 6 + 6, seen)
    check("a fact whose second reading failed is shown in neither list", not any("SECRETFACT-%02d" % i in raw for i in (37, 38, 39)))
    check("the best, not the first: the three conversations shown are the three most relevant", [r_["title"] for r_ in res["conversations"]["rows"]] == ["SECRETTHREAD-11", "SECRETTHREAD-10", "SECRETTHREAD-09"], res["conversations"]["rows"])
    check("the facts shown are from different products, figures first", len({r_["about"] for r_ in res["facts_checked"]["rows"]}) == 3 and all("kg" in r_["statement"] for r_ in res["facts_checked"]["rows"]), res["facts_checked"]["rows"])
    real.execute("savepoint rls"); as_user(u7); real.execute("set local role authenticated")
    direct = real.execute("select (select count(*) from fact), (select count(*) from thread), (select count(*) from document), (select count(*) from tenant), (select count(*) from pain_point)").fetchone()
    real.execute("rollback to rls"); nobody()
    check("asked for directly, the company's tables give this person nothing at all", direct == (0, 0, 0, 0, 0), direct)
    c.execute("update free_check set limits = limits || '{\"rows\": 500}'::jsonb where tenant_id=%s", (t7,))
    as_user(u7); d2 = c.execute("select free_check_mine()").fetchone()[0]; nobody()
    check("no setting can make it send more than ten rows of a kind", max(len(v["rows"]) for v in d2["results"].values()) == 10)
    c.execute("update free_check set limits = limits || '{\"rows\": 3}'::jsonb where tenant_id=%s", (t7,))
    u8 = uuid.uuid4(); c.execute("insert into auth.users (id, instance_id, aud, role, email, email_confirmed_at) values (%s, '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', 'stranger@elsewhere.test', now())", (u8,))
    as_user(u8); d3 = c.execute("select free_check_mine()").fetchone()[0]; nobody()
    check("a signed-in stranger gets nothing", d3 is None)

    print("the two emails")
    import signup, types as _t
    out = []; ok = lambda m: out.append(m) or _t.SimpleNamespace(status_code=202)
    check("with the switch off, nothing is sent", "switched off" in signup.notify(c, t7, "first", ok) and not out)
    c.execute("update signup_settings set free_emails=true, from_email='hello@verocontext.com', from_name='VeroContext', reply_to='hello@verocontext.com'")
    c.execute("update signup_person set email='vic@seventh-fittings.com' where id=%s", (p7,))
    check("with no approved wording, nothing is sent", "not been approved" in signup.notify(c, t7, "first", ok) and not out)
    c.execute("update signup_person set email=%s where id=%s", (E7, p7))
    c.execute("insert into email_copy (step, version, subject, body, approved_at, approved_by) values ('results_first', 99, 'Your first results are ready', 'The first results are ready.', now(), 'test'), ('results_done', 99, 'Your free check is finished', 'It is finished.', now(), 'test')")
    check("a test address is never handed to the mail service", "test address" in signup.notify(c, t7, "first", ok) and not out)
    c.execute("update signup_person set email='vic@seventh-fittings.com' where id=%s", (p7,))
    r1, r2, r3 = signup.notify(c, t7, "first", ok), signup.notify(c, t7, "first", ok), signup.notify(c, t7, "done", ok)
    check("switched on, approved, to a real-looking address: one email for first results, one when done, and never a second of either", (r1, r3) == ("email sent", "email sent") and "already sent" in r2 and len(out) == 2, (r1, r2, r3))
    check("it is a service message: it says why they got it, links to the app and carries no unsubscribe link", "asked for a free check" in out[0]["content"][0]["value"] and "app.verocontext.com" in out[0]["content"][0]["value"] and "nsubscribe" not in json.dumps(out[0]))
    c.execute("update signup_person set email=%s where id=%s", (E7, p7))

    print("subscribing")
    as_user(u7)
    try:
        c.execute("savepoint s1"); c.execute("update signup_settings set signup_paid_open=false"); c.execute("select free_check_subscribe()"); shut = False
    except Exception as e:
        shut = "not open yet" in str(e)
    c.execute("rollback to s1")
    check("with paid sign-up closed, the subscribe button gets no ticket", shut)
    op = c.execute("select free_check_subscribe()").fetchone()[0]; nobody()
    tk = c.execute("select signup_checkout_ticket(%s)", (op,)).fetchone()[0]
    check("open, it gets a ticket to pay with, for the person and not yet for a company", tk["person"] == str(p7) and tk["has_company"] is False and tk["free_check"] is True, tk)
    c.execute("select signup_checkout_save(%s, 'cus_free7', 'cs_free7', 'https://checkout.stripe.com/x', now() + interval '1 day')", (op,))
    c.execute("insert into search_query (tenant_id, route, q, active, meta) values (%s,'pain','held search one',false,'{\"held\": \"free_check\"}'), (%s,'pain','kept search',true,'{}')", (t7, t7))
    c.execute("insert into setup_step (tenant_id, step, state, proposal, on_word_of) values (%s,'profile','unreviewed','{}','x'), (%s,'pain_points','unreviewed','{}','x'), (%s,'searches','unreviewed','{}','x')", (t7, t7, t7))
    sub = lambda st: json.dumps({"id": "sub_free7", "customer": "cus_free7", "status": st, "livemode": False, "metadata": {"vc_signup": str(p7)},
                                 "items": {"data": [{"id": "si_1", "quantity": 1, "price": {"id": "price_x", "lookup_key": "vc_company_monthly"}, "current_period_end": 1900000000}]}})
    r0 = c.execute("select signup_paid('evt_f0', 'customer.subscription.created', %s)", (sub("incomplete"),)).fetchone()[0]
    check("before the payment succeeds nothing changes: it is still a free check", r0 == {"result": "not paid yet"} and c.execute("select is_free_check(%s)", (t7,)).fetchone()[0], r0)
    docs_before = c.execute("select count(*), max(fetched_at) from document where tenant_id=%s", (t7,)).fetchone()
    r1 = c.execute("select signup_paid('evt_f1', 'customer.subscription.updated', %s)", (sub("active"),)).fetchone()[0]
    after = c.execute("""select t.billed_to, f.subscribed_at is not null, is_free_check(t.id), (select count(*) from tenant x where x.settings->>'signup' = %s),
                                (select count(*) from search_query where tenant_id=t.id and active), (select array_agg(step || ':' || state order by step) from setup_step where tenant_id=t.id),
                                (select count(*) from job where tenant_id=t.id and kind='truth.rescan' and state='queued'), (select count(*) from job where tenant_id=t.id and kind like 'free.%%' and state='queued'),
                                (select count(*) from invite where tenant_id=t.id and email=%s and is_admin), e.source, e.questions_week
                         from tenant t join free_check f on f.tenant_id=t.id join entitlement e on e.tenant_id=t.id where t.id=%s""", (str(p7), E7, t7)).fetchone()
    check("on payment the free check becomes the account: the same company, now billed to itself, no second one made", r1["became"] is True and r1["made"] is False and r1["tenant"] == str(t7) and after[:4] == ("company", True, False, 1), (r1, after))
    check("the limits become the plan's", after[9] == "subscription" and (after[10] or 0) > 0, after[9:])
    check("what was held back is released: the held searches are on, and the rest of the website is queued to be read", after[4] == 2 and after[6] == 1 and after[7] == 0, after)
    check("the proposals nobody reviewed are offered for review", after[5] == ["pain_points:proposed", "profile:proposed", "searches:accepted"], after[5])
    check("the person is invited as the company's admin, and is not sent a second sign-in link", after[8] == 1 and r1["send_link"] is False, r1)
    r2 = c.execute("select signup_paid('evt_f1', 'customer.subscription.updated', %s)", (sub("active"),)).fetchone()[0]
    r3 = c.execute("select signup_paid('evt_f2', 'invoice.paid', %s)", (sub("active"),)).fetchone()[0]
    check("the same payment event twice, and a second event: still one company and one reading queued", r2["result"] == "duplicate" and not r3["became"] and c.execute("select count(*) from job where tenant_id=%s and kind='truth.rescan'", (t7,)).fetchone()[0] == 1, (r2, r3))
    freecheck.guard(c, {"tenant_id": t7, "kind": "answers.run"})
    check("the jobs a free check refuses are now let through", True)
    c.execute("insert into member (tenant_id, user_id, display_name, email, is_admin, can_answer, can_verify, can_engage, can_approve) values (%s,%s,'Vic',%s,true,true,true,true,true)", (t7, u7, E7))
    real.execute("savepoint rls2"); as_user(u7); real.execute("set local role authenticated")
    full = real.execute("select (select count(*) from fact), (select count(*) from thread), (select count(*) from pain_point)").fetchone()
    real.execute("rollback to rls2"); nobody()
    check("after subscribing the hidden rows appear: as a member the person reads every row", full == (40, 12, 9), full)
    import rescan
    scan2 = {"scanned": "2026-12-31", "pdfs": [], "pages": [{"url": "https://seventh-fittings.test/a/", "title": "Page A", "body": "body"}] + [{"url": "https://seventh-fittings.test/new%d/" % i, "title": "New %d" % i, "body": "A new page %d. " % i * 30} for i in range(3)]}
    c.execute("update document set content_hash=%s where id=%s", (__import__("hashlib").sha256(b"body").hexdigest(), doc))
    res2 = rescan.apply_scan(c, t7, scan2, ["seventh-fittings.test"])
    again = c.execute("select analysed_at is null, changed_at from document where id=%s", (doc,)).fetchone()
    check("no page is read a second time: the reading that follows takes the pages not yet held and leaves the held one alone", res2["new"] == 3 and res2["changed"] == 0 and res2["read"] == [p_["url"] for p_ in scan2["pages"][1:]] and again[1] is None, (res2, again))
finally:
    real.rollback()
left = real.execute("select (select count(*) from free_check where host like '%%-fittings.test'), (select signup_open or signup_paid_open from signup_settings), (select free_pages from signup_settings)").fetchone()
check("nothing made here was kept, and sign-up is closed", left == (0, False, 50), left)
print("TEST SUMMARY: %d of %d passed" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
