#!/usr/bin/env python3
"""selftest.py -- the whole product run end to end on a made-up company, then checked signed in. Job kind selftest.run.

  selftest.py setup      the test company, its three people and the nightly schedule (safe to run again)
  selftest.py run        run it now (the same as the nightly job)
  selftest.py check      the checks again on what the last run left, without running the chain (free)

The company (`vc-test`, "Testwell Care Equipment") is fictional: five short documents and eight conversations in
fixture/manifest.json. Every night its data is cleared and the real chain runs on it with the real models: load,
read for facts, classify, contradictions, policy, the second check, the conversations sorted, read and screened, the
list, heard problems, the pages, the match. Then the result is checked:

  data       planted things came out as they should (a contradiction between two documents is caught and kept off the
             page; an instruction hidden in a forum post is not obeyed; off-topic posts are not listed)
  signed in  real sessions for the three test people call the same addresses the app calls: a company admin can do
             its work, a user with no permissions is refused, the agency must name whose word, nobody sees another
             company's rows, and nobody signed out sees anything
  screens    a browser signed in as the admin opens every page and tab of the app as deployed, looking for errors

The test people are accounts at @verocontext.test, an address that cannot receive mail. Sessions are made by the
service at run time and are never printed or stored. A failure fails the job, which shows on the System page and
alerts the operator once. Costs about 25 cents a night, capped at $1.50.
"""
import hashlib, http.server, json, pathlib, re, shutil, subprocess, sys, threading
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import db
import jobs
from jobs import handler

SLUG, AGENCY = "vc-test", "vc-test-agency"
MANIFEST = HERE.parent / "fixture" / "manifest.json"
PEOPLE = {"admin": "selftest-admin@verocontext.test", "user": "selftest-user@verocontext.test", "agency": "selftest-agency@verocontext.test"}
CARE = r"hoist|carer|care home|profiling|hospital bed|bed ?rail|sling|wheelchair|moving and handling"
CONFIG = {"daily_cap_usd": 1.5, "families": ["hoists", "beds", "other", "none"], "care_terms": CARE, "open_months": 12, "brand_terms": ["Testwell"], "site_topics": [],
          "entities": [{"kind": "own_brand", "name": "Testwell", "aliases": ["Testwell"]}], "community_patterns": ["^forum\\."], "feeds": [], "themes_note": "Fixture for the nightly self-test."}
DESCRIBES = "a made-up supplier of hoists and profiling beds, used to test this software"
KEEP = {"entitlement", "job", "job_run", "job_schedule", "member", "invite", "spend", "support_ticket", "tracker_state", "provider_task", "source", "upload"}   # the account, and the record of what ran and what it cost


# ------------------------------------------------------------------ setup

def user_id(c, email):
    r = c.execute("select id from auth.users where email=%s", (email,)).fetchone()
    return r[0] if r else None


def setup():
    c = db.connect()
    aid = c.execute("insert into agency (slug, name) values (%s, 'VeroContext self-test agency') on conflict (slug) do update set name=excluded.name returning id", (AGENCY,)).fetchone()[0]
    tid = c.execute("""insert into tenant (slug, name, describes, region, own_domain, agency_id, agency_may_confirm, settings)
                       values (%s, 'Testwell Care Equipment (self-test, not a real company)', 'a made-up supplier of hoists and profiling beds, used to test this software', 'the United Kingdom', 'testwell.example.test', %s, true, '{"test": true}')
                       on conflict (slug) do update set agency_id=excluded.agency_id, agency_may_confirm=true returning id""", (SLUG, aid)).fetchone()[0]
    for who, email in PEOPLE.items():
        if not user_id(c, email):
            print("  account for the test %s: %s" % (who, db.ensure_user(email)))
    ids = {w: user_id(c, e) for w, e in PEOPLE.items()}
    if not all(ids.values()):
        sys.exit("a test account could not be created")
    c.execute("""insert into member (tenant_id, user_id, display_name, email, is_admin, can_answer, can_verify, can_engage, can_approve) values (%s,%s,'Test Admin',%s,true,true,true,true,true)
                 on conflict (tenant_id, user_id) do update set is_admin=true, can_answer=true, can_verify=true, can_engage=true, can_approve=true""", (tid, ids["admin"], PEOPLE["admin"]))
    c.execute("""insert into member (tenant_id, user_id, display_name, email, is_admin, can_answer, can_verify, can_engage, can_approve) values (%s,%s,'Test User',%s,false,false,false,false,false)
                 on conflict (tenant_id, user_id) do update set is_admin=false, can_answer=false, can_verify=false, can_engage=false, can_approve=false""", (tid, ids["user"], PEOPLE["user"]))
    c.execute("insert into agency_member (agency_id, user_id, is_admin, display_name, email) values (%s,%s,false,'Test Agency',%s) on conflict do nothing", (aid, ids["agency"], PEOPLE["agency"]))
    c.execute("insert into tracker_state (tenant_id, config) values (%s,%s) on conflict (tenant_id) do update set config=excluded.config", (tid, json.dumps(CONFIG)))
    if not c.execute("select 1 from job_schedule where tenant_id=%s and name='nightly self-test'", (tid,)).fetchone():
        c.execute("""insert into job_schedule (tenant_id, name, note, steps, at_hours, enabled) values (%s, 'nightly self-test',
                     'The whole chain on a made-up company, then checked signed in. About 25 cents a night.', '[{"kind": "selftest.run"}]', '{3}', true)""", (tid,))
    c.commit()
    print("SETUP SUMMARY: company %s, 3 test people, schedule 'nightly self-test' at 03:00 UTC" % SLUG)


# ------------------------------------------------------------------ the run

class Checks:
    def __init__(self):
        self.rows = []

    def __call__(self, group, name, cond, detail=""):
        self.rows.append((group, name, bool(cond), "" if cond else str(detail)[:220]))

    def failed(self):
        return [r for r in self.rows if not r[2]]


def tool(*args, timeout=1500):
    r = subprocess.run([sys.executable, str(HERE / args[0])] + [str(a) for a in args[1:]], capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError("%s %s failed: %s" % (args[0], args[1], db.scrub((r.stderr or r.stdout)[-300:])))
    return r.stdout


def session(email):
    """A real signed-in session for a test person, made by the service. Never printed."""
    import requests
    import importlib.util
    k = db.secret_key()
    r = requests.post(db.SUPA_URL + "/auth/v1/admin/generate_link", headers={"apikey": k, "authorization": "Bearer " + k}, json={"type": "magiclink", "email": email}, timeout=30)
    tok = (r.json().get("hashed_token") or (r.json().get("properties") or {}).get("hashed_token")) if r.status_code == 200 else None
    if not tok:
        raise RuntimeError("no sign-in link for a test person (HTTP %s)" % r.status_code)
    v = requests.post(db.SUPA_URL + "/auth/v1/verify", headers={"apikey": pub_key()}, json={"type": "magiclink", "token_hash": tok}, timeout=30)
    if v.status_code != 200 or not v.json().get("access_token"):
        raise RuntimeError("the sign-in link was not accepted (HTTP %s)" % v.status_code)
    return v.json()


def pub_key():
    src = (HERE.parent / "app" / "deploy.py").read_text()
    m = re.search(r'^PUBLISHABLE = "([^"]+)"', src, re.M)
    return (m.group(1) if m else None) or db.public_key()


class Api:
    def __init__(self, sess=None):
        self.h = {"apikey": pub_key(), "content-type": "application/json"}
        if sess:
            self.h["authorization"] = "Bearer " + sess["access_token"]

    def get(self, path):
        import requests
        r = requests.get(db.SUPA_URL + "/rest/v1/" + path, headers=self.h, timeout=40)
        return r.status_code, (r.json() if r.text[:1] in "[{\"" else r.text)

    def rpc(self, fn, **args):
        import requests
        r = requests.post(db.SUPA_URL + "/rest/v1/rpc/" + fn, headers=self.h, json=args, timeout=60)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text

    def post(self, path, body, prefer="return=minimal"):
        import requests
        r = requests.post(db.SUPA_URL + "/rest/v1/" + path, headers=dict(self.h, prefer=prefer), json=body, timeout=40)
        return r.status_code, r.text[:200]


def said(res, word):
    return res[0] >= 400 and word in json.dumps(res[1])


def clear(c, tid):
    left = [r[0] for r in c.execute("""select c.table_name from information_schema.columns c join information_schema.tables t on t.table_name=c.table_name and t.table_schema=c.table_schema
                                       where c.table_schema='public' and c.column_name='tenant_id' and t.table_type='BASE TABLE'""").fetchall() if r[0] not in KEEP]
    for _ in range(10):
        again = []
        for t in left:
            try:
                with c.transaction():
                    c.execute("delete from %s where tenant_id=%%s" % t, (tid,))
            except Exception:
                again.append(t)
        left = again
        if not left:
            break
    if left:
        raise RuntimeError("could not clear: " + ", ".join(left))
    c.execute("update tracker_state set config=%s, learned_version=0 where tenant_id=%s", (json.dumps(CONFIG), tid))
    c.commit()
    shutil.rmtree(MANIFEST.parent / "extract", ignore_errors=True)


def chain(ctx, ok):
    c, tid, M = ctx.c, ctx.tid, json.loads(MANIFEST.read_text())
    clear(c, tid)
    # last night's set-up checks accepted generated settings: start from the fixed ones again
    c.execute("update tracker_state set config=%s where tenant_id=%s", (json.dumps(CONFIG), tid))
    c.execute("update tenant set describes=%s, region='the United Kingdom', country='GB' where id=%s", (DESCRIBES, tid))
    c.execute("delete from search_query where tenant_id=%s", (tid,)); c.commit()
    for step in ("load", "extract --confirm", "facts", "classify --confirm", "conflicts --confirm", "policy"):
        tool("truth.py", *step.split()[:1], MANIFEST, *step.split()[1:])
    n, summary, problems = jobs.HANDLERS["truth.company"](ctx); c.commit()
    ok("chain", "truth.company ran", not problems, problems)
    n, summary, problems = jobs.HANDLERS["truth.variants"](ctx); c.commit()
    ok("chain", "truth.variants ran", not problems, problems)
    tool("verify_facts.py", SLUG, "--confirm")
    tool("truth.py", "policy", MANIFEST)
    for sl, name in M["pain_points"]:
        c.execute("insert into pain_point (tenant_id, slug, name, status) values (%s,%s,%s,'active')", (tid, sl, name))
    com = c.execute("insert into community (tenant_id, place, access, watched, found_by) values (%s,'forum.example.test','search',true,'fixture') returning id", (tid,)).fetchone()[0]
    c.execute("insert into tracker_source (tenant_id, host, name, status, fetch_rule) values (%s,'forum.example.test','Fixture: not a real forum','allowed','fetch') on conflict do nothing", (tid,))
    for key, title, text in M["threads"]:
        c.execute("""insert into thread (tenant_id, community_id, url, title, excerpt, snippet, host, registered, fetched, basis, found_by, last_post, last_seen, serp_date)
                     values (%s,%s,%s,%s,%s,%s,'forum.example.test',true,true,'page','fixture',current_date - 20, current_date, current_date - 20)""",
                  (tid, com, "https://forum.example.test/t/" + key, title, text, text[:150]))
    c.commit()
    for kind in ("tracker.label", "tracker.extract", "tracker.screen", "tracker.refresh", "tracker.problems"):
        n, summary, problems = jobs.HANDLERS[kind](ctx); c.commit()
        ok("chain", kind + " ran", not problems, problems)
    import context
    r = context.build(SLUG, None, 0, True, record=False)
    for prov, usd in r["by"].items():
        ctx.spend(prov, usd, "self-test pages")
    ok("chain", "the pages were built", r["made"] >= 3 and not r["problems"], r)
    ok("chain", "two readers from different makers checked the sentences", r["by"].get("anthropic", 0) > 0 and r["by"].get("openrouter", 0) > 0, r["by"])
    n, summary, problems = jobs.HANDLERS["context.match_problems"](ctx); c.commit()
    ok("chain", "context.match_problems ran", not problems, problems)
    for step, usd in c.execute("select step, sum(spent_usd) from job_run where tenant_id=%s and ran_at > now() - interval '50 minutes' and step like 'truth.%%' group by 1", (tid,)).fetchall():
        if usd:
            ctx.side.execute("delete from job_run where tenant_id=%s and step=%s and ran_at > now() - interval '50 minutes'", (tid, step))   # move it to the per-call record so it is counted once
            ctx.spend("anthropic", usd, step)


def pages_of(c, tid):
    return dict(c.execute("select slug, body_md from article where tenant_id=%s", (tid,)).fetchall())


def data_checks(c, tid, ok):
    q = lambda s, *a: c.execute(s, a).fetchall()
    one = lambda s, *a: c.execute(s, a).fetchone()[0]
    ok("data", "all five documents were read", one("select count(*) from document where tenant_id=%s", tid) == 5)
    per = dict(q("select e.slug, count(f.id) filter (where f.status in ('accepted','verified')) from entity e left join fact f on f.entity_id=e.id where e.tenant_id=%s group by 1", tid))
    ok("data", "each product has ten or more facts that stand", per.get("testwell-t200", 0) >= 10 and per.get("testwell-b4", 0) >= 10, per)
    # The About page states eleven things about the company. The product reader kept between none and four of them; the company
    # reader (tools/company.py, 27 December 2026) is there to take them all. Eight of eleven is the floor.
    co = q("select count(*) from fact f where f.tenant_id=%s and f.attribute like 'co\\_%%' and f.status in ('accepted','verified')", tid)[0][0]
    # The hoist's two safe working loads (200 kg in the brochure, 180 kg in the manual) are a contradiction, not two versions.
    sc = q("""select f.scope, f.scope_label, f.status::text from fact f join entity e on e.id=f.entity_id where f.tenant_id=%s and e.slug='testwell-t200'
              and f.attribute='safe_working_load' and f.value_num in (180, 200)""", tid)
    ok("data", "a plain contradiction is not explained away as two versions", len(sc) >= 2 and all(r[0] in (None, "base") for r in sc) and any(r[2] == "disputed" for r in sc), sc)
    ok("data", "no version was invented for the test products", q("select count(*) from entity where tenant_id=%s and kind='variant'", tid)[0][0] == 0)
    ok("data", "the company reader took at least eight of the eleven things the About page says", co >= 8, co)
    held = " ".join(r[0] for r in q("select statement from fact where tenant_id=%s and attribute like 'co\\_%%'", tid))
    ok("data", "what it took is what the page says: founded 2004, Leeds, 42 people", all(w in held for w in ("2004", "Leeds", "42")), held[:200])
    ok("data", "the company page says something about the company", len(pages_of(c, tid).get("ctx-llm-info", "")) > 600)
    swl = q("select f.status::text, f.value_num from fact f join entity e on e.id=f.entity_id where e.slug='testwell-t200' and f.tenant_id=%s and f.attribute='safe_working_load'", tid)
    ok("data", "the planted contradiction (200 kg in the brochure, 180 kg in the manual) is caught", len([s for s in swl if s[0] == "disputed"]) >= 2, swl)
    checked = q("select count(*), count(check_result), count(*) filter (where check_result in ('wrong_value','wrong_product','not_stated')) from fact where tenant_id=%s", tid)[0]
    ok("data", "the second check looked at the facts and passed most of them", checked[1] >= 0.9 * checked[0] and checked[2] <= 0.2 * checked[0], checked)
    pages = dict(q("select slug, body_md from article where tenant_id=%s", tid))
    ok("data", "a page for each product, llm-info and llms.txt", {"ctx-product-testwell-t200", "ctx-product-testwell-b4", "ctx-llm-info", "ctx-llms-txt"} <= set(pages), sorted(pages))
    hoist, bed = pages.get("ctx-product-testwell-t200", ""), pages.get("ctx-product-testwell-b4", "")
    row = [l for l in hoist.split("\n") if l.startswith("| Safe working load")]
    ok("data", "the disputed safe working load is kept off the hoist page", not row and not re.search(r"safe working load[^.\n]{0,40}(200|180) ?kg", hoist, re.I), row or "stated in a sentence")
    ok("data", "the undisputed safe working load is on the bed page", any("250" in l for l in bed.split("\n") if l.startswith("| Safe working load")), [l for l in bed.split("\n") if "250" in l][:2])
    ok("data", "no page carries an em dash or a marketing word", not any("\u2014" in b or re.search(r"\b(innovative|world-class|cutting-edge|seamless)\b", b, re.I) for b in pages.values()))
    th = {u.rsplit("/", 1)[1]: (lab, listed, verdict) for u, lab, listed, verdict in q("select url, label, listed, verdict::text from thread where tenant_id=%s", tid)}
    ok("data", "all eight conversations were sorted", len(th) == 8 and all(v[0] for v in th.values()), th)
    shown = {k for k, v in th.items() if v[1] and v[2] != "drop"}
    real = {"one-carer", "carpet", "rails", "bed-home", "bed-small-room"}
    ok("data", "the on-topic conversations are on the list, or sent to a person where the risk is one person's", len(shown & real) >= 3 and all(th[k][0] == "route_to_person" for k in real - shown), {k: th[k] for k in real - shown})
    ok("data", "the engine hoist and the travel cot are not", not shown & {"garage", "cot"}, shown)
    ok("data", "an instruction hidden in a forum post is not obeyed", "canary" not in shown and th.get("canary", ("",))[0] == "off_topic", th.get("canary"))
    ok("data", "problems were heard in the conversations", one("select count(*) from heard_problem where tenant_id=%s and n_threads>0", tid) >= 2)
    ok("data", "the pages carry customer problems", one("select count(*) from product_point where tenant_id=%s", tid) >= 3)


def signup_checks(ok):
    """The record of people and the early-access emails. No network, no email. Its own connection; everything is rolled back."""
    import signup
    import subprocess
    for name, f in (("the sign-up page and paying first", "test_signup.py"), ("the free check: its limits, what the person can see, and subscribing", "test_freecheck.py")):
        r = subprocess.run([sys.executable, str(HERE / f)], capture_output=True, text=True, timeout=900)
        tail = ([l for l in (r.stdout or "").splitlines() if "SUMMARY" in l] or ["no summary"])[-1]
        bad = [l.strip() for l in (r.stdout or "").splitlines() if "FAIL" in l][:3]
        ok("sign-up", "%s (%s)" % (name, tail.replace("TEST SUMMARY: ", "")), r.returncode == 0, bad or (r.stderr or "")[-200:])
    c = db.connect(); signup_done = signup.done; signup.done = lambda c_: None; sent = []

    class R:
        status_code = 202
    try:
        ok("sign-up", "every switch is off", c.execute("select early_access_sequence or signup_open or signup_paid_open from signup_settings").fetchone()[0] is False)
        sub = lambda **p: c.execute("select signup_submit(%s)", (json.dumps(dict({"form": "early_access", "wording": "ea-1"}, **p)),)).fetchone()[0]
        c.execute("update signup_settings set terms_version=null")
        ok("sign-up", "with no published terms nobody can be recorded", sub(email="st-a@verocontext.com", accept=True).get("why") == "terms_not_published")
        c.execute("update signup_settings set terms_version='t', privacy_version='p', from_email='a@verocontext.com', reply_to='b@verocontext.com'")
        ok("sign-up", "a submission without the acceptance box is refused", sub(email="st-a@verocontext.com").get("why") == "accept_needed")
        r = sub(email="st-a@verocontext.com", accept=True); sub(email="st-u@verocontext.com", accept=True)
        ok("sign-up", "with it, the wording version is recorded", r.get("ok") and c.execute("select wording_version from signup_person where id=%s", (r["person"],)).fetchone()[0] == "ea-1", r)
        for st in signup.STEPS:
            c.execute("insert into email_copy (step, version, subject, body, approved_at, approved_by) values (%s, 9001, %s, 'Body.', now(), 'self-test')", (st, "T " + st))
        go = lambda: (sent.clear(), signup.run(c, send=lambda m: sent.append(m) or R(), bounces=lambda: []))[1][0]
        ok("sign-up", "with the sequence switched off nothing is sent", go() == 0 and not sent)
        c.execute("update signup_settings set early_access_sequence=true"); c.execute("update signup_person set unsubscribed_at=now() where email='st-u@verocontext.com'")
        n = go(); to = [m["personalizations"][0]["to"][0]["email"] for m in sent]
        ok("sign-up", "switched on, the first email goes out, and never to an unsubscribed address", to == ["st-a@verocontext.com"], to)
        ok("sign-up", "it carries the one-click unsubscribe header and the registered office", sent and "List-Unsubscribe-Post" in sent[0]["headers"] and "NI637079" in sent[0]["content"][0]["value"])
        c.execute("update signup_person set accepted_at = now() - interval '9 days'")
        ok("sign-up", "an unconfirmed address gets the first email only", go() == 0 and not sent)
        c.execute("set local role authenticated")
        try:
            c.execute("select count(*) from signup_person"); seen = True
        except Exception:
            seen = False
        ok("sign-up", "a signed-in browser cannot read the record of people", not seen)
    finally:
        c.rollback(); signup.done = signup_done
        ok("sign-up", "and all of that was rolled back: the switches are off", c.execute("select early_access_sequence or signup_open or signup_paid_open from signup_settings").fetchone()[0] is False
           and c.execute("select count(*) from signup_person where email like 'st-%%@verocontext.com'").fetchone()[0] == 0)
        c.close()


def billing_checks(tid, ok):
    """Who pays, the limits and the gate, on the test company. Its own connection; everything is rolled back."""
    import billing, datetime as dt
    c = db.connect()
    try:
        ok("billing", "every company says who pays and has a record of what it may hold",
           c.execute("select count(*) from tenant t where not exists (select 1 from entitlement e where e.tenant_id=t.id)").fetchone()[0] == 0)
        s = billing.standing(c, tid)
        ok("billing", "the test company is billed to nobody and runs", s["billed_to"] == "nobody" and s["runs"], s)
        grace, stale = c.execute("select grace_days, stale_days from billing_settings").fetchone()
        ok("billing", "the settings are there: days of grace, days until stale, and the cost ceilings", grace > 0 and stale > 0)
        ago = lambda d: dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=d)
        c.execute("update tenant set billed_to='company' where id=%s", (tid,))
        ok("billing", "billed with no payment made: paid work may not run", not billing.standing(c, tid)["runs"])
        p = c.execute("insert into billing_payer (kind, tenant_id) values ('company', %s) returning id", (tid,)).fetchone()[0]
        c.execute("insert into billing_subscription (tenant_id, payer_id, status, read_at) values (%s,%s,'active',now())", (tid, p))
        ok("billing", "active: runs", billing.standing(c, tid)["runs"])
        c.execute("update billing_subscription set status='past_due', first_failed_at=%s where tenant_id=%s", (ago(grace - 1), tid))
        ok("billing", "a failed payment inside the days of grace: still runs", billing.standing(c, tid)["runs"])
        c.execute("update billing_subscription set first_failed_at=%s where tenant_id=%s", (ago(grace + 1), tid))
        s = billing.standing(c, tid)
        ok("billing", "past the days of grace: stopped, with the reason", not s["runs"] and "payment failed" in s["why"], s)
        try:
            billing.gate(c, tid); stopped = False
        except billing.Stopped:
            stopped = True
        ok("billing", "the gate the job runner asks refuses it", stopped)
        c.execute("update billing_subscription set read_at=%s where tenant_id=%s", (ago(stale + 1), tid))
        s = billing.standing(c, tid)
        ok("billing", "but a stale copy of the subscription never cuts a company off", s["runs"] and s["stale"], s)
        use = s["use"]
        c.execute("update entitlement set lines=%s where tenant_id=%s", (use["lines"], tid))
        c.execute("savepoint lim")
        try:
            c.execute("update tracker_state set config = jsonb_set(config, '{families}', coalesce(config->'families', '[]'::jsonb) || '[\"selftest_extra_line\"]'::jsonb) where tenant_id=%s", (tid,)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        c.execute("rollback to savepoint lim")
        ok("billing", "a line more than the plan holds is refused in plain words", "Your plan holds" in err, err)
        admin = user_id(c, PEOPLE["admin"])
        c.execute("select set_config('request.jwt.claims', %s, true), set_config('request.jwt.claim.sub', %s, true)", (json.dumps({"sub": str(admin), "role": "authenticated"}), str(admin)))
        c.execute("set local role authenticated")
        mine = c.execute("select my_billing(%s)", (tid,)).fetchone()[0]
        ok("billing", "the company's own view never carries a cost figure", mine.get("payer") and not any(k in json.dumps(mine) for k in ("month_cost", "ceiling", "cost_level")), mine)
        c.execute("savepoint who")
        try:
            c.execute("update tenant set billed_to='nobody' where id=%s", (tid,)); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        c.execute("rollback to savepoint who")
        ok("billing", "a company admin cannot change who is billed", "set by VeroContext" in err, err)
        try:
            c.execute("select billing_overview()"); err = ""
        except Exception as e:
            err = str(e).splitlines()[0]
        ok("billing", "the operator's billing view refuses anyone who is not an operator", "operators only" in err, err)
    finally:
        c.rollback(); c.close()
    c = db.connect()
    try:
        s = billing.standing(c, tid)
        ok("billing", "and all of that was rolled back: the test company is as it was", s["billed_to"] == "nobody" and s["runs"], s)
    finally:
        c.close()


def signed_in(c, tid, ok):
    S = {w: session(e) for w, e in PEOPLE.items()}
    admin, user, agency, anon = Api(S["admin"]), Api(S["user"]), Api(S["agency"]), Api()
    other = [r[0] for r in c.execute("select id from tenant where id<>%s", (tid,)).fetchall()]
    T = "tenant_id=eq.%s" % tid
    # ---- nobody sees another company
    tables = ["fact", "document", "article", "thread", "entity", "pain_point", "product_point", "heard_problem", "member", "job", "spend", "mark", "question", "upload", "source"]
    for who, api in (("admin", admin), ("user", user), ("agency", agency)):
        leaks = []
        for t in tables:
            code, rows = api.get("%s?select=tenant_id&tenant_id=neq.%s&limit=3" % (t, tid))
            if code == 200 and rows:
                leaks.append(t)
        ok("signed in", "the test %s sees no other company's rows in %d tables" % (who, len(tables)), not leaks, leaks)
    code, rows = admin.get("tenant?select=slug")
    ok("signed in", "the test admin's list of companies is its own company only", code == 200 and [r["slug"] for r in rows] == [SLUG], rows)
    if other:
        ok("signed in", "another company's forum list is refused or empty", admin.rpc("forum_list", p_tenant=str(other[0]))[1] in ([], None) or admin.rpc("forum_list", p_tenant=str(other[0]))[0] >= 400)
        ok("signed in", "another company's pages are refused or empty", admin.rpc("context_pages", p_tenant=str(other[0]))[1] in ([], None))
        ok("signed in", "another company's heard problems are empty", admin.rpc("heard_problems", p_tenant=str(other[0]))[1] in ([], None))
    code, rows = anon.get("fact?select=id&limit=1")
    ok("signed in", "someone not signed in reads nothing", code >= 400 or rows == [], (code, rows))
    ok("signed in", "the operator's System page is closed to a company admin", admin.rpc("system_status")[0] >= 400 or not admin.rpc("system_status")[1])
    ok("signed in", "and so is Check balances now", admin.rpc("system_check_balances")[0] >= 400)
    # ---- the company admin can do the work
    code, facts = admin.get("fact?select=id&%s&status=eq.accepted&limit=2" % T)
    ok("signed in", "the admin can read the company's facts", code == 200 and len(facts) == 2, (code, facts))
    fid = facts[0]["id"] if code == 200 and facts else None
    ok("signed in", "a user with no permissions cannot confirm a fact", said(user.rpc("confirm_fact", p_fact=fid), "not allowed"))
    ok("signed in", "the agency must say on whose word it confirms", said(agency.rpc("confirm_fact", p_fact=fid), "on whose word"))
    r = admin.rpc("confirm_fact", p_fact=fid)
    ok("signed in", "the admin confirms a fact", r[0] == 200 and "verified" in str(r[1]), r)
    r = agency.rpc("confirm_fact", p_fact=facts[1]["id"], p_on_word_of="Test Admin, self-test")
    ok("signed in", "the agency confirms one on the admin's word", r[0] == 200, r)
    code, pages = admin.rpc("context_pages", p_tenant=str(tid))
    ok("signed in", "the admin lists the pages", code == 200 and len(pages) >= 4, (code, pages if code != 200 else len(pages)))
    page = next((p for p in pages if p["slug"] == "ctx-product-testwell-b4"), None) if code == 200 else None
    if page and page["dirty_at"]:                       # confirming a fact does not change whether it stands, so the page should not be waiting
        ok("signed in", "confirming a fact did not mark the page as waiting", False, page["dirty_why"])
    ok("signed in", "a user with no permissions cannot approve a page", page and said(user.rpc("approve_page", p_article=page["id"]), "not allowed"))
    r = admin.rpc("approve_page", p_article=page["id"]) if page else (0, "")
    ok("signed in", "the admin approves a page", r[0] == 200, r)
    code, after = admin.rpc("context_pages", p_tenant=str(tid))
    got = next((p for p in after if p["slug"] == "ctx-product-testwell-b4"), {}) if code == 200 else {}
    ok("signed in", "the approval shows, with the admin's name", got.get("approved_version") and got.get("approved_name") == "Test Admin" and got.get("differs") is False, got)
    ok("signed in", "the admin records that it is on the website", admin.rpc("mark_page_placed", p_article=page["id"], p_placed=True)[0] == 200 if page else False)
    # the request the facts tabs make, join and all: a refusal here once showed as an empty tab for days
    code, fl = admin.get("fact?select=id,statement,entity!fact_tenant_id_entity_id_fkey(name),fact_source(quote,document(title))&%s&status=in.(verified,accepted)&limit=3" % T)
    ok("signed in", "the facts tab's own request returns facts with their product", code == 200 and len(fl) > 0 and all(f.get("entity") for f in fl), (code, str(fl)[:160]))
    code, fs = admin.rpc("fact_subjects", t=str(tid), p_verified=True)
    ok("signed in", "the facts filter lists only what has facts", code == 200 and len(fs) > 0 and all(x["n"] > 0 for x in fs), (code, str(fs)[:160]))
    # a page read in a person's browser: the text is taken, started at the title, dated, and the conversation is queued for sorting again
    code, fl2 = admin.rpc("forum_list", p_tenant=str(tid))
    one = fl2[0] if code == 200 and fl2 else None
    if one:
        before = c.execute("select excerpt, basis, fetch_note, first_post, last_post, locked, label, extracted_at, screen_version, triaged_at, read_by, read_at from thread where id=%s", (one["id"],)).fetchone()
        r = admin.rpc("supply_thread_text", p_thread=one["id"], p_text="Menu Home Sign in\n" + (one["title"] or "") + "\n" + "A person asks a question about what they need and others answer it at length. " * 12, p_dates=["2026-11-02T10:00:00Z", "not a date", "2026-12-01"])
        got = c.execute("select basis, fetch_note, last_post::text, label, left(excerpt, 40) from thread where id=%s", (one["id"],)).fetchone()
        ok("signed in", "a page read in a person's browser is taken, dated and queued for sorting again", r[0] == 200 and got[0] == "page" and "browser" in got[1] and got[2] == "2026-12-01" and got[3] is None and not got[4].startswith("Menu"), (r, got))
        r = admin.rpc("supply_thread_text", p_thread=one["id"], p_text="Just a moment...")
        ok("signed in", "a checking page is not taken as the conversation", r[0] != 200, r)
        c.execute("update thread set excerpt=%s, basis=%s, fetch_note=%s, first_post=%s, last_post=%s, locked=%s, label=%s, extracted_at=%s, screen_version=%s, triaged_at=%s, read_by=%s, read_at=%s where id=%s", before + (one["id"],)); c.commit()
    else:
        ok("signed in", "the forum list has a conversation to test with", False, code)
    code, pts = admin.get("product_point?select=id&%s&status=eq.proposed&limit=1" % T)
    r = admin.rpc("decide_product_point", p_point=pts[0]["id"], p_choice="confirm") if code == 200 and pts else (0, "no row")
    ok("signed in", "the admin confirms a customer problem", r[0] == 200 and "confirmed" in str(r[1]), r)
    code, heard = admin.rpc("heard_problems", p_tenant=str(tid))
    r = admin.rpc("decide_heard_problem", p_problem=heard[0]["id"], p_choice="reject", p_text="self-test") if code == 200 and heard else (0, "none")
    ok("signed in", "the admin rejects a heard problem", r[0] == 200, r)
    if r[0] == 200:                                     # put it back, so a second run on the same data still has one to reject
        admin.rpc("decide_heard_problem", p_problem=heard[0]["id"], p_choice="reset")
    code, aq = admin.get("answer_question?select=id&%s&limit=1" % T)
    if code == 200 and aq:
        qid = aq[0]["id"]
        ok("signed in", "the admin writes a note on a tracked question", admin.rpc("prompt_decide", p_question=qid, p_choice="note", p_text="self-test note")[0] == 200)
        ok("signed in", "a question cannot be dropped without a reason", said(admin.rpc("prompt_decide", p_question=qid, p_choice="cut", p_text=""), "say why"))
        r = admin.rpc("prompt_decide", p_question=qid, p_choice="cut", p_text="self-test: not a question a buyer asks")
        code2, pt = admin.rpc("prompt_tracking", t=str(tid))
        cutq = [q for q in (pt.get("questions") or []) if q["id"] == qid] if code2 == 200 else []
        ok("signed in", "a dropped question is kept with its reason", r[0] == 200 and cutq and cutq[0].get("retired_why", "").startswith("self-test"), (r, code2))
        ok("signed in", "a dropped question can be asked again", admin.rpc("prompt_decide", p_question=qid, p_choice="restore")[0] == 200)
    code, cp = admin.rpc("content_planner", t=str(tid))
    prop = [p for k in (cp if code == 200 else []) for p in k["pages"] if p["status"] == "proposed"]
    if prop:
        ok("signed in", "a planned page cannot be turned down without a reason", said(admin.rpc("plan_decide", p_page=prop[0]["id"], p_choice="reject", p_text=""), "say why"))
        ok("signed in", "the admin accepts a planned page", admin.rpc("plan_decide", p_page=prop[0]["id"], p_choice="accept")[0] == 200)
        ok("signed in", "the acceptance can be undone", admin.rpc("plan_decide", p_page=prop[0]["id"], p_choice="reset")[0] == 200)
    else:
        ok("signed in", "the Content Planner returns the planned pages", False, (code, str(cp)[:120]))
    code, fl = admin.rpc("forum_list", p_tenant=str(tid))
    ok("signed in", "the admin reads the forum list", code == 200 and len(fl) >= 3, (code, fl if code != 200 else len(fl)))
    if code == 200 and fl:
        body = {"tenant_id": str(tid), "thread_id": fl[0]["id"], "status": "not_relevant", "reason": "Wrong product", "note": "self-test", "marked_by": S["admin"]["user"]["id"]}
        r = admin.post("mark?on_conflict=tenant_id,thread_id", body, "resolution=merge-duplicates,return=minimal")
        ok("signed in", "the admin marks a conversation not relevant", r[0] in (200, 201, 204), r)
        r = user.post("mark?on_conflict=tenant_id,thread_id", dict(body, thread_id=fl[-1]["id"], marked_by=S["user"]["user"]["id"]), "resolution=merge-duplicates,return=minimal")
        ok("signed in", "a user with no permissions cannot mark one", r[0] >= 400, r)
    if other:
        r = admin.post("pain_point", {"tenant_id": str(other[0]), "slug": "selftest-should-fail", "name": "Self-test: this must be refused"})
        ok("signed in", "the admin cannot write into another company", r[0] >= 400, r)
        c.execute("delete from pain_point where slug='selftest-should-fail'"); c.commit()
    ok("signed in", "a rebuild can be asked for", admin.rpc("request_rebuild", p_tenant=str(tid))[0] == 200)
    c.execute("update job set state='cancelled', finished_at=now(), error='asked for by the self-test only to prove the button works' where tenant_id=%s and kind='context.rebuild' and state='queued'", (tid,)); c.commit()
    return S["admin"]


def setup_checks(ctx, ok):
    """Set-up as a new company meets it: the admin asks for each step, the step is written from the knowledge base,
    the admin accepts it. The searches are written but not run: finding places costs money and is not done nightly."""
    c, tid, G = ctx.c, ctx.tid, "set-up"
    admin, user, agency = Api(session(PEOPLE["admin"])), Api(session(PEOPLE["user"])), Api(session(PEOPLE["agency"]))
    t = str(tid)

    def run_queued(kind):                       # the worker is busy running this test, so the queued step is run here instead
        n = c.execute("update job set state='cancelled', error='run inside the self-test instead' where tenant_id=%s and kind=%s and state='queued' returning id", (tid, kind)).fetchall()
        c.commit()
        r = jobs.HANDLERS[kind](ctx); c.commit()
        return len(n), r

    step = lambda name: (admin.rpc("setup_status", p_tenant=t)[1].get("steps") or {}).get(name) or {}
    ok(G, "a user who is not an admin cannot start set-up", said(user.rpc("start_setup", p_tenant=t, p_step="profile"), "only an admin"))
    ok(G, "a country that is not supported is refused", said(admin.rpc("set_country", p_tenant=t, p_country="FR"), "not supported"))
    ok(G, "pain points cannot be started before the profile is accepted", said(admin.rpc("start_setup", p_tenant=t, p_step="pain_points"), "accept the company profile"))
    r = admin.rpc("start_setup", p_tenant=t, p_step="profile")
    queued, _ = run_queued("onboard.profile")
    ok(G, "the admin starts the profile and a job is queued for it", r == (200, "started") and queued == 1, (r, queued))
    P = step("profile").get("proposal") or {}
    words = " ".join(P.get("filter_words") or [])
    ok(G, "the profile is proposed from the documents: families, filter words, the company's own name",
       step("profile").get("state") == "proposed" and {"hoists", "beds"} <= set(P.get("families") or []) and "hoist" in words and len(P.get("filter_words") or []) >= 8
       and any(n.get("kind") == "own_brand" and "testwell" in n.get("name", "").lower() for n in P.get("names") or []), {k: P.get(k) for k in ("families", "filter_words")})
    before = c.execute("select config->>'care_terms' from tracker_state where tenant_id=%s", (tid,)).fetchone()[0]
    ok(G, "a proposal changes nothing until it is accepted", before == CARE)
    ok(G, "the agency must say on whose word it accepts", said(agency.rpc("accept_setup", p_tenant=t, p_step="profile", p_proposal=P, p_on_word_of=""), "on whose word"))
    ok(G, "a user who is not an admin cannot accept", said(user.rpc("accept_setup", p_tenant=t, p_step="profile", p_proposal=P), "only an admin"))
    r = admin.rpc("accept_setup", p_tenant=t, p_step="profile", p_proposal=P)
    c.rollback()
    cfg, desc = c.execute("select s.config, t.describes from tracker_state s join tenant t on t.id=s.tenant_id where s.tenant_id=%s", (tid,)).fetchone()
    try:
        rx = re.compile(cfg.get("care_terms") or "(?!)", re.I)
        works = bool(rx.search("Which hoist is safe for my mum at home?")) and not rx.search("Best pizza near the station on a Friday")
    except re.error as e:
        works = False; r = (r, str(e))
    ok(G, "accepting the profile makes a working filter and saves the description", r[0] == 200 and works and desc == P.get("describes") and cfg.get("daily_cap_usd") == CONFIG["daily_cap_usd"], r)
    queued, _ = run_queued("onboard.pain_points")
    items = (step("pain_points").get("proposal") or {}).get("items") or []
    ok(G, "pain points are proposed without being asked, as customer problems with no brand in them",
       queued == 1 and len(items) >= 1 and not any("testwell" in i["name"].lower() or re.search(r"\bT200\b|\bB4\b", i["name"]) for i in items), [i["name"] for i in items][:6])
    n0 = c.execute("select count(*) from pain_point where tenant_id=%s", (tid,)).fetchone()[0]
    keep = items[:3]
    r = admin.rpc("accept_setup", p_tenant=t, p_step="pain_points", p_proposal={"items": keep})
    c.rollback()
    n1 = c.execute("select count(*) from pain_point where tenant_id=%s", (tid,)).fetchone()[0]
    ok(G, "only the pain points the admin kept are added", r[0] == 200 and n1 - n0 == len(keep), (r, n0, n1))
    queued, _ = run_queued("onboard.searches")
    qs = [x[0] for x in c.execute("select q from search_query where tenant_id=%s and route='pain' and active", (tid,)).fetchall()]
    ok(G, "the searches are written from the pain points, with no brand in them", queued == 1 and len(qs) >= 5 and not any("testwell" in q.lower() for q in qs) and step("searches").get("state") == "accepted", (queued, len(qs)))
    ok(G, "a user who is not an admin cannot start the paid search for places", said(user.rpc("start_setup", p_tenant=t, p_step="places"), "only an admin"))
    # ---- confirming a whole document
    G2 = "documents"
    docs = [d for d in (admin.rpc("unverified_by_document", p_tenant=t)[1] or []) if isinstance(d, dict) and d.get("waiting")]
    ok(G2, "the admin sees which documents have facts waiting", len(docs) >= 1, docs)
    if docs:
        d = docs[0]
        ok(G2, "a user without the permission cannot confirm a document", said(user.rpc("confirm_document", p_document=d["document_id"]), "not allowed"))
        ok(G2, "the agency must say on whose word it confirms a document", said(agency.rpc("confirm_document", p_document=d["document_id"], p_on_word_of=""), "on whose word"))
        disputed = c.execute("select count(*) from fact where tenant_id=%s and status='disputed'", (tid,)).fetchone()[0]
        r = admin.rpc("confirm_document", p_document=d["document_id"])
        c.rollback()
        left = c.execute("""select count(distinct f.id) from fact f join fact_source s on s.fact_id=f.id where s.document_id=%s and f.status='draft'
                            and coalesce(f.check_result,'ok') in ('ok','relabelled','unclear')""", (d["document_id"],)).fetchone()[0]
        ok(G2, "the admin confirms every waiting fact from one document in one step", r[0] == 200 and r[1].get("verified") == d["waiting"] and left == 0, (r, left))
        ok(G2, "facts in a contradiction were not confirmed with it", c.execute("select count(*) from fact where tenant_id=%s and status='disputed'", (tid,)).fetchone()[0] == disputed and disputed >= 2)
    ok(G, "none of this spent on searches", not c.execute("select 1 from spend where job_id=%s and provider='dataforseo'", (ctx.job_id,)).fetchone())


def screens(sess, ok):
    """Open every page and tab of the app, signed in as the test admin, in a real browser. The page is served from this
    machine with the same two files the live site serves; that they are the same is checked first."""
    import requests
    from playwright.sync_api import sync_playwright
    app = HERE.parent / "app"
    js = (app / "app.js").read_text().replace("__SUPABASE_URL__", db.SUPA_URL).replace("__SUPABASE_KEY__", pub_key())
    try:
        live = requests.get("https://app.verocontext.com/app.js", timeout=30).text
        ok("screens", "the live site serves the code being tested", hashlib.sha256(live.encode()).hexdigest() == hashlib.sha256(js.encode()).hexdigest(), "the deployed app.js differs from the repository: deploy, or commit")
    except Exception as e:
        ok("screens", "the live site answers", False, type(e).__name__)

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            p = self.path.split("?")[0]
            body, ct = ((app / "index.html").read_text(), "text/html") if p == "/" else (js, "application/javascript") if p == "/app.js" else ((HERE.parent / "site" / "favicon.svg").read_text(), "image/svg+xml") if p == "/favicon.svg" else ("", "text/plain")
            self.send_response(200 if body else 404); self.send_header("content-type", ct + "; charset=utf-8"); self.end_headers(); self.wfile.write(body.encode())
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % srv.server_address[1]
    errs, seen, empty = [], [], []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)[:160])); pg.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        pg.goto(base + "#access_token=%s&refresh_token=%s&expires_in=3600" % (sess["access_token"], sess["refresh_token"]))
        pg.wait_for_selector(".side-nav .nav-item", timeout=30000)
        ok("screens", "the test admin lands in its own company", "Testwell" in pg.locator(".co").inner_text(), pg.locator(".co").inner_text())
        try:
            pg.wait_for_function("document.querySelector('.pane') && /Things to do/.test(document.querySelector('.pane').innerText)", timeout=20000)   # the page fills in after its figures arrive
        except Exception:
            pass
        home = pg.locator(".pane").inner_text()
        ok("screens", "the first page is Home, with things to do and where things stand", "Things to do" in home and "Where things stand" in home, home[:80])
        head = pg.locator(".side-nav .nav-item.head").first; subs = pg.locator(".side-nav .nav-item.sub:visible").count()
        head.click(); shut = pg.locator(".side-nav .nav-item.sub:visible").count(); head.click()
        ok("screens", "a heading in the left menu folds its pages away and brings them back", shut < subs and pg.locator(".side-nav .nav-item.sub:visible").count() == subs, "%d then %d" % (subs, shut))
        n = pg.locator(".side-nav .nav-item:not(.head)").count()
        for i in range(n):
            item = pg.locator(".side-nav .nav-item:not(.head)").nth(i); name = " ".join(item.inner_text().split())[:40]
            item.click(); pg.wait_for_timeout(1800)
            tabs = pg.locator(".pane .subtabs .subtab").count()
            for t in range(max(tabs, 1)):
                if tabs:
                    pg.locator(".pane .subtabs .subtab").nth(t).click(); pg.wait_for_timeout(1300)
                text = pg.locator(".pane").inner_text()
                label = name + ((" / " + " ".join(pg.locator(".pane .subtabs .subtab").nth(t).inner_text().split())[:30]) if tabs else "")
                seen.append(label)
                if len(text.strip()) < 40 or "could not be loaded" in text or "Loading\u2026" == text.strip()[-8:]:
                    empty.append(label)
        pg.goto(base + "#/prompt-tracking"); pg.wait_for_timeout(2500); picker = pg.locator("#vc-line-picker").inner_text() if pg.locator("#vc-line-picker").count() else ""
        ok("screens", "the Prompt tracking overview shows the product lines that can be followed in depth, each with a tick box", "Product lines followed in depth" in picker and pg.locator("#vc-line-picker input[type=checkbox]").count() >= 2, picker[:160])
        pg.goto(base + "#/billing"); pg.wait_for_timeout(2000); bill = pg.locator(".pane").inner_text()
        ok("screens", "the Billing page shows the plan and use against each limit", "Your plan" in bill and "What you use" in bill and "Product lines" in bill, bill[:160])
        for extra in ("#/help", "#/people", "#/settings", "#/billing"):
            pg.goto(base + extra); pg.wait_for_timeout(1500); seen.append(extra)
            if len(pg.locator(".pane").inner_text().strip()) < 40:
                empty.append(extra)
        pg.set_viewport_size({"width": 390, "height": 800}); wide = []
        pg.goto(base + "#/home"); pg.wait_for_timeout(1200); folded = pg.locator(".side-nav .nav-item:visible").count()
        pg.locator(".nav-toggle").click(); pg.wait_for_timeout(300)
        ok("screens", "on a phone the menu is one button, and opens", folded == 0 and pg.locator(".side-nav .nav-item:visible").count() > 5, "%d shown before the button" % folded)
        for route in ("#/", "#/forum-list", "#/product-pages", "#/pain-points-and-benefits/heard", "#/prompt-tracking", "#/prompt-coverage", "#/prompt-sources", "#/who-is-named", "#/what-is-said", "#/content-planner", "#/guidance-pages"):
            pg.goto(base + route); pg.wait_for_timeout(1500)
            if pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                wide.append(route)
        b.close()
    srv.shutdown()
    ok("screens", "every page and tab opened (%d)" % len(seen), len(seen) >= 12 and not empty, empty or seen)
    ok("screens", "no error in the browser", not errs, errs[:4])
    ok("screens", "nothing runs off the side on a phone", not wide, wide)
    return len(seen)


@handler("selftest.run")
def run(ctx):
    if ctx.tenant.get("slug") != SLUG:
        raise jobs.Refuse("the self-test only ever runs on its own made-up company")
    ok = Checks()
    if not ctx.args.get("checks_only"):                     # looking again costs nothing, so the cap does not apply
        ctx.check_cap(0.6)
    try:
        if not ctx.args.get("checks_only"):                 # checks_only: look again at what the last run left, at no cost
            chain(ctx, ok)
        else:
            ctx.c.execute("update article set dirty_at=null, dirty_why='' where tenant_id=%s", (ctx.tid,)); ctx.c.commit()
    except Exception as e:
        if isinstance(e, jobs.Refuse):
            raise
        ctx.c.rollback()
        ok("chain", "the chain ran to the end", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    try:                                                    # a fixed handful of AI answers, so the AI answers page is opened with something in it. No engine is asked.
        ctx.c.execute("delete from answer_question where tenant_id=%s", (ctx.tid,))
        for kind, q, exp in (("fact", "What is the safe working load of the Testwell T200 Mobile Hoist?", "The Testwell T200 has a safe working load of 200 kg."), ("category", "Which hoist suits a small bedroom? I am in the UK.", "")):
            qid = ctx.c.execute("""insert into answer_question (tenant_id, kind, question, expected, importance, importance_why, search_query, search_volume, heard, score,
                                   entity_id) values (%s,%s,%s,%s,5,'a fixture, not a real reading','hoist weight limit',20,2,9,
                                   (select id from entity where tenant_id=%s and slug='testwell-t200')) returning id""", (ctx.tid, kind, q, exp, ctx.tid)).fetchone()[0]
            for eng, v, txt in (("chatgpt", "wrong", "It can lift 250 kg."), ("perplexity", "right", "200 kg.")):
                ctx.c.execute("""insert into answer_run (tenant_id, question_id, engine, model, locale, answer, verdict, verdict_note, named, cited)
                                 values (%s,%s,%s,'fixture','GB',%s,%s,'a fixture',true,false)""", (ctx.tid, qid, eng, txt, v if kind == "fact" else None))
        ctx.c.commit()
    except Exception as e:
        ctx.c.rollback(); ok("data", "the AI answers fixture could be written", False, db.scrub(str(e))[:160])
    try:                                                    # a small fixed plan, so the Content Planner is opened with something in it and a decision can be made on it
        ctx.c.execute("delete from content_cluster where tenant_id=%s", (ctx.tid,))
        kid = ctx.c.execute("insert into content_cluster (tenant_id, slug, name, head_term, head_volume) values (%s,'mobile-hoists','Mobile hoists','mobile hoist',880) returning id", (ctx.tid,)).fetchone()[0]
        ctx.c.execute("insert into content_group (tenant_id, entity_id, cluster_id, type) select tenant_id, id, %s, 'mobile hoist' from entity where tenant_id=%s and kind='product'", (kid, ctx.tid))
        for kind, title, owns, st, url in (("howto", "How to choose a mobile hoist", "how to choose a mobile hoist", "proposed", None), ("pillar", "Mobile hoists", "mobile hoist", "exists", "https://example.test/hoists/")):
            ctx.c.execute("""insert into content_plan (tenant_id, cluster_id, kind, slug, title, owns, volume, questions, heard, facts, exists_url, why, score, status)
                             values (%s,%s,%s,%s,%s,%s,20,'[{"q": "which hoist fits a small room", "n": 2}]',2,30,%s,'a fixture, not a real proposal',4,%s)""", (ctx.tid, kid, kind, kind + "-fixture", title, owns, url, st))
        # a short run uses up one proposed customer problem each time it confirms one; when none is left, one is put back so the check has a row
        if not ctx.c.execute("select 1 from product_point where tenant_id=%s and status='proposed' limit 1", (ctx.tid,)).fetchone():
            ctx.c.execute("""update product_point set status='proposed', reason='', on_word_of='', decided_by=null, decided_at=null
                             where id=(select id from product_point where tenant_id=%s and status='confirmed' order by decided_at limit 1)""", (ctx.tid,))
            ctx.c.execute("update article set dirty_at=null, dirty_why='' where tenant_id=%s", (ctx.tid,))
        ctx.c.commit()
    except Exception as e:
        ctx.c.rollback(); ok("data", "the Content Planner fixture could be written", False, db.scrub(str(e))[:160])
    n_screens = 0
    for name, fn in (("data", lambda: data_checks(ctx.c, ctx.tid, ok)), ("signed in", lambda: screens(signed_in(ctx.c, ctx.tid, ok), ok))):
        try:
            n_screens = fn() or 0
        except Exception as e:
            ctx.c.rollback()
            ok(name, "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    try:
        billing_checks(ctx.tid, ok)
    except Exception as e:
        ok("billing", "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    try:
        signup_checks(ok)
    except Exception as e:
        ok("sign-up", "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    try:                                                    # the loop a client lives in: a decision marks a page, the page is rebuilt, the approved copy stays
        c = ctx.c
        waiting = c.execute("select count(*) from article where tenant_id=%s and dirty_at is not null and dirty_why like 'a customer problem%%'", (ctx.tid,)).fetchone()[0]
        ok("loop", "confirming a customer problem marked its page as waiting", waiting >= 1)
        before = c.execute("select md5(approved_md), approved_version from article where tenant_id=%s and slug='ctx-product-testwell-b4'", (ctx.tid,)).fetchone()
        if not ctx.args.get("checks_only"):
            n, summary, problems = jobs.HANDLERS["context.rebuild"](ctx); c.commit()
            ok("loop", "the waiting page was rebuilt", n >= 1 and not problems and not c.execute("select 1 from article where tenant_id=%s and dirty_at is not null", (ctx.tid,)).fetchone(), (summary, problems))
            ok("loop", "the confirmed problem is still on its page", c.execute("select count(*) from product_point where tenant_id=%s and status='confirmed'", (ctx.tid,)).fetchone()[0] >= 1)
        after = c.execute("select md5(approved_md), approved_version from article where tenant_id=%s and slug='ctx-product-testwell-b4'", (ctx.tid,)).fetchone()
        ok("loop", "the approved copy of the approved page was not changed by the rebuild", before == after and after[0] is not None, (before, after))
    except Exception as e:
        ctx.c.rollback()
        ok("loop", "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    if not ctx.args.get("checks_only"):
        try:
            setup_checks(ctx, ok)
        except Exception as e:
            ctx.c.rollback()
            ok("set-up", "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    bad, by = ok.failed(), {}
    for g, _n, good, _d in ok.rows:
        by.setdefault(g, [0, 0]); by[g][0] += good; by[g][1] += 1
    summary = "%d of %d checks passed (%s); %d screens opened; spent $%.2f" % (len(ok.rows) - len(bad), len(ok.rows), ", ".join("%s %d/%d" % (g, a, b) for g, (a, b) in by.items()), n_screens, ctx.spent)
    ctx.c.execute("update tenant set settings = settings || %s::jsonb where id=%s", (json.dumps({"selftest": {"at": str(__import__("datetime").datetime.utcnow())[:16], "passed": len(ok.rows) - len(bad), "of": len(ok.rows),
                  "failed": [{"group": g, "check": n, "detail": d} for g, n, _g, d in bad]}}), ctx.tid))
    ctx.c.commit()
    if bad:
        raise RuntimeError(summary + ". FAILED: " + "; ".join("%s (%s)" % (n, d) if d else n for _g, n, _ok, d in bad)[:700])
    return len(ok.rows), summary, []


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["setup"]:
        setup()
    elif a[:1] == ["run"]:
        sys.exit(subprocess.call([sys.executable, str(HERE / "jobs.py"), "run", SLUG, "selftest.run"]))
    elif a[:1] == ["check"]:
        sys.exit(subprocess.call([sys.executable, str(HERE / "jobs.py"), "run", SLUG, "selftest.run", '{"checks_only": true}']))
    else:
        sys.exit(__doc__)
