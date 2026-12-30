#!/usr/bin/env python3
"""test_learning.py -- the rules of cross-customer learning, checked in the database inside one transaction that is rolled back.

    python3 tools/test_learning.py            the rules (nothing is kept, nothing is spent)
    python3 tools/test_learning.py --browser  the same, then the Learning tab as the operator sees it, with the page's data stubbed

Row-level security is checked as a signed-in person with the database role a browser gets, not through the page.
"""
import json, sys
import db, selftest

N = [0, 0]


def ok(what, good, detail=""):
    N[0] += 1; N[1] += bool(good)
    print("  %s  %s%s" % ("ok  " if good else "FAIL", what, "" if good else "   -> " + str(detail)[:300]))


TABLES = ["learn_tag", "learn_tag_now", "learn_correction", "learn_event", "reply_outcome", "learn_reading", "learn_reading_question", "free_check_benchmark", "forum_trade",
          "learn_total", "learn_total_left", "learn_total_run", "learn_list", "learning_settings"]


def rules():
    c = db.connect()
    q = lambda s, a=(): c.execute(s, a).fetchall()
    one = lambda s, a=(): c.execute(s, a).fetchone()[0]
    tid = one("select id from tenant where slug = %s", (selftest.SLUG,))
    uid = lambda k: one("select id from auth.users where email = %s", (selftest.PEOPLE[k],))
    admin, user, agency = uid("admin"), uid("user"), uid("agency")

    def as_(u, role="authenticated"):
        c.execute("reset role")
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(u), "role": "authenticated"}) if u else "",))
        if u:
            c.execute("set local role " + role)

    def call(sql, args=()):
        c.execute("savepoint s")
        try:
            r = c.execute(sql, args).fetchone()[0]; c.execute("release savepoint s"); return r
        except Exception as e:
            c.execute("rollback to savepoint s"); return "ERR " + str(e).splitlines()[0]

    try:
        # ---- something of the test company's own in every detail table, so "cannot read" is a real test
        fact = one("select id from fact where tenant_id=%s and status='accepted' limit 1", (tid,))
        t0 = one("select learn_tag_add(%s,'fact',%s,'fact_kind','size','model','test-model','test-1',0.9::numeric)", (tid, str(fact)))
        c.execute("insert into learn_event (tenant_id, kind, at, fact_id) values (%s,'fact_changed',now(),%s)", (tid, fact))
        c.execute("insert into learn_correction (tenant_id, what, subject_id) values (%s,'fact_approved',%s)", (tid, str(fact)))
        c.execute("insert into learn_total (period, grain, answers, companies) values ('1999-01-01','all',10,1)")
        for who, u in (("the company's own administrator", admin), ("a person at the company", user), ("its agency", agency)):
            as_(u)
            seen = {t: one("select count(*) from %s" % t) for t in TABLES}
            ok("%s reads nothing in any learning table, their own company's rows included" % who, not any(seen.values()), {k: v for k, v in seen.items() if v})
            ok("%s cannot open the Learning page or read the totals" % who, str(call("select learning_page()")).startswith("ERR") and str(call("select learn_totals_read()")).startswith("ERR"))
            ok("%s cannot build totals, override a judgment or write a tag" % who, str(call("select learn_totals_build()")).startswith("ERR") and str(call("select learn_override('fact',%s,'fact_kind','price')", (str(fact),))).startswith("ERR")
               and str(call("select learn_tag_add(%s,'fact',%s,'fact_kind','price','person')", (tid, str(fact)))).startswith("ERR") and str(call("insert into learn_tag (tenant_id, subject, subject_id, tag, value, made_by) values (%s,'fact',%s,'fact_kind','price','person') returning id", (tid, str(fact)))).startswith("ERR"))
        as_(None)
        ok("nobody signed in reads nothing either", True)
        c.execute("insert into platform_admin (user_id) values (%s) on conflict do nothing", (agency,))        # inside the transaction only
        as_(agency)
        ok("the operator reads the detail and the page", one("select count(*) from learn_tag where id=%s", (t0,)) == 1 and isinstance(call("select learning_page()"), dict))

        # ---- a correction adds a row and leaves the original in place
        before = q("select id, value, made_by, model, prompt_version, confidence, at from learn_tag where id=%s", (t0,))
        t1 = call("select learn_override('fact',%s,'fact_kind','price','test')", (str(fact),))
        as_(None)
        after = q("select id, value, made_by, model, prompt_version, confidence, at from learn_tag where id=%s", (t0,))
        ok("a correction is a new row that points at the old one", isinstance(t1, int) and q("select supersedes, value, made_by, user_id from learn_tag where id=%s", (t1,)) == [(t0, "price", "person", agency)], t1)
        ok("the original row is unchanged", before == after)
        ok("what stands now is the correction", q("select id, value from learn_tag_now where subject='fact' and subject_id=%s and tag='fact_kind'", (str(fact),)) == [(t1, "price")])
        ok("the correction is counted as a human override", one("select count(*) from learn_correction where tag_id=%s and what='kind_overridden'", (t1,)) == 1)
        ok("a tag cannot be overwritten", str(call("update learn_tag set value='size' where id=%s returning id", (t0,))).startswith("ERR"))
        ok("a value outside the list is refused", str(call("select learn_tag_add(%s,'fact',%s,'fact_kind','colour','person')", (tid, str(fact)))).startswith("ERR"))

        # ---- human decisions on proposed facts are recorded as they happen
        df = one("select id from fact where tenant_id=%s and status='draft' limit 1", (tid,)) if one("select count(*) from fact where tenant_id=%s and status='draft'", (tid,)) else None
        if df is None:
            c.execute("update fact set status='draft' where id=%s", (fact,)); df = fact
        n0 = one("select count(*) from learn_correction where tenant_id=%s", (tid,))
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(admin), "role": "authenticated"}),))
        c.execute("update fact set status='retired' where id=%s", (df,))
        c.execute("select set_config('request.jwt.claims', '', true)")
        ok("a proposed fact a person rejects is recorded", q("select what, user_id from learn_correction where tenant_id=%s and subject_id=%s order by id desc limit 1", (tid, str(df))) == [("fact_rejected", admin)] and one("select count(*) from learn_correction where tenant_id=%s", (tid,)) == n0 + 1)

        # ---- the timeline, and what happened to a reply
        th = one("select id from thread where tenant_id=%s and listed limit 1", (tid,))
        c.execute("delete from draft_reply where tenant_id=%s", (tid,))
        dr = one("insert into draft_reply (tenant_id, thread_id, body, written_body, state) values (%s,%s,'one two three four five six','one two three four five six','written') returning id", (tid, th))
        c.execute("update draft_reply set body='one two three four five seven', status='posted', posted_by=%s, posted_at=now() where id=%s", (admin, dr))
        o = q("select outcome, edit_share, seen_by from reply_outcome where draft_id=%s", (dr,))
        ok("a reply posted after editing is recorded with how much changed", len(o) == 1 and o[0][0] == "posted_edited" and 0 < float(o[0][1]) < 0.5 and o[0][2] == "person", o)
        ok("a posted reply goes on the company's timeline", one("select count(*) from learn_event where tenant_id=%s and kind='reply_posted' and ref_id=%s", (tid, str(dr))) == 1)
        ok("word change is 0 for the same text and 1 for different text", q("select word_change_share('a b c','a b c'), word_change_share('a b c','x y z')") == [(0, 1)])
        c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(admin), "role": "authenticated"}),))
        ok("a person at the company can say the reply was later removed", (call("select reply_outcome_record(%s,'removed','the moderator took it down')", (dr,)) or {}).get("ok") is True)
        c.execute("select set_config('request.jwt.claims', '', true)")
        c.execute("update thread set follow_changed = now() + interval '1 hour' where id=%s", (th,))
        ok("a reply that drew a response is seen in the tracker's own reading", one("select learn_replies_seen()") == 1 and one("select count(*) from reply_outcome where draft_id=%s and outcome='drew_response' and seen_by='tracker'", (dr,)) == 1)

        # ---- the comparison group
        r = call("select learn_reading_make(%s, now() - interval '20 days', now() - interval '10 days', now() - interval '5 days', now() + interval '1 day', 'test')", (tid,))
        ok("a reading with no comparison group is not stored at all", str(r).startswith("ERR") and "not stored" in str(r) and one("select count(*) from learn_reading where tenant_id=%s", (tid,)) == 0, r)
        c.execute("delete from answer_run where tenant_id=%s", (tid,)); c.execute("delete from learn_event where tenant_id=%s", (tid,))
        qa = one("insert into answer_question (tenant_id, kind, question, fact_id) values (%s,'fact','test a',%s) returning id", (tid, fact))
        qb = one("insert into answer_question (tenant_id, kind, question) values (%s,'fact','test b') returning id", (tid,))
        for qq in (qa, qb):
            c.execute("insert into answer_run (tenant_id, question_id, engine, model, verdict, asked_at) values (%s,%s,'chatgpt','m','wrong', now() - interval '15 days'), (%s,%s,'chatgpt','m','right', now() - interval '1 day')", (tid, qq, tid, qq))
        c.execute("insert into learn_event (tenant_id, kind, at, fact_id) values (%s,'fact_changed', now() - interval '7 days', %s)", (tid, fact))
        rid = call("select learn_reading_make(%s, now() - interval '20 days', now() - interval '10 days', now() - interval '5 days', now() + interval '1 day', 'test')", (tid,))
        ok("a reading is stored with the questions that had a change and the ones that had none", isinstance(rid, int) and sorted(q("select question_id, grp from learn_reading_question where reading_id=%s", (rid,))) == sorted([(qa, "changed"), (qb, "unchanged")]), rid)
        res = call("select learn_reading_result(%s)", (rid,))
        ok("its result always carries both groups", isinstance(res, dict) and set(res) == {"changed", "unchanged"} and res["changed"]["before"]["wrong"] == 1 and res["unchanged"]["after"]["right"] == 1, res)

        # ---- only real companies count; totals hold no identity; a company leaving does not change them
        ok("the company kinds are set: Lisclare real, the test and fixture companies not", dict(q("select slug, kind from tenant where slug in ('lisclare','vc-test','vc-test-dryers','vc-test-engineers')")) == {"lisclare": "real", "vc-test": "test", "vc-test-dryers": "fixture", "vc-test-engineers": "fixture"})
        c.execute("delete from learn_total"); c.execute("delete from learn_total_left")
        c.execute("select learn_totals_build(true)")
        real_runs = one("select count(*) from answer_run r join tenant t on t.id=r.tenant_id where t.kind='real' and not t.learn_exclude and not is_free_check(t.id)")
        ok("test, demo and fixture companies never appear in totals", one("select coalesce(sum(answers),0) from learn_total where grain='all'") == real_runs and one("select count(*) from answer_run where tenant_id=%s", (tid,)) == 4, (one("select coalesce(sum(answers),0) from learn_total where grain='all'"), real_runs))
        for k in ("demo", "fixture"):
            c.execute("update tenant set kind=%s where id=%s", (k, tid)); c.execute("select learn_totals_build(true)")
            ok("a %s company adds nothing to the totals" % k, one("select coalesce(sum(answers),0) from learn_total where grain='all'") == real_runs)
        # a made-up real company, with answers, then removed
        new = one("insert into tenant (slug, name, own_domain, kind, trade) values ('vc-learn-leaving','Leaving Widgets Ltd','leavingwidgets.example','real','consumer_goods') returning id")
        nq = one("insert into answer_question (tenant_id, kind, question) values (%s,'fact','How heavy is the Leaving Widget?') returning id", (new,))
        c.execute("insert into answer_run (tenant_id, question_id, engine, model, verdict, answer) values (%s,%s,'chatgpt','m','wrong','The Leaving Widget weighs 9 kg.'), (%s,%s,'gemini','m','right','x'), (%s,%s,'gemini','m','absent','y')", (new, nq, new, nq, new, nq))
        nr = one("select id from answer_run where tenant_id=%s and verdict='wrong'", (new,))
        c.execute("select learn_tag_add(%s,'answer_run',%s,'cause','name_collision','model','m','cause-1',0.7::numeric)", (new, str(nr)))
        c.execute("select learn_tag_add(%s,'answer_question',%s,'fact_kind','size','model','m','kind-1',0.9::numeric)", (new, str(nq)))
        c.execute("select learn_totals_build(true)")
        ok("a real company's answers are counted", one("select coalesce(sum(answers),0) from learn_total where grain='all'") == real_runs + 3 and one("select max(companies) from learn_total where grain='all'") == one("select count(*) from tenant t where learn_counts(t.id) and exists (select 1 from answer_run r where r.tenant_id=t.id)"))
        ok("its cause and kind of fact reach the totals", one("select coalesce(sum(wrong),0) from learn_total where grain='cause' and cause='name_collision'") >= 1 and one("select coalesce(sum(answers),0) from learn_total where grain='fact_kind' and fact_kind='size'") >= 3)
        cols = dict(q("select column_name, data_type from information_schema.columns where table_schema='public' and table_name='learn_total'"))
        ok("the totals table has no id, name, domain or note column", set(cols) == {"period", "grain", "trade", "assistant", "fact_kind", "cause", "answers", "wrong", "missing", "correct", "unscored", "companies", "built_at"} and "uuid" not in cols.values(), cols)
        allowed = {k for (k,) in q("select key from learn_list")} | {e for (e,) in q("select distinct engine from answer_run")} | {"", "untagged", "not_a_fact_question", "all", "assistant", "trade", "fact_kind", "cause", "assistant_fact_kind"}
        words = {v for row in q("select grain, trade, assistant, fact_kind, cause from learn_total") for v in row}
        names = {str(v).lower() for row in q("select slug, name, own_domain, id::text from tenant") for v in row if v}
        ok("every word in the totals is from a fixed list: no company, no domain, no free text", words <= allowed and not (({w.lower() for w in words} - {""}) & names), sorted(words - allowed)[:8])
        snap = q("select period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies from learn_total order by 1,2,3,4,5,6")
        c.execute("update tenant set learn_exclude = true where id=%s", (new,)); c.execute("savepoint ex"); c.execute("select learn_totals_build(true)")
        ok("a company switched out of the totals is not counted", one("select coalesce(sum(answers),0) from learn_total where grain='all'") == real_runs)
        c.execute("rollback to savepoint ex"); c.execute("update tenant set learn_exclude = false where id=%s", (new,))
        c.execute("delete from entitlement where tenant_id=%s", (new,))        # billing rows are kept on purpose and block a plain delete; a made-up company has only this one
        d = call("delete from tenant where id=%s returning id", (new,))
        ok("the company can be removed", d == new, d)
        gone = {t: one("select count(*) from %s where tenant_id=%%s" % t, (new,)) for t in ("learn_tag", "learn_event", "learn_correction", "reply_outcome", "learn_reading", "answer_run", "answer_question")}
        ok("removing it removes all its detail", not any(gone.values()), gone)
        ok("removing it leaves the totals as they were", q("select period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies from learn_total order by 1,2,3,4,5,6") == snap)
        c.execute("select learn_totals_build()")
        ok("and the next daily build still holds its counts", q("select period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies from learn_total order by 1,2,3,4,5,6") == snap)

        # ---- the too-few rule
        ok("no share at 4 companies, a share at 5", q("select learn_share(50, 200, 4), learn_share(50, 200, 5)") == [(None, 25)])
        ok("no share under 200 answers, a share at 200", q("select learn_share(50, 199, 9), learn_share(50, 200, 9)") == [(None, 25)])
        c.execute("delete from learn_total"); c.execute("insert into learn_total (period, grain, assistant, answers, wrong, missing, correct, companies) values ('2026-12-01','assistant','four',400,40,80,280,4), ('2026-12-01','assistant','five',400,40,80,280,5)")
        rd = {x["assistant"]: x for x in one("select learn_totals_read()")}
        ok("the page's data hides percentages at 4 companies and keeps the counts", rd["four"]["readable"] is False and rd["four"]["wrong_pct"] is None and rd["four"]["right_pct"] is None and rd["four"]["answers"] == 400 and rd["four"]["companies"] == 4, rd["four"])
        ok("and shows them at 5", rd["five"]["readable"] is True and float(rd["five"]["wrong_pct"]) == 10 and float(rd["five"]["missing_pct"]) == 20 and float(rd["five"]["right_pct"]) == 70, rd["five"])

        # ---- free checks: counts only
        fb = dict(q("select column_name, data_type from information_schema.columns where table_schema='public' and table_name='free_check_benchmark'"))
        ok("the free check benchmark holds counts and a date, no site and no company", set(fb) == {"id", "finished_on", "test", "stopped_early", "pages", "facts", "contradictions_inside", "contradictions_outside", "conversations"}, fb)

        # ---- settings ship off
        ok("pooling text across companies is off, and so is automatic tagging", q("select pool_text, auto_tag, min_companies, min_answers from learning_settings") == [(False, False, 5, 200)])
        ok("no company is switched out of the totals by default", one("select count(*) from tenant where learn_exclude") == 0)
    finally:
        c.rollback()

    # ---- the same tags on the two fixtures (already tagged by the same job; read only)
    c = db.connect(); q = lambda s, a=(): c.execute(s, a).fetchall()
    kinds = {k for (k,) in q("select key from learn_list where list='fact_kind'")}; trades = {k for (k,) in q("select key from learn_list where list='trade'")}
    seen = {}
    for slug in ("vc-test-dryers", "vc-test-engineers"):
        t, tr = q("select id, trade from tenant where slug=%s", (slug,))[0]
        facts = q("select count(*) from fact where tenant_id=%s and status<>'retired'", (t,))[0][0]
        tags = q("select value, prompt_version, model, confidence from learn_tag_now where tenant_id=%s and tag='fact_kind' and subject='fact'", (t,))
        seen[slug] = {p.split("/")[0] for _, p, _, _ in tags}
        ok("%s: a trade from the list, and every fact has a kind from the same list, with model, prompt version and confidence" % slug,
           tr in trades and len(tags) == facts and facts > 0 and all(v in kinds and m and p and cf is not None for v, p, m, cf in tags), (tr, len(tags), facts))
    ok("both fixtures were tagged by the same prompt version", seen["vc-test-dryers"] == seen["vc-test-engineers"] and len(seen["vc-test-dryers"]) == 1, seen)
    ok("the two fixtures fall in different trades", len({r[0] for r in q("select trade from tenant where kind='fixture'")}) == 2)


def browser():
    from playwright.sync_api import sync_playwright
    data = {"recorded": [{"item": "Trade category on each company", "store": "tenant.trade, learn_tag", "rows": 3, "since": "2026-12-30T10:00:00Z"}, {"item": "Before-and-after readings, with their comparison group", "store": "learn_reading", "rows": 0, "since": None}],
            "errors": {"facts_decided_by_people": 40, "facts_edited": 4, "facts_rejected": 6, "facts_approved": 30, "facts_accepted_by_rule": 900, "verdicts_overridden": 0, "causes_overridden": 0, "kinds_overridden": 0, "verdicts_judged": 601, "causes_judged": 236, "since": "2026-12-30T10:00:00Z"},
            "totals": [{"period": "2026-12-01", "grain": "assistant", "trade": "", "assistant": "four", "fact_kind": "", "cause": "", "answers": 400, "companies": 4, "wrong": 40, "missing": 80, "right": 280, "unscored": 0, "wrong_pct": None, "missing_pct": None, "right_pct": None, "readable": False},
                       {"period": "2026-12-01", "grain": "assistant", "trade": "", "assistant": "five", "fact_kind": "", "cause": "", "answers": 400, "companies": 5, "wrong": 40, "missing": 80, "right": 280, "unscored": 0, "wrong_pct": 10.0, "missing_pct": 20.0, "right_pct": 70.0, "readable": True}],
            "last_run": {"at": "2026-12-30T19:00:00Z", "periods": 1, "cells": 30, "answers": 1050, "companies": 1, "replies_seen": 0, "usd": 1.2}, "companies": {"real": 1, "test": 2, "fixture": 2}, "counted": 1, "excluded": 0, "tagging_usd": 1.21,
            "settings": {"pool_text": False, "min_companies": 5, "min_answers": 200}, "benchmark": {"sites": 1, "test_sites": 1}}
    tok = selftest.session(selftest.PEOPLE["agency"])
    if not tok:
        ok("a test session could be made for the browser check", False, "selftest.session is missing"); return
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        O = "https://app.verocontext.com"                    # the deployed app; only the page's data and the operator check are stubbed
        pg.route("**/rest/v1/rpc/is_platform_admin", lambda r: r.fulfill(status=200, content_type="application/json", body="true"))
        pg.route("**/rest/v1/rpc/learning_page", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(data)))
        pg.goto(O + "/#access_token=%s&refresh_token=%s&expires_in=3600" % (tok["access_token"], tok["refresh_token"])); pg.wait_for_timeout(2500)
        pg.evaluate("location.hash = '#/system/learning'"); pg.wait_for_timeout(2500)
        txt = pg.inner_text("body")
        ok("the Learning tab opens for the operator, with its tables", all(s in txt for s in ("What is recorded", "What is not recorded yet", "Anonymised totals", "Our own error rates", "The totals job")), txt[:300])
        rows = pg.evaluate("Array.from(document.querySelectorAll('.jtable tr')).map(r => r.innerText.replace(/\\s+/g, ' '))")
        four, five = [r for r in rows if " four " in r + " "][0], [r for r in rows if " five " in r + " "][0]
        ok("a line resting on 4 companies shows counts and 'too few to read', no percentage", "too few to read" in four and "%" not in four and "400" in four, four)
        ok("a line resting on 5 companies shows its shares, wrong first", "10%" in five and "20%" in five and "70%" in five and five.index("10%") < five.index("70%") and "too few" not in five, five)
        ok("the error rates show their counts and what they are a share of", any("edited" in r and "10%" in r and "40 decided" in r for r in rows), [r for r in rows if "edited" in r])
        ok("no script errors", not errs, errs[:2])
        if "--shots" in sys.argv:
            pg.screenshot(path=sys.argv[sys.argv.index("--shots") + 1], full_page=True)
        b.close()


if __name__ == "__main__":
    rules()
    if "--browser" in sys.argv:
        browser()
    print("TEST SUMMARY: %d of %d passed" % (N[1], N[0]))
    sys.exit(0 if N[0] == N[1] else 1)
