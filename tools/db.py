#!/usr/bin/env python3
"""db.py -- one way into the Supabase database for scripts on the droplet.

The connection string is read at runtime from the orchestrator's key file (entry "supabase", field
"db_url") and is never printed, logged or returned to a caller that prints it. Errors are scrubbed of it.

    python3 tools/db.py ping                 server version and what exists
    python3 tools/db.py dryrun FILE...       run SQL files in one transaction, then ROLL BACK: a test that
                                             leaves nothing behind
"""
import json, re, sys
KEYS = "/home/adrian/orchestrator/config/api_keys.json"


def _url():
    with open(KEYS) as f:
        e = json.load(f).get("supabase")
    if not isinstance(e, dict) or not e.get("db_url"):
        raise RuntimeError("no supabase.db_url entry in config/api_keys.json")
    return e["db_url"]


def public_key():
    """The project's publishable (anon) key: the one made to sit in browser code. None if it has not been added."""
    with open(KEYS) as f:
        e = json.load(f).get("supabase")
    e = e if isinstance(e, dict) else {}
    return e.get("publishable_key") or e.get("anon_key")


def scrub(msg):
    return re.sub(r"postgres(ql)?://\S+", "postgresql://[hidden]", str(msg))


def connect(**kw):
    import psycopg
    try:
        return psycopg.connect(_url(), connect_timeout=20, **kw)
    except Exception as e:
        raise RuntimeError("connect failed: " + scrub(e)) from None


def ping():
    with connect() as c:
        v = c.execute("select version()").fetchone()[0].split(",")[0]
        tabs = [r[0] for r in c.execute("select tablename from pg_tables where schemaname='public' order by 1")]
        try:
            mig = [r[0] for r in c.execute("select version from supabase_migrations.schema_migrations order by 1")]
        except Exception:
            c.rollback(); mig = None
        print(v)
        print(f"public tables: {len(tabs)} {tabs[:40]}")
        print("migrations applied:", mig if mig is not None else "no migrations table yet")


def dryrun(files):
    c = connect()
    try:
        for f in files:
            try:
                c.execute(open(f).read())
                print("ok      ", f)
            except Exception as e:
                d = getattr(e, "diag", None)
                print("FAILED  ", f, "|", scrub(e).strip().splitlines()[0])
                if d is not None and d.statement_position:
                    sql, pos = open(f).read(), int(d.statement_position)
                    print("   near line", sql.count("\n", 0, pos) + 1, ":", sql[max(0, pos - 80):pos + 80].replace("\n", " "))
                raise SystemExit(1)
        n = c.execute("select count(*) from pg_tables where schemaname='public'").fetchone()[0]
        print(f"all files ran; {n} public tables inside the transaction")
    finally:
        c.rollback(); c.close()
        print("rolled back: nothing was kept")


if __name__ == "__main__":
    if sys.argv[1:2] == ["ping"]: ping()
    elif sys.argv[1:2] == ["dryrun"]: dryrun(sys.argv[2:])
    else: sys.exit(__doc__)
