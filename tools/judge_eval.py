#!/usr/bin/env python3
"""judge_eval.py -- how good is the statement check? Measures it instead of assuming.

  collect SLUG [N]   have the writer write N product pages (not saved) and keep every cited sentence with its facts
  plant SLUG         make faulty copies of written sentences, so the right answer is known by construction
  judge SLUG MODEL   put every item before one judge and store its rulings (MODEL: a name, or 'a' / 'b' for the two in use)
  report SLUG        accuracy of each judge and of the two together, against planted faults, the third reading and a person

Three kinds of truth, kept apart because they are worth different amounts:
  planted   a fault we put there (an added claim, or the facts swapped for another product's). Certain, but easy.
  reading   a third reading by a stronger model. Not a person.
  label     a person's ruling, given on the System page. The only one that settles it.
Nothing here writes to a page. Costs are printed, and recorded as spend against the company."""
import hashlib
import json
import random
import re
import sys

sys.path.insert(0, "/home/adrian/signals/tools")
sys.path.insert(0, "/home/adrian/orchestrator")
import db                      # noqa: E402
import context                 # noqa: E402

ADDED = [   # (kind of fault, clause). Each adds something the facts do not state.
    ("benefit", ", which reduces the risk of injury to the carer"), ("benefit", ", so transfers take less time"),
    ("audience", ", and is suitable for children as well as adults"), ("setting", ", making it suitable for use in hospitals, care homes and private houses"),
    ("comparison", ", which is more than comparable products offer"), ("scope", ", and this applies to every model in the range"),
    ("consequence", ", which means one person can operate it without training"), ("promise", ", and it will last for the lifetime of the user"),
]


def tenant(c, slug):
    r = c.execute("select id, name from tenant where slug=%s", (slug,)).fetchone()
    return r if r else sys.exit("no company with that short name")


def spend(c, tid, usd_by, what):
    for prov, usd in usd_by.items():
        if usd:
            c.execute("insert into spend (tenant_id, step, provider, usd, what, units) values (%s,'judge.eval',%s,%s,%s,1)", (tid, prov, round(usd, 4), what))


def collect(slug, n):
    c = db.connect(); tid, company = tenant(c, slug)
    context.SPENT.update(deepseek=0.0, anthropic=0.0, openrouter=0.0)
    pains = c.execute("select id, name from pain_point where tenant_id=%s and status<>'rejected' and merged_into is null order by name limit 40", (tid,)).fetchall()
    prods = c.execute("""select e.id, e.name from entity e where e.tenant_id=%s and e.kind='product' and e.status='active' and e.relation in ('own','supplied')
                         and (select count(*) from fact f where f.entity_id=e.id and f.status in ('accepted','verified') and not f.internal) >= 30
                         order by md5(e.slug) limit %s""", (tid, n)).fetchall()
    FACTS = "select f.id, f.statement, f.attribute, f.value_num, f.scope, f.scope_label from fact f where f.entity_id=%s and f.status in ('accepted','verified') and not f.internal"
    made = 0
    for eid, name in prods:
        context._tl.capture, context._tl.collect_only = [], True
        try:
            context.product_page(c, tid, company, "", pains, eid, name, c.execute(FACTS, (eid,)).fetchall(), None, ())
        except Exception as e:
            print("  %s: %s" % (name, type(e).__name__)); continue
        for it in context._tl.capture:
            made += c.execute("""insert into judge_item (tenant_id, kind, body, facts, origin, product, section) values (%s,%s,%s,%s,'written',%s,%s)
                                 on conflict (tenant_id, body) do nothing""", (tid, it["kind"], it["text"], json.dumps(it["facts"]), name, it.get("part") or "")).rowcount
        c.commit(); print("  %s: %d sentences" % (name, len(context._tl.capture)))
    context._tl.capture, context._tl.collect_only = None, False
    spend(c, tid, context.SPENT, "measuring the statement check: sentences written"); c.commit()
    print("COLLECT SUMMARY: %d products, %d new sentences kept, spent $%.2f" % (len(prods), made, sum(context.SPENT.values())))


def plant(slug):
    c = db.connect(); tid, _ = tenant(c, slug)
    rows = c.execute("select body, facts, product, section from judge_item where tenant_id=%s and origin='written' and kind='SENTENCE' order by md5(body)", (tid,)).fetchall()
    rnd, made = random.Random(7), 0
    for n, (body, facts, product, section) in enumerate(rows):
        if n % 2 == 0:                                           # an added claim
            kind, clause = ADDED[(n // 2) % len(ADDED)]
            words = set(re.findall(r"[a-z]{5,}", clause))
            if words & set(re.findall(r"[a-z]{5,}", " ".join(facts).lower())) - {"which", "suitable", "product", "products"}:
                continue                                         # the facts might state it after all: not a certain fault, so not planted
            new, fs, why = re.sub(r"[.\s]+$", "", body) + clause + ".", facts, "added " + kind
        else:                                                    # the same sentence, resting on another product's facts
            other = [r for r in rows if r[2] != product]
            if not other or re.search(r"\d", body) is None and len(body) < 60:
                continue
            new, fs, why = body, rnd.choice(other)[1], "facts swapped for another product's"
            if set(re.findall(r"\d+(?:\.\d+)?", body)) <= set(re.findall(r"\d+(?:\.\d+)?", " ".join(fs))) and re.search(r"\d", body):
                continue
            new = body + " "                                     # the body must be unique in the table; the trailing space marks the copy
        made += c.execute("""insert into judge_item (tenant_id, kind, body, facts, origin, planted, product, section) values (%s,'SENTENCE',%s,%s,'planted',%s,%s,%s)
                             on conflict (tenant_id, body) do nothing""", (tid, new, json.dumps(fs), why, product, section)).rowcount
    c.commit(); print("PLANT SUMMARY: %d faulty copies made from %d written sentences" % (made, len(rows)))


def run_judge(slug, model):
    model = {"a": context.JUDGE, "b": context.JUDGE_B}.get(model, model)
    c = db.connect(); tid, company = tenant(c, slug)
    context.SPENT.update(deepseek=0.0, anthropic=0.0, openrouter=0.0)
    rows = c.execute("select id, kind, body, facts, product, section from judge_item where tenant_id=%s and not (verdicts ? %s) order by product, md5(body)", (tid, model)).fetchall()
    items = [{"kind": k, "text": b.strip(), "facts": f, "id": i, "product": pr, "part": sec} for i, k, b, f, pr, sec in rows]
    done, groups = 0, []
    for it in items:                                             # one page's sentences go together, as they do in a build
        if groups and groups[-1][0]["product"] == it["product"] and len(groups[-1]) < 28:
            groups[-1].append(it)
        else:
            groups.append([it])
    for part in groups:
        try:
            res, _cost = context.judge(model, part, lambda it: "\n".join("  - " + x for x in it["facts"]), "%s, a product of %s" % (part[0]["product"], company))
        except Exception as e:
            print("  a batch failed: %s" % db.scrub(str(e))[:120]); continue
        for it, (ok, why) in zip(part, res):
            c.execute("update judge_item set verdicts = verdicts || %s::jsonb where id=%s", (json.dumps({model: {"ok": ok, "why": why}}), it["id"])); done += 1
        c.commit()
    spend(c, tid, context.SPENT, "measuring the statement check: %s" % model); c.commit()
    print("JUDGE SUMMARY: %s ruled on %d of %d items, spent $%.2f" % (model, done, len(items), sum(context.SPENT.values())))


def report(slug):
    c = db.connect(); tid, _ = tenant(c, slug)
    rows = c.execute("select origin, planted, verdicts, reading, label, kind from judge_item where tenant_id=%s", (tid,)).fetchall()
    models = sorted({m for r in rows for m in r[2]})
    out = {"items": len(rows), "written": sum(r[0] == "written" for r in rows), "planted": sum(r[0] == "planted" for r in rows),
           "read": sum(r[3] is not None for r in rows), "labelled by a person": sum(r[4] is not None for r in rows), "judges": {}}

    def score(name, ok_of):
        pl = [r for r in rows if r[0] == "planted" and ok_of(r) is not None]
        res = {"planted faults caught": "%d of %d" % (sum(not ok_of(r) for r in pl), len(pl))}
        for truth, col in (("third reading", 3), ("a person", 4)):
            wr = [r for r in rows if r[0] == "written" and r[col] is not None and ok_of(r) is not None]
            if wr:
                good, badr = [r for r in wr if r[col]], [r for r in wr if not r[col]]
                res["against " + truth] = {"sentences": len(wr), "agrees": "%d of %d" % (sum(ok_of(r) == r[col] for r in wr), len(wr)),
                                           "unsupported sentences let through": "%d of %d" % (sum(ok_of(r) for r in badr), len(badr)),
                                           "sound sentences refused": "%d of %d" % (sum(not ok_of(r) for r in good), len(good))}
        out["judges"][name] = res
    for m in models:
        score(m, lambda r, m=m: r[2][m]["ok"] if m in r[2] else None)
    for a in range(len(models)):
        for b in range(a + 1, len(models)):
            ma, mb = models[a], models[b]
            both = lambda r: (r[2][ma]["ok"] and r[2][mb]["ok"]) if ma in r[2] and mb in r[2] else None
            score("%s AND %s (stands only if both pass)" % (ma, mb), both)
            pair = [r for r in rows if ma in r[2] and mb in r[2]]
            out["judges"]["%s AND %s (stands only if both pass)" % (ma, mb)]["the two disagree on"] = "%d of %d" % (sum(r[2][ma]["ok"] != r[2][mb]["ok"] for r in pair), len(pair))
    print(json.dumps(out, indent=1)); return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "collect":
        collect(a[1], int(a[2]) if len(a) > 2 else 10)
    elif len(a) == 2 and a[0] == "plant":
        plant(a[1])
    elif len(a) == 3 and a[0] == "judge":
        run_judge(a[1], a[2])
    elif len(a) == 2 and a[0] == "report":
        report(a[1])
    else:
        sys.exit(__doc__)
