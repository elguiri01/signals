#!/usr/bin/env python3
"""billing.py -- who pays, what each company may hold, and the one gate every paid step passes.

    billing.py show [COMPANY]                 each company's standing: who pays, state, limits, use, cost against ceiling
    billing.py who COMPANY company|agency|nobody
    billing.py limits COMPANY key=value ...   the operator sets limits for a company billed to nobody
                                              (markets, lines, product_pages, questions_week, deep_lines,
                                              deep_answers_month, cost_ceiling_usd; "none" for no limit)
    billing.py costs                          this month's direct cost against each ceiling; tells the operator once

The gate. `standing(c, tenant)` reads our own records through the database function company_standing and never
asks Stripe. `gate(c, tenant)` raises Stopped when the company's paid work may not run. The job runner calls it
where a job starts and again before each paid call, beside the day's spending cap; the two older workers call it in
their per-company loops. A company billed to nobody always passes. A stale copy of a subscription never stops a
company: the database function keeps it running and the operator is told.

The cost ceiling never stops anything. It is a signal to us about pricing, not a limit on the customer.
"""
import datetime as dt, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import db

FREE_KINDS = ("system.", "selftest.")          # work that belongs to no customer's plan: never gated
KEYS = ("markets", "lines", "product_pages", "questions_week", "deep_lines", "deep_answers_month", "cost_ceiling_usd")


class Stopped(Exception):
    """This company's paid work may not run, for a reason to do with payment. Not a fault and not retried."""


def standing(c, tid):
    return c.execute("select company_standing(%s)", (tid,)).fetchone()[0]


def gate(c, tid):
    """Raise Stopped if this company's paid work may not run. Nothing is spent before this returns."""
    if not tid:
        return None
    st = standing(c, tid)
    if not st.get("runs"):
        raise Stopped("not run: %s. Nothing was spent. It will run again at its next scheduled time once payment is put right" % (st.get("why") or "this account is not paid up"))
    return st


def runs(c, tid):
    return bool(standing(c, tid).get("runs")) if tid else True


def tell(message):
    import alert
    return alert.send(message, "warning")


def costs(c, live=True):
    """Each company's direct cost this month against its ceiling. Past 80% and past 100% the operator is told, once
    each a month. A stale subscription copy is told once a month too. Nothing is stopped."""
    month, said, seen = dt.date.today().replace(day=1), [], 0
    for tid, name in c.execute("select id, name from tenant order by name").fetchall():
        st = standing(c, tid); seen += 1
        levels = ([st["cost_level"]] if st.get("cost_level") in ("warn", "over") else []) + (["stale"] if st.get("stale") else [])
        for lvl in levels:
            if c.execute("insert into billing_notice (tenant_id, month, level) values (%s,%s,%s) on conflict do nothing returning 1", (tid, month, lvl)).fetchone():
                if lvl == "stale":
                    said.append("%s: our copy of its subscription has not been read from Stripe since %s. It is being kept running. Check the nightly billing job." % (name, (st.get("read_at") or "it was made")[:10]))
                else:
                    top = c.execute("select step, round(sum(usd),2) from cost_line where tenant_id=%s and at >= date_trunc('month', now()) group by 1 order by 2 desc limit 3", (tid,)).fetchall()
                    said.append("%s has cost $%.2f this month against a ceiling of $%.2f (%s). Most went on: %s. Nothing is stopped: this is a pricing signal." % (
                        name, st["month_cost"], st["ceiling"], "past it" if lvl == "over" else "past %d%% of it" % round(100 * float(c.execute("select warn_at from billing_settings").fetchone()[0])),
                        ", ".join("%s $%.2f" % (s, u) for s, u in top) or "nothing recorded"))
    if live:
        c.commit()
        if said:
            tell("VeroContext billing:\n" + "\n".join("- " + s for s in said))
    return seen, "%d companies looked at; the operator was told %d thing%s" % (seen, len(said), "" if len(said) == 1 else "s"), said


def costs_job(ctx):
    """The hourly job, kind system.costs. Registered by the job runner."""
    n, summary, _said = costs(ctx.c)
    return n, summary, []


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    c = db.connect()
    one = lambda slug: (c.execute("select id from tenant where slug=%s", (slug,)).fetchone() or sys.exit("no company with that short name"))[0]
    if a[0] == "show":
        for tid, slug in c.execute("select id, slug from tenant where %s::text is null or slug=%s order by slug", (a[1] if len(a) > 1 else None, a[1] if len(a) > 1 else None)).fetchall():
            st = standing(c, tid); lim, use = st["limits"], st["use"]
            print("%-20s billed to %-8s %-11s %s%s" % (slug, st["billed_to"], st["state"], "runs" if st["runs"] else "STOPPED: " + st["why"], "  (our copy is stale)" if st["stale"] else ""))
            print("    " + ", ".join("%s %s of %s" % (k.replace("_", " "), use.get(k, "-"), lim[k] if lim.get(k) is not None else "no limit") for k in ("markets", "lines", "product_pages", "questions_week", "deep_lines")))
            print("    cost this month $%.2f of a ceiling of %s%s" % (st["month_cost"], "$%.2f" % st["ceiling"] if st["ceiling"] is not None else "none", {"over": "  PAST IT", "warn": "  nearing it"}.get(st["cost_level"], "")))
    elif a[0] == "who" and len(a) == 3:
        c.execute("update tenant set billed_to=%s where id=%s", (a[2], one(a[1]))); c.commit(); print("billed to", a[2])
    elif a[0] == "limits" and len(a) >= 3:
        tid = one(a[1])
        if c.execute("select billed_to from tenant where id=%s", (tid,)).fetchone()[0] != "nobody":
            sys.exit("this company pays: its limits come from its subscription and are not set by hand")
        sets = {}
        for kv in a[2:]:
            k, _, v = kv.partition("=")
            if k not in KEYS:
                sys.exit("no such limit: %s (one of %s)" % (k, ", ".join(KEYS)))
            sets[k] = None if v in ("none", "") else float(v) if k == "cost_ceiling_usd" else int(v)
        if any(sets.get(k) is None for k in ("deep_lines", "deep_answers_month") if k in sets):
            sys.exit("deep_lines and deep_answers_month need a number; use 0 for none")
        c.execute("insert into entitlement (tenant_id) values (%s) on conflict do nothing", (tid,))
        c.execute("update entitlement set " + ", ".join("%s=%%s" % k for k in sets) + ", source='operator', set_at=now() where tenant_id=%s", list(sets.values()) + [tid])
        c.commit(); print("set:", json.dumps(sets))
    elif a[0] == "costs":
        print("COSTS SUMMARY: " + costs(c)[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
