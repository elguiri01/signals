#!/usr/bin/env python3
"""test_pages.py -- pages that follow their facts, sign-off, and heard problems, against the real database.
Everything happens in one transaction that is rolled back. Costs nothing.   python3 tools/test_pages.py [COMPANY]
"""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db, context

c = db.connect(); ok = bad = 0


def check(name, cond, extra=""):
    global ok, bad
    ok += bool(cond); bad += not cond
    print("  %s  %s%s" % ("ok  " if cond else "FAIL", name, (" -- " + str(extra)[:200]) if extra and not cond else ""))


def refused(sql, args, word):
    try:
        with c.transaction():
            c.execute(sql, args)
        return False, "it was allowed"
    except Exception as e:
        return word in str(e), str(e)


def who(uid):
    c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": str(uid), "role": "authenticated"}) if uid else "",))


slug = sys.argv[1] if len(sys.argv) > 1 else "lisclare"
tid = c.execute("select id from tenant where slug=%s", (slug,)).fetchone()[0]
agent = c.execute("select g.user_id from agency_member g join tenant t on t.agency_id=g.agency_id where t.id=%s limit 1", (tid,)).fetchone()[0]
c.execute("update tenant set agency_may_confirm=true where id=%s", (tid,))
aid, eid, aslug, title, body, ver = c.execute("""select a.id, a.entity_id, a.slug, a.title, a.body_md, a.version from article a where a.tenant_id=%s and a.slug like 'ctx-product-%%'
                                                 and (select count(*) from article_fact af where af.article_id=a.id) > 5 order by a.slug limit 1""", (tid,)).fetchone()
c.execute("update article set dirty_at=null, dirty_why='', approved_md=null, approved_version=null, placed_version=null, status='draft', approved_by=null, approved_agency=null where id=%s", (aid,))
art = lambda cols: c.execute("select %s from article where id=%%s" % cols, (aid,)).fetchone()
page = lambda: dict(zip(("differs", "withdrawn", "dirty_why", "approved_version", "placed_version"), c.execute("select differs, withdrawn, dirty_why, approved_version, placed_version from context_pages(%s) where id=%s", (tid, aid)).fetchone()))
print("page under test:", title)

who(None)
check("someone not signed in cannot approve", *refused("select approve_page(%s, 'x')", (aid,), "not allowed"))
who(agent)
check("the agency must say on whose word", *refused("select approve_page(%s, '')", (aid,), "on whose word"))
v = c.execute("select approve_page(%s, 'Keith, test')", (aid,)).fetchone()[0]
a = art("approved_md = body_md, approved_version, status::text, approved_agency, approved_word, cardinality(approved_fact_ids)")
check("approving freezes a copy of the page as it stands", a[0] and a[1] == ver == v and a[2] == "approved" and a[3] == agent and a[4] == "Keith, test" and a[5] > 5, a)
check("the approval is kept in the history", c.execute("select count(*) from article_version where article_id=%s and version=%s", (aid, v)).fetchone()[0] == 1)
check("an approved page that has not changed is up to date", page()["differs"] is False and page()["withdrawn"] == 0, page())

fid, st = c.execute("select f.id, f.statement from fact f join article_fact af on af.fact_id=f.id where af.article_id=%s and f.status in ('accepted','verified') limit 1", (aid,)).fetchone()
c.execute("update fact set statement = statement || ' (changed)' where id=%s", (fid,))
check("changing a fact marks the page as waiting", art("dirty_at is not null, dirty_why") == (True, "a fact was changed"), art("dirty_at, dirty_why"))
check("the approved copy is not touched", art("approved_md")[0] == body)
check("a waiting page cannot be approved", *refused("select approve_page(%s, 'Keith')", (aid,), "waiting to be rebuilt"))

used = [r[0] for r in c.execute("select fact_id from article_fact where article_id=%s", (aid,)).fetchall()]
context.save(c, tid, aslug, title, body.replace("## Specification", "## Specification\n\nA new line."), eid, used)
a = art("dirty_at is null, version, approved_md = body_md, approved_version")
check("a rebuild clears the wait and bumps the version, leaving the approved copy", a[0] and a[1] == ver + 1 and a[2] is False and a[3] == ver, a)
check("the screen is told a newer version is waiting", page()["differs"] is True)
import re
context.save(c, tid, aslug, title, re.sub(r"Built \d+ \w+ \d{4} from", "Built 1 January 2030 from", art("body_md")[0]), eid, used)
check("a rebuild that changes only the date is not a new version", art("version")[0] == ver + 1, art("version"))

c.execute("update fact set status='draft', accepted_at=null, verified_at=null, verified_by=null, agency_confirmed_by=null where id=%s", (fid,))
check("a fact withdrawn from under the approved copy is counted", page()["withdrawn"] == 1, page())
check("and the page waits again", art("dirty_why")[0] == "a fact no longer stands", art("dirty_why"))
c.execute("update article set dirty_at=null where id=%s", (aid,))

c.execute("select mark_page_placed(%s, true)", (aid,))
check("the company can record which version is on its website", art("placed_version, status::text") == (ver, "published"), art("placed_version, status::text"))
c.execute("select approve_page(%s, 'Keith, test')", (aid,))
a = art("approved_version, placed_version, status::text")
check("approving the newer version shows the website copy is behind", a == (ver + 1, ver, "published"), a)
check("two approvals are in the history", c.execute("select count(*) from article_version where article_id=%s", (aid,)).fetchone()[0] == 2)
c.execute("select mark_page_placed(%s, false)", (aid,))
check("taking it off the website returns it to approved", art("placed_version, status::text") == (None, "approved"))

pp = c.execute("select id from product_point where tenant_id=%s and entity_id=%s and status='proposed' limit 1", (tid, eid)).fetchone()
if pp:
    c.execute("select decide_product_point(%s, 'reject', 'not ours', 'Keith')", (pp[0],))
    check("rejecting a customer problem marks its page as waiting", art("dirty_why")[0] == "a customer problem on the page was rejected", art("dirty_why"))
c.execute("update job set state='cancelled' where tenant_id=%s and kind='context.rebuild' and state in ('queued','running')", (tid,))   # rolled back with the rest
r1 = c.execute("select request_rebuild(%s)", (tid,)).fetchone()[0]; r2 = c.execute("select request_rebuild(%s)", (tid,)).fetchone()[0]
check("a rebuild can be asked for, once at a time", (r1, r2) == ("asked for", "already asked for"), (r1, r2))

h = c.execute("select id from heard_problem where tenant_id=%s and pain_point_id is null and n_threads>0 order by n_threads desc limit 1", (tid,)).fetchone()
if h:
    n0 = c.execute("select count(*) from thread t join thread_problem tp on tp.thread_id=t.id where tp.problem_id=%s and t.pain_point_id is null", (h[0],)).fetchone()[0]
    check("a new pain point needs a name", *refused("select decide_heard_problem(%s, 'adopt', 'x', 'Keith')", (h[0],), "8 to 120"))
    check("the agency must say on whose word here too", *refused("select decide_heard_problem(%s, 'reject', '', '')", (h[0],), "on whose word"))
    c.execute("select decide_heard_problem(%s, 'adopt', 'A test pain point from a heard problem', 'Keith')", (h[0],))
    pid = c.execute("select pain_point_id from heard_problem where id=%s", (h[0],)).fetchone()[0]
    moved = c.execute("select count(*) from thread t join thread_problem tp on tp.thread_id=t.id where tp.problem_id=%s and t.pain_point_id=%s", (h[0], pid)).fetchone()[0]
    check("a heard problem can become a pain point, and its conversations move under it", pid is not None and moved == n0 > 0 and c.execute("select status::text from pain_point where id=%s", (pid,)).fetchone()[0] == "active", (pid, moved, n0))
h = c.execute("select id from heard_problem where tenant_id=%s and pain_point_id is not null and status='heard' limit 1", (tid,)).fetchone()
if h:
    c.execute("select decide_heard_problem(%s, 'reject', 'not ours', 'Keith')", (h[0],))
    gone = not any(x["id"] == str(h[0]) for x in c.execute("select heard_problems(%s)", (tid,)).fetchone()[0])
    c.execute("select decide_heard_problem(%s, 'reset', '', '')", (h[0],))
    check("a rejected heard problem leaves the list, and can be put back", gone and c.execute("select status from heard_problem where id=%s", (h[0],)).fetchone()[0] == "heard")
c.rollback()
print("TEST SUMMARY: %d of %d passed; everything rolled back" % (ok, ok + bad))
sys.exit(1 if bad else 0)
