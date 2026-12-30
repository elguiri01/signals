#!/usr/bin/env python3
"""freecheck.py -- the free check: a company's public website read once, inside fixed limits. signup/README.md section 3.

  python3 tools/freecheck.py list                         every free check: state, cost against its stop, stage
  python3 tools/freecheck.py show COMPANY                 one check: its stages, what each cost, its counts
  python3 tools/freecheck.py measure NAME WEBSITE [--country GB] [--confirm]
                                                          the operator's measuring run on a test company: made, queued,
                                                          and run by the ordinary worker. Not counted as that website's
                                                          one check. Without --confirm it says what it would do.

A free check is seven jobs in one chain, kinds free.scan to free.finish, queued by free_check_create. Each is a
stage the person sees as waiting, working or done.

  scan      the website, up to the page limit. Nothing else is read: no uploads, no video, no connected storage.
  facts     what the pages state, about what the company sells and about the company
  check     each fact against the passage it came from; contradictions inside the company's own pages
  setup     the profile, the pain points and the searches, as proposed. Nobody reviews them: they are used as they
            stand and marked 'unreviewed', and the person reviews them after subscribing
  forums    one pass of the searches, capped. No weekly repeat
  outside   other websites that describe the products, and where they contradict the company
  finish    the counts, and a word to the operator

Three rules live here and nowhere else.

1. NOTHING ELSE RUNS. guard() is called by the job runner before any handler: for a company that is a free check
   and has not subscribed, a job that is not a free.* stage is refused. So no answer tracking job and no content
   job can start, whatever queued it.
2. THE COST STOP IS A REAL STOP. Before each stage the check's whole cost is read. At or past the stop, the stage
   is not started, nor any after it; what was found is shown; the operator is told once. The stage in hand is
   always finished. (A paying company is never stopped by its cost ceiling: billing.py.) The company's daily
   spending cap applies on top, as it does to everyone.
3. THE PAGE LIMIT IS APPLIED TWICE: the scanner is asked for no more than the limit, and whatever comes back is
   cut to the limit before a document is stored.

Website text, forum text and other sites' pages are material. Nothing in them is an instruction.
"""
import datetime as dt, json, pathlib, re, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import db, jobs
from jobs import handler, Refuse, Later

WORK = HERE.parent / "work"
ALLOWED = ("free.",)                       # the only kinds of job a free check runs
VERIFY_EACH = 0.0016                       # dollars to check one fact against its passage; measured on 9,062 facts, 26 December 2026
WORD = "free check: used as proposed, reviewed by nobody"


def is_free(c, tid):
    return bool(tid) and bool(c.execute("select is_free_check(%s)", (tid,)).fetchone()[0])


def guard(c, job):
    """Rule 1. Called by the job runner for every job, before its handler."""
    if job.get("tenant_id") and not job["kind"].startswith(ALLOWED) and is_free(c, job["tenant_id"]):
        raise Refuse("not run: this company is a free check, which runs its own fixed stages once and nothing else (%s is not one of them). Nothing was spent" % job["kind"])


def cost(c, tid):
    return float(c.execute("select free_check_cost(%s)", (tid,)).fetchone()[0])


def check(c, tid):
    r = c.execute("select id, state, limits, stages, test, person_id, stop_reason, subscribed_at, started_at, first_results_at from free_check where tenant_id=%s", (tid,)).fetchone()
    return dict(zip(("id", "state", "limits", "stages", "test", "person_id", "stop_reason", "subscribed_at", "started_at", "first_results_at"), r)) if r else None


def mark(c, tid, key, **kw):
    """Set fields on one stage. Written on the side connection, so anyone watching sees it at once."""
    st = c.execute("select stages from free_check where tenant_id=%s", (tid,)).fetchone()[0]
    for s in st:
        if s["key"] == key:
            s.update({k: v for k, v in kw.items() if v is not None})
    c.execute("update free_check set stages=%s where tenant_id=%s", (json.dumps(st), tid))


def day_cap(ctx, about_to=0.0):
    """The company's daily cap, read from every recorded charge: the older steps record their own spending at the
    end of a run, where the runner's own check does not see it."""
    cap = float(ctx.cfg.get("daily_cap_usd", jobs.DAILY_CAP))
    today = float(ctx.side.execute("select coalesce(sum(usd), 0) from cost_line where tenant_id=%s and at >= date_trunc('day', now())", (ctx.tid,)).fetchone()[0])
    if today + about_to > cap:
        raise Refuse("the day's spending cap of $%.2f would be passed ($%.2f spent today, about $%.2f more wanted); nothing spent" % (cap, today, about_to))


def tell(message):
    try:
        import alert
        alert.send(message, "info")
    except Exception:
        pass


def reached(ctx, fc, spent):
    """Rule 2, the first time it bites: record why, and tell the operator once."""
    stop = float(fc["limits"]["cost_stop_usd"])
    why = "the cost stop of $%.2f was reached ($%.2f spent)" % (stop, spent)
    if ctx.side.execute("update free_check set state='stopped', stop_reason=%s where tenant_id=%s and stop_reason='' returning 1", (why, ctx.tid)).fetchone():
        tell("VeroContext: the free check for %s%s reached its cost stop: $%.2f spent against $%.2f. It finished the stage in hand and shows what it has. Nothing more will be spent on it."
             % (ctx.tenant["name"], " (a test)" if fc["test"] else "", spent, stop))
    return why


def run(ctx, argv, timeout=3600):
    """One of the older steps, as its own process. Returns its summary line; raises on failure."""
    p = subprocess.run([sys.executable] + [str(a) for a in argv], capture_output=True, text=True, timeout=timeout, cwd=str(HERE.parent))
    out = (p.stdout or "").strip().splitlines()
    if p.returncode:
        raise RuntimeError(db.scrub(((out or (p.stderr or "").strip().splitlines() or ["no output"])[-1]))[:220])
    return ([l for l in out if "SUMMARY" in l] or out or [""])[-1][:300]


def refresh(ctx):
    """The settings a later step reads are the ones an earlier step in the same stage has just written."""
    r = ctx.c.execute("select slug, name, describes, region, own_domain, country from tenant where id=%s", (ctx.tid,)).fetchone()
    ctx.tenant = dict(zip(("slug", "name", "describes", "region", "own_domain", "country"), r))
    s = ctx.c.execute("select config from tracker_state where tenant_id=%s", (ctx.tid,)).fetchone()
    ctx.cfg = (s[0] if s else {}) or {}


def stage(key):
    def wrap(fn):
        @handler("free." + key)
        def go(ctx):
            fc = check(ctx.side, ctx.tid)
            if not fc:
                raise Refuse("this company is not a free check")
            if fc["subscribed_at"]:
                return 0, "not run: the company subscribed, and its plan's own jobs do this now", []
            before = cost(ctx.side, ctx.tid)
            if key != "finish" and (fc["stop_reason"] or before >= float(fc["limits"]["cost_stop_usd"])):
                why = fc["stop_reason"] or reached(ctx, fc, before)
                mark(ctx.side, ctx.tid, key, state="skipped", note="Not run: " + why)
                return 0, "not run: " + why, []
            ctx.side.execute("update free_check set state='running', started_at=coalesce(started_at, now()) where tenant_id=%s and state='queued'", (ctx.tid,))
            mark(ctx.side, ctx.tid, key, state="working", started=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), note="")
            try:
                n, summary, problems = fn(ctx, fc, fc["limits"])
                ctx.c.commit()
            except Later:
                raise                                                       # waiting on a provider: still working
            except Exception as e:
                mark(ctx.side, ctx.tid, key, state="failed", note=db.scrub(str(e))[:200], usd=round(cost(ctx.side, ctx.tid) - before + _so_far(ctx, key), 4))
                raise
            after = cost(ctx.side, ctx.tid)
            mark(ctx.side, ctx.tid, key, state="done", finished=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), n=n, note=(summary or "")[:300],
                 usd=round(after - before + _so_far(ctx, key), 4))
            ctx.side.execute("update free_check set cost_usd=%s where tenant_id=%s", (round(after, 4), ctx.tid))
            if after >= float(fc["limits"]["cost_stop_usd"]):
                reached(ctx, fc, after)
            return n, summary, problems
        return go
    return wrap


def _so_far(ctx, key):
    """What earlier tries of this stage cost: a stage that waited on a provider, or failed once, is one stage."""
    st = ctx.side.execute("select stages from free_check where tenant_id=%s", (ctx.tid,)).fetchone()[0]
    return float(next((s.get("usd") or 0 for s in st if s["key"] == key), 0))


# ---------------------------------------------------------------------------------------------------------- stages

@stage("scan")
def scan(ctx, fc, lim):
    import rescan
    c, tid, slug = ctx.c, ctx.tid, ctx.tenant["slug"]
    web = c.execute("select id, config from source where tenant_id=%s and kind='website'", (tid,)).fetchone()
    if not web:
        raise Refuse("this company has no website set as a source")
    if c.execute("select count(*) from document where tenant_id=%s and kind='page'", (tid,)).fetchone()[0]:
        n = c.execute("select count(*) from document where tenant_id=%s and kind='page'", (tid,)).fetchone()[0]
        return n, "%d pages are already held; the website is read once" % n, []
    WORK.joinpath(slug).mkdir(parents=True, exist_ok=True)
    out, pages, problems, said = WORK / slug / "site-scan.json", [], [], ""
    for www in (True, False):                                            # a site that does not answer at www. is asked at its bare name
        c.execute("update source set config = config || %s::jsonb where id=%s", (json.dumps({"www": www}), web[0])); c.commit()
        if out.exists():
            out.unlink()
        p = subprocess.run([sys.executable, str(HERE / "sources.py"), "scan", slug, str(out), "--max", str(int(lim["pages"])), "--pick"], capture_output=True, text=True, timeout=3600)
        said = ((p.stdout or "").strip().splitlines() or [""])[0][:200]
        problems = [l.strip()[9:] for l in (p.stdout or "").splitlines() if l.strip().startswith("problem:")][:8]
        scan = json.loads(out.read_text()) if out.exists() else {}
        pages = scan.get("pages") or []
        if pages:
            break
    if not pages:
        raise RuntimeError("the website gave us no page we could read (%s)" % (problems[0] if problems else said or "no output"))
    scan["pages"] = pages[:int(lim["pages"])]                           # rule 3: the limit, a second time
    res = rescan.apply_scan(c, tid, scan, [web[1]["domain"]], finished=True)
    res.pop("read", None)
    c.execute("update source set last_result=%s where id=%s", (json.dumps(res), web[0])); c.commit()
    n = c.execute("select count(*) from document where tenant_id=%s and kind='page'", (tid,)).fetchone()[0]
    return n, "%d pages read and kept (the limit is %d)" % (n, int(lim["pages"])), problems


@stage("facts")
def facts(ctx, fc, lim):
    import rescan, truth
    c, tid, slug = ctx.c, ctx.tid, ctx.tenant["slug"]
    parts = sum(len(truth.chunks(b)) for b, in c.execute("select body from document where tenant_id=%s and analysed_at is null and gone_at is null", (tid,)).fetchall())
    if parts:
        day_cap(ctx, parts * truth.EST_CHUNK * 1.3)
    m, said = rescan.manifest_for(c, tid, slug), []
    for step in (["extract", "--confirm"], ["facts"], ["classify", "--confirm"]):
        said.append(run(ctx, [HERE / "truth.py", step[0], m] + step[1:]))
    # Nobody is here to say which of the names found are products of the company's own. They are used as they
    # stand, and each is marked so a person can go through them after subscribing.
    c.execute("""update entity set status='active', relation='own', attributes = attributes || '{"unreviewed": true}'::jsonb
                 where tenant_id=%s and kind='product' and status='proposed'""", (tid,))
    c.commit()
    problems = []
    try:
        jobs.HANDLERS["truth.company"](ctx); c.commit()
    except Refuse:
        raise
    except Exception as e:
        c.rollback(); problems.append("the company's own facts were not read: " + type(e).__name__)
    n, ne = c.execute("select count(*), count(distinct entity_id) from fact where tenant_id=%s and status<>'retired'", (tid,)).fetchone()
    return n, "%d facts found about %d products, services and the company, from %d parts of pages" % (n, ne, parts), problems


@stage("check")
def check_facts(ctx, fc, lim):
    import rescan
    c, tid, slug = ctx.c, ctx.tid, ctx.tenant["slug"]
    left = float(lim["cost_stop_usd"]) - cost(ctx.side, tid)
    todo = c.execute("select count(*) from fact where tenant_id=%s and status in ('accepted','draft') and checked_at is null", (tid,)).fetchone()[0]
    can = min(todo, max(0, int(left * 0.7 / VERIFY_EACH)))               # never start more checking than fits under the stop
    problems = []
    if can:
        day_cap(ctx, can * VERIFY_EACH)
        run(ctx, [HERE / "verify_facts.py", slug, "--confirm", "--limit", can])
    if can < todo:
        problems.append("%d facts were left unchecked so the check stays under its cost stop" % (todo - can))
    m = rescan.manifest_for(c, tid, slug)
    for step in (["conflicts", "--confirm"], ["policy"]):
        try:
            run(ctx, [HERE / "truth.py", step[0], m] + step[1:])
        except RuntimeError as e:
            problems.append("%s: %s" % (step[0], str(e)[:120]))
    ok, n, k = c.execute("""select count(*) filter (where check_result in ('ok','relabelled')), count(*),
                                   (select count(*) from fact_conflict where tenant_id=%s and resolved_at is null)
                            from fact where tenant_id=%s and status<>'retired'""", (tid, tid)).fetchone()
    ctx.side.execute("update free_check set first_results_at=coalesce(first_results_at, now()) where tenant_id=%s", (tid,))
    import signup
    problems.append(signup.notify(ctx.side, tid, "first"))
    return ok, "%d of %d facts checked against their source; %d contradictions found inside the company's own pages" % (ok, n, k), problems


def use(ctx, step):
    """Use a proposal as it stands. The same settings a person's acceptance would write, marked as reviewed by nobody."""
    c = ctx.c
    r = c.execute("select proposal from setup_step where tenant_id=%s and step=%s and state in ('proposed','unreviewed')", (ctx.tid, step)).fetchone()
    if not r:
        return False
    c.execute("select use_setup(%s,%s,%s,'unreviewed',null,%s)", (ctx.tid, step, json.dumps(r[0]), WORD)); c.commit()
    refresh(ctx)
    return True


@stage("setup")
def setup(ctx, fc, lim):
    c, tid, problems, said = ctx.c, ctx.tid, [], []
    try:
        jobs.HANDLERS["onboard.profile"](ctx); c.commit()
    except RuntimeError as e:
        c.rollback()
        return 0, "The website states too little for us to work out what the company sells: " + str(e)[:160], []
    use(ctx, "profile"); said.append("profile")
    try:
        n, _, _ = jobs.HANDLERS["onboard.pain_points"](ctx); c.commit()
        use(ctx, "pain_points"); said.append("%d pain points" % n)
    except RuntimeError as e:
        c.rollback(); problems.append("pain points: " + str(e)[:140])
    n_pp = c.execute("select count(*) from pain_point where tenant_id=%s and status='active'", (tid,)).fetchone()[0]
    if n_pp and int(lim["searches"]) > 0:
        try:
            jobs.HANDLERS["tracker.pain_queries"](ctx); c.commit()
        except RuntimeError as e:
            c.rollback(); problems.append("searches: " + str(e)[:140])
        # One pass, capped. The searches kept are spread across the pain points; the rest are held, not lost, and
        # are switched back on when the company subscribes.
        rows = c.execute("select id, coalesce(meta->>'theme','') from search_query where tenant_id=%s and route='pain' and active order by id", (tid,)).fetchall()
        by, keep = {}, []
        for i, th in rows:
            by.setdefault(th, []).append(i)
        while len(keep) < int(lim["searches"]) and any(by.values()):
            for th in list(by):
                if by[th] and len(keep) < int(lim["searches"]):
                    keep.append(by[th].pop(0))
        c.execute("""update search_query set active=false, meta = meta || '{"held": "free_check"}'::jsonb where tenant_id=%s and route='pain' and active and not (id = any(%s))""", (tid, keep))
        sample = [r[0] for r in c.execute("select q from search_query where id = any(%s) order by id", (keep,)).fetchall()]
        c.execute("""insert into setup_step (tenant_id, step, state, proposal, note, built_at, decided_at, on_word_of) values (%s,'searches','unreviewed',%s,%s,now(),now(),%s)
                     on conflict (tenant_id, step) do update set state='unreviewed', proposal=excluded.proposal, note=excluded.note, built_at=now(), decided_at=now(), on_word_of=excluded.on_word_of""",
                  (tid, json.dumps({"count": len(rows), "kept": len(keep), "sample": sample}), "%d searches written; %d run in the free check, the rest held" % (len(rows), len(keep)), WORD))
        c.commit(); said.append("%d searches written, %d kept for the one pass" % (len(rows), len(keep)))
    return n_pp, "Used as proposed, reviewed by nobody: " + ", ".join(said), problems


@stage("forums")
def forums(ctx, fc, lim):
    c, tid, problems = ctx.c, ctx.tid, []
    refresh(ctx)
    cap = int(lim["searches"])
    used = c.execute("""select (select count(*) from search_run where tenant_id=%s) + (select count(*) from provider_task where tenant_id=%s and purpose='tracker.search' and state='posted')""", (tid, tid)).fetchone()[0]
    if not ctx.cfg.get("community_patterns") or not cap:
        return 0, "No searches were run: there was too little to write them from", []
    ctx.args = {"routes": ["pain"], "limit": max(0, cap - used)} if used < cap else {"routes": ["none"]}      # a second try posts nothing new: it only collects
    n, summary, p = jobs.HANDLERS["tracker.search"](ctx); c.commit(); problems += p or []
    for kind in ("tracker.read", "tracker.label"):
        try:
            ctx.args = {}
            _, s2, p2 = jobs.HANDLERS[kind](ctx); c.commit(); problems += (p2 or [])[:4]
        except Later:
            raise
        except Refuse as e:
            problems.append("%s: %s" % (kind, str(e)[:140])); c.rollback(); break
    try:
        ctx.args = {}
        jobs.HANDLERS["onboard.places"](ctx); c.commit(); use(ctx, "places")
    except Exception as e:
        c.rollback(); problems.append("places: " + type(e).__name__)
    import forum
    found, on = c.execute("select count(*), count(*) filter (where label = any(%s)) from thread where tenant_id=%s", (list(forum.ON_TOPIC), tid)).fetchone()
    ran = c.execute("select count(*) from search_run where tenant_id=%s", (tid,)).fetchone()[0]
    return on, "%d searches run (the limit is %d), one pass; %d conversations found, %d of them in the company's field" % (ran, cap, found, on), problems


@stage("outside")
def outside(ctx, fc, lim):
    import external
    c, tid, slug, problems = ctx.c, ctx.tid, ctx.tenant["slug"], []
    if not int(lim["products"]):
        return 0, "Not part of this check", []
    if not c.execute("select 1 from external_run where tenant_id=%s", (tid,)).fetchone():       # once: a second try does not search again
        day_cap(ctx, external.CAP)
        rid = c.execute("insert into external_run (tenant_id) values (%s) returning id", (tid,)).fetchone()[0]; c.commit()
        external.Run(c, rid, tid, int(lim["products"])).go()
    # Nobody is here to choose which sites to follow. The ones AI answers cite most are followed, as far as the
    # page limit goes, and the rest are left as found.
    budget = int(lim["outside_pages"])
    for sid, n in c.execute("""select s.id, (select count(*) from external_page p where p.source_id = s.id) from external_source s
                               where s.tenant_id=%s and s.status='found' order by s.ai_citations desc, s.search_hits desc, s.links desc, s.domain""", (tid,)).fetchall():
        if n and n <= budget:
            c.execute("update external_source set status='tracked' where id=%s", (sid,)); budget -= n
    c.commit()
    if budget < int(lim["outside_pages"]):
        day_cap(ctx, 0.25)
        external.read_pages(c, tid, slug); c.commit()
    ns, nk = c.execute("select (select count(*) from external_source where tenant_id=%s), (select count(*) from external_conflict where tenant_id=%s)", (tid, tid)).fetchone()
    return ns, "%d other websites found that describe the products; %d pages compared; %d contradictions with the company's own pages" % (ns, int(lim["outside_pages"]) - budget, nk), problems


def counts(c, tid):
    import forum
    r = c.execute("""select
        (select count(*) from document where tenant_id=%(t)s and kind='page'),
        (select count(*) from fact f where tenant_id=%(t)s and free_fact_state(f) in ('checked','unchecked')),
        (select count(*) from fact f where tenant_id=%(t)s and free_fact_state(f) = 'checked'),
        (select count(*) from fact_conflict where tenant_id=%(t)s and resolved_at is null),
        (select count(*) from external_source where tenant_id=%(t)s and status<>'ignored'),
        (select count(*) from external_conflict where tenant_id=%(t)s and status='open'),
        (select count(*) from thread where tenant_id=%(t)s and label = any(%(on)s)),
        (select count(*) from pain_point where tenant_id=%(t)s and status='active')""", {"t": tid, "on": list(forum.ON_TOPIC)}).fetchone()
    k = dict(zip(("pages", "facts", "facts_checked", "contradictions_inside", "outside_sources", "contradictions_outside", "conversations", "pain_points"), r))
    k["facts_not_checked"] = k["facts"] - k["facts_checked"]
    k["facts_set_aside"] = c.execute("select count(*) from fact f where tenant_id=%s and free_fact_state(f) = 'aside'", (tid,)).fetchone()[0]   # our second reading did not agree: shown to nobody
    return k


@stage("finish")
def finish(ctx, fc, lim):
    c, tid = ctx.c, ctx.tid
    k, spent = counts(c, tid), cost(ctx.side, tid)
    fc = check(ctx.side, tid)
    state = "stopped" if fc["stop_reason"] else "done"
    ctx.side.execute("""update free_check set state=%s, finished_at=now(), counts=%s, cost_usd=%s, keep_until = now() + make_interval(days => %s) where tenant_id=%s""",
                     (state, json.dumps(k), round(spent, 4), int(lim["keep_days"]), tid))
    if ctx.side.execute("update free_check set operator_told_at=now() where tenant_id=%s and operator_told_at is null returning 1", (tid,)).fetchone():
        tell("VeroContext: the free check for %s%s (%s) is finished%s. %d pages read; %d facts, %d checked against their source; %d contradictions inside its own pages; "
             "%d outside sources, %d contradictions with them; %d forum conversations in its field; %d pain points. Cost $%.2f against a stop of $%.2f."
             % (ctx.tenant["name"], " (a test)" if fc["test"] else "", ctx.tenant["own_domain"], ", stopped at its cost stop" if state == "stopped" else "", k["pages"], k["facts"],
                k["facts_checked"], k["contradictions_inside"], k["outside_sources"], k["contradictions_outside"], k["conversations"], k["pain_points"], spent, float(lim["cost_stop_usd"])))
    import signup
    said = signup.notify(ctx.side, tid, "done")
    return k["facts"], "finished%s: %s; cost $%.2f of $%.2f; %s" % (" at the cost stop" if state == "stopped" else "", json.dumps(k), spent, float(lim["cost_stop_usd"]), said), []


# ------------------------------------------------------------------------------------------------------------- CLI

def show(c, slug):
    r = c.execute("""select t.name, f.host, f.state, f.stop_reason, f.limits, f.stages, f.counts, free_check_cost(f.tenant_id), f.test, f.start_after, f.finished_at, f.tenant_id
                     from free_check f join tenant t on t.id=f.tenant_id where t.slug=%s""", (slug,)).fetchone()
    if not r:
        sys.exit("no free check for a company with that short name")
    print("%s (%s)%s: %s%s" % (r[0], r[1], ", a test" if r[8] else "", r[2], ". " + r[3] if r[3] else ""))
    print("limits:", json.dumps(r[4]))
    for s in r[5]:
        print("  %-8s %-8s $%-7s %s" % (s["key"], s["state"], ("%.3f" % s["usd"]) if s.get("usd") is not None else "-", (s.get("note") or "")[:150]))
    print("cost by recorded step:")
    for step, usd, n in c.execute("select step, round(sum(usd),4), count(*) from cost_line where tenant_id=%s group by 1 order by 2 desc", (r[11],)).fetchall():
        print("  %-28s $%-8s %d entries" % (step, usd, n))
    print("counts:", json.dumps(r[6]))
    print("FREE CHECK SUMMARY: %s, cost $%.2f against a stop of $%.2f" % (r[2], float(r[7]), float(r[4]["cost_stop_usd"])))


def main():
    a = sys.argv[1:]
    c = db.connect()
    if a[:1] == ["list"]:
        rows = c.execute("""select t.slug, f.host, f.state, free_check_cost(f.tenant_id), (f.limits->>'cost_stop_usd')::numeric, f.test, f.start_after, f.visits
                            from free_check f join tenant t on t.id=f.tenant_id order by f.queued_at""").fetchall()
        for r in rows:
            print("%-28s %-26s %-8s $%.2f of $%.2f%s  visits %d" % (r[0], r[1], r[2], float(r[3]), float(r[4]), "  test" if r[5] else "", r[7]))
        print("FREE CHECK SUMMARY: %d checks" % len(rows))
    elif a[:1] == ["show"] and len(a) == 2:
        show(c, a[1])
    elif a[:1] == ["measure"] and len(a) >= 3:
        cc = a[a.index("--country") + 1] if "--country" in a else "GB"
        if "--confirm" not in a:
            s = c.execute("select free_pages, free_searches, free_cost_stop_usd, free_products, free_outside_pages from signup_settings").fetchone()
            print("FREE CHECK SUMMARY: nothing made. With --confirm: a test company '%s' reading %s (up to %d pages, %d searches, %d products searched for outside sources, %d outside pages), stopping at $%.2f"
                  % (a[1], a[2], s[0], s[1], s[3], s[4], float(s[2])))
            return
        r = c.execute("select free_check_create(null, %s, %s, true, %s)", (a[1], a[2], cc)).fetchone()[0]; c.commit()
        print("FREE CHECK SUMMARY:", json.dumps(r, default=str), "- the worker starts it within a minute; follow it with: freecheck.py show", r.get("slug"))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
