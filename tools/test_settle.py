#!/usr/bin/env python3
"""test_settle.py -- the verification policy, confirming facts and settling contradictions, tried on the real
database as each kind of person under each policy, then rolled back. Applies the policy migration inside the
test transaction if it is not applied yet."""
import json, pathlib, sys, uuid
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import db
MIG = pathlib.Path(__file__).parent.parent / "supabase/migrations/20261224150000_website_specs.sql"
c = db.connect(); results = []


class Undo(Exception):
    pass


def run(name, who, sql, args, want, probe=None, preset="standard"):
    """Each case starts from the same state, under the named policy, and is undone afterwards."""
    got, detail = "ok", ""
    try:
        with c.transaction():
            c.execute("update tenant set verify_preset=%s where id=%s", (preset, co))
            if who:
                c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(who), "role": "authenticated"}),)); c.execute("set local role authenticated")
            r = c.execute(sql, args); out = r.fetchone() if r.description else None
            c.execute("reset role"); c.execute("set constraints all immediate")
            detail = probe() if probe else (str(out[0]) if out else "")
            raise Undo()
    except Undo:
        pass
    except Exception as e:
        got, detail = "refused", str(e).splitlines()[0][:95]
    finally:
        c.execute("reset role")
    good = got == want[0] and (len(want) == 1 or detail == want[1])
    results.append((good, name, got, detail))


def st(*ids):
    return " ".join(c.execute("select status::text || coalesce('/by-agency:' || nullif(on_word_of,''), '') from fact where id=%s", (i,)).fetchone()[0] for i in ids)


def conflict_state():
    q = c.execute("select status::text from question where id=%s", (q_id,)).fetchone()[0]
    a = c.execute("select count(*), count(answered_by), count(recorded_by_agency) from answer where question_id=%s", (q_id,)).fetchone()
    new = c.execute("select status::text || ':' || statement from fact where tenant_id=%s and id not in %s", (co, known)).fetchall() if False else \
          c.execute("select status::text || ':' || statement from fact where tenant_id=%s and not (id = any(%s))", (co, list(known))).fetchall()
    return f"a,b={st(fa, fb)} question={q} answers={a[0]} member={a[1]} agency={a[2]}" + (f" new={new[0][0]}" if new else "")


with c.transaction(force_rollback=True):
    if not c.execute("select 1 from information_schema.columns where table_name='fact' and column_name='accepted_on'").fetchone():
        c.execute(MIG.read_text()); print("migration applied inside the test transaction")
    AG, AD, ANS, VER, VER2 = (uuid.uuid4() for _ in range(5))
    ag = c.execute("insert into agency (slug, name) values ('t-ag','T') returning id").fetchone()[0]
    c.execute("insert into agency_member (agency_id, user_id) values (%s,%s)", (ag, AG))
    co = c.execute("insert into tenant (slug, name, agency_id) values ('t-co','T',%s) returning id", (ag,)).fetchone()[0]
    c.execute("insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (co, AD))
    c.execute("insert into member (tenant_id, user_id, can_answer) values (%s,%s,true)", (co, ANS))
    c.execute("insert into member (tenant_id, user_id, can_verify) values (%s,%s,true)", (co, VER))
    c.execute("insert into member (tenant_id, user_id, can_verify) values (%s,%s,true)", (co, VER2))
    page = c.execute("insert into document (tenant_id, kind, title, body, content_hash) values (%s,'page','web','b','h1') returning id", (co,)).fetchone()[0]
    pdf = c.execute("insert into document (tenant_id, kind, title, body, content_hash) values (%s,'pdf','brochure','b','h2') returning id", (co,)).fetchone()[0]
    ent = c.execute("insert into entity (tenant_id, kind, name, slug, status) values (%s,'product','Bed','bed','active') returning id", (co,)).fetchone()[0]

    def fact(text, kind, doc, status="draft"):
        f = c.execute("insert into fact (tenant_id, entity_id, statement, status, kind) values (%s,%s,%s,%s,%s) returning id", (co, ent, text, status, kind)).fetchone()[0]
        if doc:
            c.execute("insert into fact_source (tenant_id, fact_id, document_id, quote) values (%s,%s,%s,'q')", (co, f, doc))
        return f
    f_stmt = fact("We install beds.", "company_statement", page)
    f_spec_pdf = fact("It carries 250 kg.", "specification", pdf)
    f_spec_web = fact("It is 90 cm wide.", "specification", page)
    f_other = fact("Check it weekly.", "other", pdf)
    f_ext = fact("The standard requires 6 tests.", "external", pdf)
    f_none = fact("Unclassified thing.", None, pdf)
    fa = fact("It is 218 cm long.", "specification", pdf, "disputed"); fb = fact("It is 216 cm long.", "specification", page, "disputed")
    q_id = c.execute("insert into question (tenant_id, origin, body) values (%s,'conflict','218 or 216?') returning id", (co,)).fetchone()[0]
    conf = c.execute("insert into fact_conflict (tenant_id, fact_a, fact_b, question_id) values (%s,%s,%s,%s) returning id", (co, fa, fb, q_id)).fetchone()[0]
    known = (f_stmt, f_spec_pdf, f_spec_web, f_other, f_ext, f_none, fa, fb)
    order = (f_stmt, f_spec_pdf, f_spec_web, f_other, f_ext, f_none, fa, fb)
    AP = "select apply_policy(%s)"

    # --- what each policy accepts: statement, spec from PDF, spec from web only, other, external, unclassified, the two in a contradiction
    run("standard policy accepts statements and specifications, not advice", None, AP, (co,), ("ok", "accepted accepted accepted draft draft draft disputed disputed"), lambda: st(*order))
    run("a specification found only on the website is marked as such", None, AP, (co,), ("ok", "document website"), lambda: " ".join(c.execute("select accepted_on from fact where id=%s", (i,)).fetchone()[0] for i in (f_spec_pdf, f_spec_web)))
    run("light policy accepts everything sourced, except external and disputed", None, AP, (co,), ("ok", "accepted accepted accepted accepted draft draft disputed disputed"), lambda: st(*order), "light")
    run("strict policy accepts nothing", None, AP, (co,), ("ok", "draft draft draft draft draft draft disputed disputed"), lambda: st(*order), "strict")
    c.execute("""create function pg_temp.tighten(t uuid) returns void language plpgsql as $f$
                 begin perform apply_policy(t); update tenant set verify_preset='strict' where id=t; perform apply_policy(t); end $f$""")
    run("tightening from light to strict returns accepted facts to unverified", None, "select pg_temp.tighten(%s)", (co,), ("ok", "draft draft draft draft draft draft disputed disputed"), lambda: st(*order), "light")
    run("admin applies the policy", AD, AP, (co,), ("ok",))
    run("agency applies the policy", AG, AP, (co,), ("ok",))
    run("ordinary user applies the policy", ANS, AP, (co,), ("refused",))
    run("someone marks a fact accepted directly", AD, "update fact set status='accepted' where id=%s", (f_other,), ("refused",))

    # --- confirming one fact
    CF = "select confirm_fact(%s,%s)"
    run("member with verify confirms a fact", VER, CF, (f_other, ""), ("ok", "verified"), lambda: st(f_other))
    run("member without verify confirms a fact", ANS, CF, (f_other, ""), ("refused",))
    run("agency confirms without saying on whose word", AG, CF, (f_other, " "), ("refused",))
    run("agency confirms on Keith's word", AG, CF, (f_other, "Keith, call of 21 December"), ("ok", "verified/by-agency:Keith, call of 21 December"), lambda: st(f_other))
    run("agency confirms under a strict policy", AG, CF, (f_other, "Keith"), ("refused",), None, "strict")
    run("strict: first of two people confirms", VER, CF, (f_other, ""), ("ok", "confirmed by 1 of 2"), None, "strict")
    run("strict: the same person cannot count twice", VER, "select confirm_fact(%s,'') from (select confirm_fact(%s,'')) z", (f_other, f_other), ("ok", "confirmed by 1 of 2"), None, "strict")
    run("strict: a direct edit cannot skip the second person", VER, "update fact set status='verified', verified_by=%s, verified_at=now() where id=%s", (VER, f_other), ("refused",), None, "strict")
    run("a fact in a contradiction cannot be confirmed", AD, CF, (fa, ""), ("refused",))

    # --- settling a contradiction
    RC = "select resolve_conflict(%s,%s,%s,%s)"
    run("admin: A is right", AD, RC, (conf, "a", "", ""), ("ok", "a,b=verified retired question=answered answers=1 member=1 agency=0"), conflict_state)
    run("user with answer only: B is right (stands, not verified)", ANS, RC, (conf, "b", "", ""), ("ok", "a,b=retired draft question=answered answers=1 member=1 agency=0"), conflict_state)
    run("agency, no word given", AG, RC, (conf, "a", "", ""), ("refused",))
    run("agency on Keith's word: A is right", AG, RC, (conf, "a", "", "Keith, call"), ("ok", "a,b=verified/by-agency:Keith, call retired question=answered answers=1 member=0 agency=1"), conflict_state)
    run("agency under a strict policy", AG, RC, (conf, "a", "", "Keith"), ("refused",), None, "strict")
    run("admin: both are right", AD, RC, (conf, "both", "two versions", ""), ("ok", "a,b=draft draft question=answered answers=1 member=1 agency=0"), conflict_state)
    run("agency: neither, with the right answer", AG, RC, (conf, "neither", "It is 220 cm long.", "Donna, email"), ("ok", "a,b=retired retired question=answered answers=1 member=0 agency=1 new=verified:It is 220 cm long."), conflict_state)
    run("admin: neither, without saying what is right", AD, RC, (conf, "neither", " ", ""), ("refused",))
    run("strict: admin settles; the winner waits for a second person", AD, RC, (conf, "a", "", ""), ("ok", "a,b=draft retired question=answered answers=1 member=1 agency=0"), conflict_state, "strict")
    run("not signed in", None, RC, (conf, "a", "", ""), ("refused",))

bad = [r for r in results if not r[0]]
for good, name, got, detail in results:
    print(("PASS " if good else "FAIL ") + name + f"  [{got}: {detail}]")
print(f"\nTEST SUMMARY: {len(results) - len(bad)} of {len(results)} passed; everything rolled back")
sys.exit(1 if bad else 0)
