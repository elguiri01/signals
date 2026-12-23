#!/usr/bin/env python3
"""accounts.py -- set up agencies, companies and invitations from the droplet (the service side).

    python3 tools/accounts.py list
    python3 tools/accounts.py agency SLUG "Name"                     create an agency
    python3 tools/accounts.py attach COMPANY_SLUG AGENCY_SLUG|none   say which agency looks after a company
    python3 tools/accounts.py invite EMAIL --agency SLUG [--admin]
    python3 tools/accounts.py invite EMAIL --company SLUG [--admin] [--answer] [--verify] [--engage] [--approve] [--name "Keith"]

    python3 tools/accounts.py accounts                               make sure every open invitation has a sign-in account

An invitation becomes a membership when that person signs in with that address (accept_invites() in the database).
This tool sends no email. Addresses are stored lower-case and are never printed in full by `list`.
"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import db


def mask(e):
    name, _, dom = e.partition("@")
    return name[:2] + "***@" + dom


def one(c, sql, args, what):
    r = c.execute(sql, args).fetchone()
    if not r:
        sys.exit(f"ABORT: no {what}")
    return r[0]


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    c = db.connect()
    flag = lambda k: k in a
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    if a[0] == "list":
        for slug, name, n in c.execute("select g.slug, g.name, (select count(*) from agency_member m where m.agency_id=g.id) from agency g order by 1"):
            print(f"agency {slug} ({name}): {n} people")
        for slug, name, ag, n, adm in c.execute("""select t.slug, t.name, coalesce(g.slug, 'no agency'), (select count(*) from member m where m.tenant_id=t.id),
                                                   (select count(*) from member m where m.tenant_id=t.id and m.is_admin) from tenant t left join agency g on g.id=t.agency_id order by 1"""):
            print(f"company {slug} ({name}): {ag}; {n} people, {adm} admin")
        for e, to, adm, acc in c.execute("""select i.email, coalesce('company ' || t.slug, 'agency ' || g.slug), i.is_admin, i.accepted_at is not null
                                            from invite i left join tenant t on t.id=i.tenant_id left join agency g on g.id=i.agency_id order by i.created_at"""):
            print(f"invite {mask(e)} to {to}{' as admin' if adm else ''}: {'accepted' if acc else 'open'}")
    elif a[0] == "agency":
        c.execute("insert into agency (slug, name) values (%s,%s) on conflict (slug) do update set name=excluded.name", (a[1], a[2]))
        print("agency", a[1], "saved")
    elif a[0] == "attach":
        aid = None if a[2] == "none" else one(c, "select id from agency where slug=%s", (a[2],), f"agency {a[2]}")
        n = c.execute("update tenant set agency_id=%s where slug=%s", (aid, a[1])).rowcount
        print(f"{a[1]}: {'looked after by ' + a[2] if aid else 'no agency'}" if n else f"ABORT: no company {a[1]}")
    elif a[0] == "invite":
        email = a[1].strip().lower()
        if flag("--agency"):
            aid = one(c, "select id from agency where slug=%s", (opt("--agency"),), "such agency")
            c.execute("insert into invite (agency_id, email, display_name, is_admin) values (%s,%s,%s,%s)", (aid, email, opt("--name") or "", flag("--admin")))
        else:
            tid = one(c, "select id from tenant where slug=%s", (opt("--company"),), "such company")
            c.execute("""insert into invite (tenant_id, email, display_name, is_admin, can_answer, can_verify, can_engage, can_approve) values (%s,%s,%s,%s,%s,%s,%s,%s)""",
                      (tid, email, opt("--name") or "", flag("--admin"), flag("--answer"), flag("--verify"), flag("--engage"), flag("--approve")))
        c.commit()
        print("invitation recorded for", mask(email), "(no email is sent by this tool); sign-in account:", db.ensure_user(email))
    elif a[0] == "accounts":
        for (e,) in c.execute("select email from invite where accepted_at is null and expires_at > now()").fetchall():
            print(mask(e), db.ensure_user(e))
    else:
        sys.exit(__doc__)
    c.commit(); c.close()


if __name__ == "__main__":
    main()
