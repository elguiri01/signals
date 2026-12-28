#!/usr/bin/env python3
"""context_jobs.py -- job kind context.rebuild: rewrite only the pages that need it.

A page is marked as waiting (article.dirty_at) by the database when a fact about its product starts or stops
standing or is changed, or when a person rules on one of its customer problems. This rebuilds the working copy of
each waiting page, writes a first page for any product that now has enough facts, and then the company pages
(llm-info, llms.txt), whose product lists depend on them. The copy a person approved is never changed: the app then
shows that a newer version is waiting for approval. About 2 cents a page.
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from jobs import handler

MAX_PAGES = 100


@handler("context.rebuild")
def rebuild(ctx):
    import context
    c, tid = ctx.c, ctx.tid
    waiting = c.execute("select slug, dirty_why from article where tenant_id=%s and slug like 'ctx-%%' and dirty_at is not null order by dirty_at", (tid,)).fetchall()
    prods = {s[len("ctx-product-"):] for s, _ in waiting if s.startswith("ctx-product-")}
    fresh = {r[0] for r in c.execute("""select e.slug from entity e where e.tenant_id=%s and e.kind='product' and e.relation in ('own','supplied') and e.status='active'
                                         and not exists (select 1 from article a where a.tenant_id=e.tenant_id and a.slug='ctx-product-' || e.slug)
                                         and (select count(*) from fact f where f.entity_id=e.id and f.status in ('accepted','verified') and not f.internal) >= %s""", (tid, context.MIN_FACTS))}
    if ctx.args.get("all"):
        prods, todo = None, None
    elif not waiting and not fresh:
        return 0, "no page is waiting: nothing behind them has changed", []
    else:
        todo = set(sorted(prods | fresh)[:MAX_PAGES])
    n = len(todo) if todo is not None else c.execute("select count(*) from article where tenant_id=%s and slug like 'ctx-product-%%'", (tid,)).fetchone()[0]
    ctx.check_cap(n * 0.025 + 0.06)
    c.commit()
    r = context.build(ctx.tenant["slug"], todo, 0, True, with_org=True, record=False)
    for prov, usd in r["by"].items():
        if usd:
            ctx.spend(prov, usd, "%d pages rebuilt" % r["made"], units=max(1, len(r["built"])))
    faults = list(r["problems"])
    # a page that was waiting and was not rebuilt. If it really has too few facts now, say so and stop it waiting.
    # If the writer failed (a provider refused, a timeout), it stays waiting and is tried again at the next run:
    # until 27 December 2026 both cases were reported as "fewer than 10 facts" and taken off the list, which was untrue.
    for aid, title, n in c.execute("""select a.id, a.title, (select count(*) from fact f where f.entity_id=a.entity_id and f.status in ('accepted','verified') and not f.internal)
                                      from article a where a.tenant_id=%s and a.slug like 'ctx-product-%%' and a.dirty_at is not null
                                      and replace(a.slug, 'ctx-product-', '') = any(%s)""", (tid, list(todo or []))).fetchall():
        if n < context.MIN_FACTS:
            c.execute("update article set dirty_at=null, dirty_why='' where id=%s", (aid,))
            faults.append("%s: fewer than %d facts stand now, so its page was left as it was" % (title, context.MIN_FACTS))
        else:
            faults.append("%s: could not be written this time; it stays waiting and is tried again at the next run" % title)
    c.commit()
    wait = c.execute("select count(*) from article where tenant_id=%s and slug like 'ctx-%%' and approved_md is not null and approved_md is distinct from body_md", (tid,)).fetchone()[0]
    why = sorted({w for _, w in waiting if w})
    return r["made"], "%d pages rebuilt (%d product pages%s)%s; the two readers refused %d sentences, %d were rewritten and then passed, %d were dropped; %d approved pages now have a newer version waiting; spent $%.2f" % (
        r["made"], len(r["built"]), ", %d of them new" % len(fresh & set(r["built"])) if fresh else "", ", because " + ", ".join(why) if why else "",
        r.get("refused", 0) + r.get("repaired", 0), r.get("repaired", 0), r.get("refused", 0), wait, ctx.spent), faults
