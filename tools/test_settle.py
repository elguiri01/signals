#!/usr/bin/env python3
"""test_settle.py -- try resolve_conflict() on the real database as each kind of person, then roll everything back."""
import json, pathlib, sys, uuid
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import db
MIG = pathlib.Path(__file__).parent.parent / "supabase/migrations/20261224090000_settle.sql"
c = db.connect(); results = []


class Undo(Exception):
    pass


def run(name, who, choice, note, want, probe=None):
    """Each case starts from the same untouched contradiction and is undone afterwards."""
    got, detail = "ok", ""
    try:
        with c.transaction():
            if who:
                c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(who), "role": "authenticated"}),)); c.execute("set local role authenticated")
            c.execute("select resolve_conflict(%s,%s,%s)", (conf, choice, note))
            c.execute("reset role"); c.execute("set constraints all immediate")
            if probe:
                detail = probe()
            raise Undo()
    except Undo:
        pass
    except Exception as e:
        got, detail = "refused", str(e).splitlines()[0][:100]
    finally:
        c.execute("reset role")
    good = got == want[0] and (len(want) == 1 or detail == want[1])
    results.append((good, name, got, detail))


def state():
    a = c.execute("select status::text from fact where id=%s", (fa,)).fetchone()[0]; b = c.execute("select status::text from fact where id=%s", (fb,)).fetchone()[0]
    q = c.execute("select status::text from question where id=%s", (q_id,)).fetchone()[0]; n = c.execute("select count(*) from answer where question_id=%s", (q_id,)).fetchone()[0]
    done = c.execute("select resolved_at is not null from fact_conflict where id=%s", (conf,)).fetchone()[0]
    new = c.execute("select status::text || ':' || statement from fact where tenant_id=%s and id not in (%s,%s)", (co, fa, fb)).fetchall()
    return f"a={a} b={b} question={q} answers={n} settled={done}" + (f" new={new[0][0]}" if new else "")


with c.transaction(force_rollback=True):
    if not c.execute("select to_regprocedure('public.resolve_conflict(uuid,text,text)')").fetchone()[0]:
        c.execute(MIG.read_text()); print("migration applied inside the test transaction")
    AG, AD, ANS, NONE = (uuid.uuid4() for _ in range(4))
    ag = c.execute("insert into agency (slug, name) values ('t-ag','T') returning id").fetchone()[0]
    c.execute("insert into agency_member (agency_id, user_id) values (%s,%s)", (ag, AG))
    co = c.execute("insert into tenant (slug, name, agency_id) values ('t-co','T',%s) returning id", (ag,)).fetchone()[0]
    c.execute("insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (co, AD))
    c.execute("insert into member (tenant_id, user_id, can_answer) values (%s,%s,true)", (co, ANS))
    c.execute("insert into member (tenant_id, user_id, can_verify) values (%s,%s,true)", (co, NONE))
    doc = c.execute("insert into document (tenant_id, kind, title, body, content_hash) values (%s,'note','t','b','h') returning id", (co,)).fetchone()[0]
    ent = c.execute("insert into entity (tenant_id, kind, name, slug, status) values (%s,'product','Bed','bed','active') returning id", (co,)).fetchone()[0]
    fa = c.execute("insert into fact (tenant_id, entity_id, statement, status) values (%s,%s,'It is 218 cm long.','disputed') returning id", (co, ent)).fetchone()[0]
    fb = c.execute("insert into fact (tenant_id, entity_id, statement, status) values (%s,%s,'It is 216 cm long.','disputed') returning id", (co, ent)).fetchone()[0]
    for f in (fa, fb):
        c.execute("insert into fact_source (tenant_id, fact_id, document_id, quote) values (%s,%s,%s,'q')", (co, f, doc))
    q_id = c.execute("insert into question (tenant_id, origin, body) values (%s,'conflict','218 or 216?') returning id", (co,)).fetchone()[0]
    conf = c.execute("insert into fact_conflict (tenant_id, fact_a, fact_b, question_id) values (%s,%s,%s,%s) returning id", (co, fa, fb, q_id)).fetchone()[0]

    run("agency person settles it", AG, "a", "", ("refused",))
    run("member without the answer switch settles it", NONE, "a", "", ("refused",))
    run("not signed in (service) settles it", None, "a", "", ("refused",))
    run("admin: A is right", AD, "a", "", ("ok", "a=verified b=retired question=answered answers=1 settled=True"), state)
    run("admin: B is right", AD, "b", "", ("ok", "a=retired b=verified question=answered answers=1 settled=True"), state)
    run("user with answer only: A is right (stands, but not verified)", ANS, "a", "", ("ok", "a=draft b=retired question=answered answers=1 settled=True"), state)
    run("admin: both are right", AD, "both", "short and standard versions", ("ok", "a=draft b=draft question=answered answers=1 settled=True"), state)
    run("admin: neither, with the right answer", AD, "neither", "It is 220 cm long.", ("ok", "a=retired b=retired question=answered answers=1 settled=True new=verified:It is 220 cm long."), state)
    run("user with answer only: neither, with the right answer", ANS, "neither", "It is 220 cm long.", ("ok", "a=retired b=retired question=answered answers=1 settled=True new=draft:It is 220 cm long."), state)
    run("admin: neither, without saying what is right", AD, "neither", "  ", ("refused",))
    run("admin: an unknown choice", AD, "c", "", ("refused",))
    c.execute("update fact_conflict set resolved_at=now() where id=%s", (conf,))
    run("admin: settles one already settled", AD, "a", "", ("refused",))

bad = [r for r in results if not r[0]]
for good, name, got, detail in results:
    print(("PASS " if good else "FAIL ") + name + f"  [{got}: {detail}]")
print(f"\nTEST SUMMARY: {len(results) - len(bad)} of {len(results)} passed; everything rolled back")
sys.exit(1 if bad else 0)
