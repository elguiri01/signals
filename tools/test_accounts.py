#!/usr/bin/env python3
"""test_accounts.py -- prove the three-level access rules on the real database, then roll everything back.

    python3 tools/test_accounts.py

Applies supabase/migrations/20261223100000_accounts.sql first if it is not applied yet (inside the same
transaction, so a failure leaves the database untouched), creates two test companies, an agency and five people,
and tries the things each person should and should not be able to do. Nothing it writes is kept.
"""
import json, pathlib, sys, uuid
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import db

MIG = pathlib.Path(__file__).parent.parent / "supabase/migrations/20261223100000_accounts.sql"
c = db.connect()
results = []


def as_user(uid):
    c.execute("reset role")
    if uid == "service":
        c.execute("select set_config('request.jwt.claims', '', true)"); return
    if uid == "anon":
        c.execute("select set_config('request.jwt.claims', '', true)"); c.execute("set local role anon"); return
    c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(uid), "role": "authenticated"}),))
    c.execute("set local role authenticated")


class Undo(Exception):
    pass


def check(name, who, sql, args=(), want="ok", rows=None):
    """Each check runs alone and is undone, so no check can pass because of what an earlier one left behind.
    want 'ok': the statement runs. want 'refused': it raises, or (with rows=0) it silently touches nothing.
    rows=N: it must touch or return exactly N rows."""
    got, detail, n = "ok", "", None
    try:
        with c.transaction():
            as_user(who)
            cur = c.execute(sql, args)
            n = cur.rowcount if cur.description is None else len(cur.fetchall())
            c.execute("reset role")
            c.execute("set constraints all immediate")
            raise Undo()
    except Undo:
        pass
    except Exception as e:
        got, detail = "refused", str(e).splitlines()[0][:110]
    finally:
        c.execute("reset role")
    if want == "refused":
        good = got == "refused" or (rows == 0 and n == 0)
        if not good:
            detail = f"it was allowed ({n} rows)"
        elif got == "ok":
            got, detail = "refused", "no rows touched"
    else:
        good = got == "ok" and (rows is None or n == rows)
        if got == "ok" and not good:
            detail = f"{n} rows, wanted {rows}"
    results.append((good, name, got if good else "wrong: " + got, detail))


with c.transaction(force_rollback=True):
    if not c.execute("select to_regclass('public.agency')").fetchone()[0]:
        c.execute(MIG.read_text()); print("migration applied inside the test transaction")
    AG, AD, U1, U2, OUT, UNCONF = (uuid.uuid4() for _ in range(6))
    for u, mail, conf in ((AG, "ag@test.invalid", True), (AD, "ad@test.invalid", True), (U1, "u1@test.invalid", True),
                          (U2, "u2@test.invalid", True), (OUT, "out@test.invalid", True), (UNCONF, "unconf@test.invalid", False)):
        c.execute("insert into auth.users (id, email, email_confirmed_at) values (%s,%s,%s)", (u, mail, "now" if conf else None))
    agency = c.execute("insert into agency (slug, name) values ('test-agency','Test Agency') returning id").fetchone()[0]
    c.execute("insert into agency_member (agency_id, user_id, is_admin) values (%s,%s,true)", (agency, AG))
    co = c.execute("insert into tenant (slug, name, agency_id) values ('test-co','Test Co',%s) returning id", (agency,)).fetchone()[0]
    solo = c.execute("insert into tenant (slug, name) values ('solo-co','Solo Co') returning id").fetchone()[0]
    c.execute("insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (co, AD))
    c.execute("insert into member (tenant_id, user_id, can_answer) values (%s,%s,true)", (co, U1))
    c.execute("insert into member (tenant_id, user_id) values (%s,%s)", (co, U2))
    doc = c.execute("insert into document (tenant_id, kind, title, body, content_hash) values (%s,'note','t','b','h') returning id", (co,)).fetchone()[0]
    ent = c.execute("insert into entity (tenant_id, kind, name, slug, status) values (%s,'product','Thing','thing','active') returning id", (co,)).fetchone()[0]
    fact = c.execute("insert into fact (tenant_id, entity_id, statement) values (%s,%s,'The Thing is blue.') returning id", (co, ent)).fetchone()[0]
    c.execute("insert into fact_source (tenant_id, fact_id, document_id, quote) values (%s,%s,%s,'blue')", (co, fact, doc))
    q = c.execute("insert into question (tenant_id, origin, body, why_asked) values (%s,'staff','What colour?','test') returning id", (co,)).fetchone()[0]
    com = c.execute("insert into community (tenant_id, place, access) values (%s,'forum.test.invalid','feed') returning id", (co,)).fetchone()[0]
    th = [c.execute("insert into thread (tenant_id, community_id, url, title) values (%s,%s,%s,'t') returning id", (co, com, f"https://forum.test.invalid/{i}")).fetchone()[0] for i in range(3)]
    art = c.execute("insert into article (tenant_id, entity_id, slug, title) values (%s,%s,'a','A') returning id", (co, ent)).fetchone()[0]
    sfact = c.execute("insert into entity (tenant_id, kind, name, slug, status) values (%s,'product','Other','other','active') returning id", (solo,)).fetchone()[0]

    ANS = "insert into answer (tenant_id, question_id, body, answered_by) values (%s,%s,'Blue.',%s)"
    VER = "update fact set status='verified', verified_by=%s, verified_at=now() where id=%s"
    MARK = "insert into mark (tenant_id, thread_id, status, reason, marked_by) values (%s,%s,%s,'off topic',%s)"

    # --- the rules themselves, tried through the service (no signed-in user): triggers must hold here too
    check("service: agency person cannot be added as a company member", "service", "insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (co, AG), "refused")
    check("service: company member cannot join the agency that looks after it", "service", "insert into agency_member (agency_id, user_id) values (%s,%s)", (agency, U1), "refused")
    check("service: answer recorded for the agency person", "service", ANS, (co, q, AG), "refused")
    check("service: answer recorded for a member without the answer switch", "service", ANS, (co, q, U2), "refused")
    check("service: answer recorded for a member with the answer switch", "service", ANS, (co, q, U1), "ok")
    check("service: fact verified in the name of a member without the verify switch", "service", VER, (U1, fact), "refused")
    check("service: fact verified in the name of the agency person", "service", VER, (AG, fact), "refused")
    check("service: fact verified in the name of the company admin", "service", VER, (AD, fact), "ok")
    check("service: article approved in the name of a member without the approve switch", "service", "update article set status='approved', approved_by=%s where id=%s", (U1, art), "refused")
    check("service: thread marked commented in the agency person's name", "service", MARK, (co, th[0], "commented", AG), "refused")

    # --- signed in as the agency person
    check("agency: sees the company it looks after", AG, "select 1 from tenant where id=%s", (co,), rows=1)
    check("agency: does not see a company it does not look after", AG, "select 1 from tenant where id=%s", (solo,), rows=0)
    check("agency: reads the client's facts", AG, "select 1 from fact where tenant_id=%s", (co,), rows=1)
    check("agency: adds a fact for the client", AG, "insert into fact (tenant_id, entity_id, statement) values (%s,%s,'The Thing is heavy.')", (co, ent), "ok")
    check("agency: answers a question as itself", AG, ANS, (co, q, AG), "refused")
    check("agency: answers a question in the admin's name", AG, ANS, (co, q, AD), "refused")
    check("agency: verifies a fact in the admin's name", AG, VER, (AD, fact), "refused")
    check("agency: verifies a fact as itself", AG, VER, (AG, fact), "refused")
    check("agency: approves an article in the admin's name", AG, "update article set status='approved', approved_by=%s where id=%s", (AD, art), "refused")
    check("agency: sorts a thread as not relevant", AG, MARK, (co, th[1], "not_relevant", AG), "ok")
    check("agency: marks a thread as commented", AG, MARK, (co, th[2], "commented", AG), "refused")
    check("agency: invites a user to the client company", AG, "insert into invite (tenant_id, email, can_answer, invited_by) values (%s,'new@test.invalid',true,%s)", (co, AG), "ok")
    check("agency: makes itself a member of the client company", AG, "insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (co, AG), "refused")
    check("agency: moves the company to no agency directly", AG, "update tenant set agency_id=null where id=%s", (co,), "refused")

    # --- signed in as the company admin
    check("admin: answers a question", AD, ANS, (co, q, AD), "ok")
    check("admin: verifies a fact", AD, VER, (AD, fact), "ok")
    check("admin: approves an article", AD, "update article set status='approved', approved_by=%s where id=%s", (AD, art), "ok")
    check("admin: sets a user's switches", AD, "update member set can_verify=true where tenant_id=%s and user_id=%s", (co, U2), rows=1)
    check("admin: invites a user", AD, "insert into invite (tenant_id, email, can_engage, invited_by) values (%s,'keith@test.invalid',true,%s)", (co, AD), "ok")
    check("admin: removes a user", AD, "delete from member where tenant_id=%s and user_id=%s", (co, U2), rows=1)
    check("admin: marks a thread as commented", AD, MARK, (co, th[2], "commented", AD), "ok")
    check("admin: attaches the company to another agency directly", AD, "update tenant set agency_id=null where id=%s", (co,), "refused")
    check("admin: cannot see the agency's own people", AD, "select 1 from agency_member", (), rows=0)

    # --- signed in as a user with only the answer switch
    check("user (answer only): answers a question", U1, ANS, (co, q, U1), "ok")
    check("user (answer only): answers in the admin's name", U1, ANS, (co, q, AD), "refused")
    check("user (answer only): verifies a fact", U1, VER, (U1, fact), "refused", rows=0)
    check("user (answer only): edits a fact", U1, "update fact set statement='x' where id=%s", (fact,), "refused", rows=0)
    check("user (answer only): marks a thread", U1, MARK, (co, th[0], "not_relevant", U1), "refused")
    check("user (answer only): gives itself admin", U1, "update member set is_admin=true where user_id=%s", (U1,), "refused", rows=0)
    check("user (answer only): invites someone", U1, "insert into invite (tenant_id, email, invited_by) values (%s,'x@test.invalid',%s)", (co, U1), "refused")
    check("user (answer only): reads the company's facts", U1, "select 1 from fact where tenant_id=%s", (co,), rows=1)

    # --- signed in as a user with no switches
    check("user (no switches): reads", U2, "select 1 from question where tenant_id=%s", (co,), rows=1)
    check("user (no switches): answers a question", U2, ANS, (co, q, U2), "refused")

    # --- outsiders, invitations, self-run companies
    check("outsider: sees no company", OUT, "select 1 from tenant", (), rows=0)
    check("outsider: sees no facts", OUT, "select 1 from fact", (), rows=0)
    check("not signed in: sees no facts", "anon", "select 1 from fact", (), rows=0)
    check("not signed in: cannot accept invitations", "anon", "select accept_invites()", (), "refused")
    c.execute("insert into invite (tenant_id, email, is_admin) values (%s,'out@test.invalid',true)", (solo,))
    c.execute("insert into invite (tenant_id, email, is_admin) values (%s,'unconf@test.invalid',true)", (solo,))
    c.execute("insert into invite (tenant_id, email, is_admin) values (%s,'ag@test.invalid',true)", (co,))
    check("invited person with an unconfirmed email gains nothing", UNCONF, "select accept_invites() where accept_invites() = 0", (), rows=1)
    check("agency person invited into its own client gains nothing", AG, "select 1 where accept_invites() = 0", (), rows=1)
    as_user(OUT); n = c.execute("select accept_invites()").fetchone()[0]; seen = len(c.execute("select 1 from tenant where id=%s", (solo,)).fetchall()); c.execute("reset role")
    results.append((n == 1 and seen == 1, "invited person signs in, accepts, and sees the company without an agency", "ok" if n == 1 and seen == 1 else "wrong", f"accepted {n}, sees {seen}"))
    check("self-run company: its admin invites a colleague", OUT, "insert into invite (tenant_id, email, can_answer, invited_by) values (%s,'col@test.invalid',true,%s)", (solo, OUT), "ok")
    c.execute("insert into member (tenant_id, user_id) values (%s,%s)", (solo, U2))
    check("self-run company: cannot lose its last admin", "service", "delete from member where tenant_id=%s and user_id=%s", (solo, OUT), "refused")
    check("agency: changes a client user's switches", AG, "update member set can_engage=true where tenant_id=%s and user_id=%s", (co, U2), rows=1)
    check("self-run company: the agency cannot see it", AG, "select 1 from entity where tenant_id=%s", (solo,), rows=0)

bad = [r for r in results if not r[0]]
for good, name, got, detail in results:
    print(("PASS " if good else "FAIL ") + name + ("" if good and got != "refused" else f"  [{got}{': ' + detail if detail else ''}]"))
print(f"\nTEST SUMMARY: {len(results) - len(bad)} of {len(results)} passed; everything rolled back")
print("agency table exists after the test:", bool(db.connect().execute("select to_regclass('public.agency')").fetchone()[0]))
sys.exit(1 if bad else 0)
