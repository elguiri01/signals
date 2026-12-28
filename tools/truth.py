#!/usr/bin/env python3
"""truth.py -- build a client's truth database: what its documents state, where they disagree, and what
nobody has written down.

    python3 tools/truth.py load      MANIFEST            documents, entities and standing questions into the database
    python3 tools/truth.py extract   MANIFEST [--confirm]  read every document for facts (paid; cached on disk)
    python3 tools/truth.py facts     MANIFEST            put the cached facts into the database
    python3 tools/truth.py conflicts MANIFEST [--confirm]  find figures that contradict each other (paid)
    python3 tools/truth.py gaps      MANIFEST            what a product's documents never state
    python3 tools/truth.py threads   MANIFEST [--confirm]  what people ask in public that no fact answers (paid)
    python3 tools/truth.py classify  MANIFEST [--confirm] [--limit N]  give each fact a kind, so the policy knows its proof (paid)
    python3 tools/truth.py policy    MANIFEST            apply the company's verification policy to its facts
    python3 tools/truth.py recheck   MANIFEST [--confirm]  close open questions the documents already answer (paid)
    python3 tools/truth.py kb        MANIFEST            one draft knowledge-base page per product, assembled from facts
    python3 tools/truth.py status    MANIFEST
    python3 tools/truth.py export    MANIFEST            the open questions as a page a person can read

MANIFEST is a JSON file naming the tenant, the documents, the entities and what was and was not read. It is the
only client-specific input: a whole-site scan writes the same shape.

Rules this file keeps:
  * A fact is kept only if its quote is found in the document it came from. No quote, no fact.
  * Every fact starts as 'draft'. Only a signed-in person at the company can verify one; nothing here does.
  * Paid steps print their estimate and stop unless --confirm is given, and stop at MAX_RUN.
  * Every step is safe to run again.
"""
import collections, concurrent.futures as cf, datetime as dt, hashlib, json, pathlib, re, sys, uuid
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, "/home/adrian/orchestrator")
import db

READER = "claude-haiku-4-5-20251001"
JUDGE = "claude-sonnet-4-6"
CHUNK = 18000
MAX_RUN = 6.00                   # measured 2026-12-22: about $0.022 a part with the reader model
EST_CHUNK = 0.022
ATTRS = ["safe_working_load", "max_user_weight", "min_user_weight", "user_height", "length_overall", "width_overall",
         "height_min", "height_max", "platform_length", "platform_width", "product_weight", "heaviest_part_weight",
         "side_rail_height", "clearance_under", "lift_range", "turning_circle", "warranty", "lifespan", "standard",
         "ip_rating", "battery", "charge_time", "wash_temperature", "washing", "drying", "inspection_interval",
         "service_interval", "sizes", "material", "attachment", "compatibility", "variant", "included", "accessory",
         "capacity", "power", "noise_level", "energy_use", "speed", "price", "lead_time", "coverage_area", "accreditation",
         "deliverable", "sector", "method",
         "intended_user", "not_for", "setting", "instruction", "feature", "other"]
ANY_TRADE = True                                              # the attribute list serves a physical product and a service alike; nothing below names a trade
NOT_COMPARED = {"feature", "other", "instruction", "sizes", "variant", "included", "accessory", "compatibility", "deliverable", "sector", "method", "coverage_area", "accreditation",
                "material", "intended_user", "not_for", "setting", "attachment"}

READ_SYSTEM = """You read part of one company document and list the facts it states about what the company sells: its products,
or its services where it sells services. A service is listed and treated exactly as a product is.
Reply with a JSON array and nothing else. Each item:
{"entity": ..., "statement": ..., "attribute": ..., "value": ..., "unit": ..., "quote": ..., "where": ...}

entity     a slug from the PRODUCTS list. Use "company" only for a fact about the company as a business
           (its service, delivery, guarantees on everything). A fact about a brand or range is never "company". Use "new:<name>" for a product, service, range or accessory the document names that is not
           in the list. Leave out facts about anything else.
statement  one sentence that stands on its own: name the product, and the variant, model, size or condition the
           figure applies to. It must say nothing the quote does not support.
attribute  one of: %s
value      a number when the fact is one figure, otherwise null. unit: kg, cm, mm, m, years, months, C, V, or null.
quote      copied character for character from the document, under 200 characters, containing the figure or claim.
where      a page number, heading or table label if you can see one, otherwise "".

Rules.
- Only what this text states. No inference, no general knowledge, no tidying of a figure.
- If a figure applies to a whole range and the text does not say which products, use "new:<range name>".
- Keep what someone buying, specifying or using it would check or ask about. For a product: capacities,
  dimensions, weights, performance figures, variants, what is included, compatibility, standards, warranties,
  lifespans, care and cleaning, sizes, prices where stated. For a service: what is delivered, the method, the
  sectors and sizes of job it is for, where it is offered, accreditations and qualifications, how long it takes,
  prices where stated. For both: who it is for, who it is not for, and instructions particular to it.
- Leave out warnings that would be true of any such product, contact details, contents lists, and sales talk
  ("highest standards", "innovative", "closely monitored"): a fact is something that could be checked.
- English text only. At most 45 facts; if there are more, keep the most specific.""" % ", ".join(ATTRS)

CONFLICT_SYSTEM = """You check a company's product facts for contradictions. Each GROUP holds facts about one product and
one measure that carry different figures. Most groups are not contradictions: the figures belong to different
variants, models, sizes, conditions, a minimum and a maximum, or to different things measured.

Reply with a JSON array and nothing else, one item for each group where two facts cannot both be true as written:
{"group": n, "a": fact number, "b": fact number, "note": "what disagrees, in one sentence, naming both documents",
 "question": "the question to put to the company so one figure can be chosen", "priority": 1 or 2}
Priority 1 when the figure bears on safety or on whether the product fits (load limits, dimensions, washing,
lifespan). Leave a group out when the difference is explained by anything the statements or quotes say, and when
you cannot tell. An empty array is a good answer."""

THREAD_SYSTEM = """A company wants to be able to answer the questions people ask in public about one problem. You are given
the problem, questions people asked on forums, and the facts the company's own documents state that may bear on it.

List what the company would have to tell us before a person there could answer these questions well and its
website could cover them. Each item is one question to the company that the facts do NOT already answer.
Reply with a JSON array and nothing else, at most 5 items, most useful first:
{"question": "put to the company, specific, answerable by someone who knows the products",
 "why": "one sentence: which public questions this would let them answer",
 "threads": [numbers of the forum questions it serves],
 "outside_what_was_read": true if it concerns a kind of product the READ note says was not collected,
 "priority": 1, 2 or 3}
Do not ask for anything the facts state. Do not ask for medical advice, prices, or opinions about competitors.
Prefer a question whose answer is a figure, a rule of thumb or a yes or no. An empty array is acceptable."""


# ------------------------------------------------------------------ helpers

def manifest(path):
    p = pathlib.Path(path).resolve()
    m = json.loads(p.read_text())
    m["_dir"] = p.parent
    return m


def tenant_id(c, m):
    r = c.execute("select id from tenant where slug=%s", (m["tenant"],)).fetchone()
    if not r:
        sys.exit(f"no tenant '{m['tenant']}' in the database: run import_tracker.py first")
    return r[0]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def squash(s):
    return re.sub(r"\s+", " ", s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")).strip().lower()


def parse_items(text):
    """Every complete JSON object in a reply, even if the reply was cut off."""
    out, dec, i = [], json.JSONDecoder(), text.find("[")
    i = i + 1 if i >= 0 else 0
    while True:
        j = text.find("{", i)
        if j < 0:
            return out
        try:
            obj, end = dec.raw_decode(text, j)
        except ValueError:
            return out
        if isinstance(obj, dict):
            out.append(obj)
        i = end


def llm(prompt, model, system, max_tokens):
    import orchestrator as orc
    return orc.call_claude(prompt, model=model, system=system, max_tokens=max_tokens)


def log_run(c, tid, step, n, spent, problems):
    c.execute("insert into job_run (tenant_id, step, n, spent_usd, problems) values (%s,%s,%s,%s,%s)",
              (tid, step, n, round(spent, 4), json.dumps(problems[:50])))


def chunks(body):
    out, cur, size = [], [], 0
    for line in body.splitlines(keepends=True):
        if size + len(line) > CHUNK and cur:
            out.append("".join(cur)); cur, size = [], 0
        cur.append(line); size += len(line)
    if cur:
        out.append("".join(cur))
    return out


# ------------------------------------------------------------------ load

def load(m):
    c = db.connect(); tid = tenant_id(c, m); n = collections.Counter()
    for e in m["entities"]:
        eid = c.execute("""insert into entity (tenant_id, kind, relation, name, slug, status, attributes) values (%s,%s,%s,%s,%s,'active',%s)
                           on conflict (tenant_id, slug) do update set name=excluded.name, kind=excluded.kind,
                           relation=excluded.relation, attributes=entity.attributes || excluded.attributes returning id""",
                        (tid, e["kind"], e["relation"], e["name"], e["slug"],
                         json.dumps({"category": e["category"], "note": e.get("note", "")}))).fetchone()[0]
        for a in e.get("aliases", []):
            c.execute("insert into entity_alias values (%s,%s,%s) on conflict do nothing", (tid, eid, a))
        n["entities"] += 1
    rows = c.execute("select id, kind::text, title, url from document where tenant_id=%s", (tid,)).fetchall()
    have = {(r[1], r[2]): r[0] for r in rows}
    by_url = {r[3]: r[0] for r in rows if r[3]}
    for d in m["documents"]:
        body = (d.get("body") or pathlib.Path(d["path"]).read_text(errors="replace")).replace("\x00", "")   # PostgreSQL refuses a NUL
        h = hashlib.sha256(body.encode()).hexdigest()
        known = by_url.get(d.get("url")) or have.get((d["kind"], d["title"]))
        if known and d.get("url") and by_url.get(d["url"], known) != known:
            n["skipped: address held by another document"] += 1; continue
        if known:
            c.execute("update document set body=%s, content_hash=%s, url=coalesce(%s, url), storage_path=coalesce(%s, storage_path), title=%s where id=%s",
                      (body, h, d.get("url"), d.get("storage_path"), d["title"], known))
        else:
            c.execute("""insert into document (tenant_id, kind, url, title, storage_path, content_hash, body, fetched_at)
                         values (%s,%s,%s,%s,%s,%s,%s,now())""", (tid, d["kind"], d.get("url"), d["title"], d.get("storage_path"), h, body))
            if d.get("url"):
                by_url[d["url"]] = True
        n["documents"] += 1
    ents = c.execute("select e.id, a.alias from entity e join entity_alias a on a.entity_id=e.id where e.tenant_id=%s and e.kind='product'", (tid,)).fetchall()
    for q in m.get("questions", []):
        if c.execute("select 1 from question where tenant_id=%s and body=%s", (tid, q["body"])).fetchone():
            continue
        qid = c.execute("insert into question (tenant_id, body, why_asked, origin, priority) values (%s,%s,%s,'onboarding',%s) returning id",
                        (tid, q["body"], q["why_asked"], q["priority"])).fetchone()[0]
        for eid in {eid for eid, alias in ents if len(alias) > 4 and re.search(r"(?i)(?<![A-Za-z])" + re.escape(alias) + r"(?![A-Za-z])", q["body"])}:
            c.execute("insert into question_link (tenant_id, question_id, entity_id) values (%s,%s,%s)", (tid, qid, eid))
        n["standing questions added"] += 1
    log_run(c, tid, "truth.load", n["documents"], 0, [])
    c.commit(); c.close()
    print("LOAD SUMMARY:", dict(n))


# ------------------------------------------------------------------ extract

def extract(m, confirm):
    c = db.connect(); tid = tenant_id(c, m)
    cat_of = {(d["kind"], d["title"]): d["category"] for d in m["documents"]}
    docs = c.execute("select id, kind::text, title, body, content_hash from document where tenant_id=%s and gone_at is null order by title", (tid,)).fetchall()
    c.close()
    cache = m["_dir"] / "extract"; cache.mkdir(exist_ok=True)
    jobs = []
    for did, kind, title, body, h in docs:
        cat = cat_of.get((kind, title), "all")
        ents = [e for e in m["entities"] if e["kind"] == "product" and cat in ("all", e["category"])]
        plist = "\n".join(f"{e['slug']} | {e['name']}" + (f" | {e['note']}" if e.get("note") else "") for e in ents)
        for i, ch in enumerate(chunks(body)):
            f = cache / f"{h[:16]}-{i:03d}.json"
            if not f.exists():
                jobs.append((f, did, title, kind, i, ch, plist))
    if "--limit" in sys.argv:                                    # a trial: measure the real cost on a few parts first
        jobs = jobs[::max(1, len(jobs) // int(sys.argv[sys.argv.index("--limit") + 1]))][:int(sys.argv[sys.argv.index("--limit") + 1])]
    est = len(jobs) * EST_CHUNK
    print(f"{len(docs)} documents, {len(jobs)} parts still to read, estimate ${est:.2f} (cap ${MAX_RUN:.2f})")

    def stamp():                                               # a document is analysed once every part of it has been read
        c2 = db.connect()
        done = [did for did, kind, title, body, h in docs if all((cache / f"{h[:16]}-{i:03d}.json").exists() for i, _ in enumerate(chunks(body)))]
        c2.execute("update document set analysed_at = now() where id = any(%s) and analysed_at is null", (done,))
        c2.execute("update document set analysed_at = null where tenant_id = %s and gone_at is null and not (id = any(%s)) and analysed_at is not null", (tid, done))
        c2.commit(); c2.close()
    if "--limit" not in sys.argv:
        stamp()
    if not jobs:
        return
    if not confirm:
        print("nothing read: add --confirm"); return
    spent, problems, kept, dropped = 0.0, [], 0, 0

    def one(job):
        f, did, title, kind, i, ch, plist = job
        prompt = f"PRODUCTS (slug | name | notes)\n{plist}\n\nDOCUMENT: {title} ({kind}), part {i + 1}\n-----\n{ch}\n-----"
        txt, cost = llm(prompt, READER, READ_SYSTEM, 8000)
        flat, tight = squash(ch), re.sub(r"\s+", "", squash(ch))
        good, bad = [], 0
        for it in parse_items(txt):
            q = squash(str(it.get("quote") or ""))
            if not (10 <= len(q) <= 260) or not it.get("statement") or not it.get("entity"):
                bad += 1; continue
            if q not in flat and re.sub(r"\s+", "", q) not in tight:
                bad += 1; continue                                   # the quote is not in the document: not a fact
            v = it.get("value")
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                v = None
            elif not any(s in q for s in {f"{v:g}", f"{v:g}".replace(".", ","), str(int(v)) if v == int(v) else f"{v}"}):
                v = None                                             # the figure is not in the quote: keep the words, drop the number
            a = it.get("attribute") if it.get("attribute") in ATTRS else "other"
            good.append({"entity": str(it["entity"])[:120], "statement": str(it["statement"])[:600], "attribute": a, "value": v,
                         "unit": (str(it.get("unit"))[:12] if it.get("unit") and v is not None else None),
                         "quote": str(it["quote"])[:260], "where": str(it.get("where") or "")[:120]})
        f.write_text(json.dumps({"document_id": str(did), "title": title, "part": i, "facts": good, "dropped": bad, "cost": cost}, indent=1))
        return len(good), bad, cost

    with cf.ThreadPoolExecutor(6) as ex:
        futs = {}
        for job in jobs:
            futs[ex.submit(one, job)] = job
        for fu in cf.as_completed(futs):
            try:
                g, b, cost = fu.result(); kept += g; dropped += b; spent += cost
            except Exception as e:
                problems.append(f"{futs[fu][2]} part {futs[fu][4]}: {type(e).__name__} {str(e)[:120]}")
            if spent > MAX_RUN:
                problems.append("stopped at the spending cap; parts not yet started were cancelled")
                for other in futs:
                    other.cancel()
                break
    c = db.connect(); log_run(c, tid, "truth.extract", kept, spent, problems); c.commit(); c.close()
    if "--limit" not in sys.argv:
        stamp()
    print(f"EXTRACT SUMMARY: {len(jobs)} parts, {kept} facts kept, {dropped} thrown out (quote not found or malformed), spent ${spent:.2f}, problems {len(problems)}")
    for p in problems[:10]:
        print("  problem:", p)


# ------------------------------------------------------------------ facts into the database

def fkey(eid, attribute, value, unit, statement):
    if value is not None:
        return (str(eid), attribute, f"{float(value):g}", unit or "")
    return (str(eid), "text", squash(statement), "")


def facts(m):
    c = db.connect(); tid = tenant_id(c, m)
    ent = {r[1]: r[0] for r in c.execute("select id, slug from entity where tenant_id=%s", (tid,))}
    company = ent.get(m["tenant"]) or next((ent.get(e["slug"]) for e in m["entities"] if e["kind"] == "organisation"), None)   # the company's own entity need not share the account's short name
    have = {fkey(r[1], r[2], r[3], r[4], r[5]): r[0] for r in
            c.execute("select id, entity_id, attribute, value_num, unit, statement from fact where tenant_id=%s and entity_id is not null", (tid,))}
    src = {(str(r[0]), str(r[1]), r[2]) for r in c.execute("select fact_id, document_id, quote from fact_source where tenant_id=%s and document_id is not null", (tid,))}
    live = {str(r[0]) for r in c.execute("select id from document where tenant_id=%s", (tid,))}
    new_f, new_s, n = [], [], collections.Counter()
    for f in sorted((m["_dir"] / "extract").glob("*.json")):
        d = json.loads(f.read_text())
        if d["document_id"] not in live:
            n["parts from a document no longer held"] += 1; continue
        for it in d["facts"]:
            e = it["entity"]
            if e == "company":
                eid = company
            elif e.startswith("new:"):
                name = e[4:].strip()
                if not (2 < len(name) < 80):
                    n["skipped: unusable new name"] += 1; continue
                s = slug(name)
                if s not in ent:
                    ent[s] = c.execute("""insert into entity (tenant_id, kind, relation, name, slug, status, attributes) values (%s,'product','other',%s,%s,'proposed',%s)
                                          on conflict (tenant_id, slug) do update set name=entity.name returning id""",
                                       (tid, name, s, json.dumps({"found_in": d["title"]}))).fetchone()[0]
                    n["entities proposed"] += 1
                eid = ent[s]
            else:
                eid = ent.get(e)
            if not eid:
                n["skipped: entity not in the list"] += 1; continue
            k = fkey(eid, it["attribute"], it["value"], it["unit"], it["statement"])
            if k not in have:
                have[k] = uuid.uuid4()
                new_f.append((have[k], tid, eid, it["statement"], it["attribute"], it["value"], it["unit"]))
            sk = (str(have[k]), d["document_id"], it["quote"])
            if sk not in src:
                src.add(sk)
                new_s.append((tid, have[k], d["document_id"], (f"part {d['part'] + 1}" + (", " + it["where"] if it["where"] else ""))[:200], it["quote"]))
    with c.cursor() as cur:
        cur.executemany("insert into fact (id, tenant_id, entity_id, statement, attribute, value_num, unit) values (%s,%s,%s,%s,%s,%s,%s)", new_f)
        cur.executemany("insert into fact_source (tenant_id, fact_id, document_id, locator, quote) values (%s,%s,%s,%s,%s)", new_s)
    log_run(c, tid, "truth.facts", len(new_f), 0, [f"{k}: {v}" for k, v in n.items()])
    c.commit()
    tot = c.execute("select count(*), count(*) filter (where value_num is not null), count(distinct entity_id) from fact where tenant_id=%s", (tid,)).fetchone()
    c.close()
    print(f"FACTS SUMMARY: {len(new_f)} new facts, {len(new_s)} new sources, {dict(n)}")
    print(f"  held now: {tot[0]} facts ({tot[1]} with a figure) about {tot[2]} entities; all draft, none verified")


# ------------------------------------------------------------------ conflicts

def conflicts(m, confirm):
    c = db.connect(); tid = tenant_id(c, m)
    rows = c.execute("""
        select f.id, f.entity_id, e.name, f.attribute, f.unit, f.value_num, f.statement,
               (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id=s.document_id where s.fact_id=f.id),
               (select s.quote from fact_source s where s.fact_id=f.id limit 1),
               coalesce(f.scope, 'base') || ':' || lower(f.scope_label)
        from fact f join entity e on e.id=f.entity_id
        where f.tenant_id=%s and f.value_num is not null and f.status in ('draft','disputed') and e.status='active'
          and not (f.attribute = any(%s))""", (tid, list(NOT_COMPARED))).fetchall()
    g = collections.defaultdict(list)
    for r in rows:
        g[(r[1], r[3], r[4], r[9])].append(r)          # two figures for different versions, parts or conditions of a product are not a contradiction
    done = {tuple(sorted((str(a), str(b)))) for a, b in c.execute("select fact_a, fact_b from fact_conflict where tenant_id=%s", (tid,))}
    groups = [v for v in g.values() if len({x[5] for x in v}) > 1 and len(v) <= 14]
    batches = [groups[i:i + 10] for i in range(0, len(groups), 10)]
    est = len(batches) * 0.045
    print(f"{len(rows)} comparable figures, {len(groups)} groups where one product has more than one figure for a measure, estimate ${est:.2f}")
    if not confirm or not groups:
        print("nothing judged: add --confirm" if groups else "nothing to judge"); c.close(); return
    spent, problems, found = 0.0, [], 0
    for bi, batch in enumerate(batches):
        if spent > MAX_RUN:
            problems.append("stopped at the spending cap"); break
        text = []
        for gi, grp in enumerate(batch):
            text.append(f"GROUP {gi}: {grp[0][2]} / {grp[0][3]}")
            for fi, r in enumerate(grp):
                text.append(f"  fact {fi}: {r[6]} [{r[5]:g} {r[4] or ''}] source: {r[7]} | quote: \"{r[8]}\"")
        try:
            txt, cost = llm("\n".join(text), JUDGE, CONFLICT_SYSTEM, 3000); spent += cost
        except Exception as e:
            problems.append(f"batch {bi}: {type(e).__name__}"); continue
        for it in parse_items(txt):
            try:
                grp = batch[int(it["group"])]; a, b = grp[int(it["a"])], grp[int(it["b"])]
            except (KeyError, ValueError, IndexError, TypeError):
                problems.append(f"batch {bi}: unusable item"); continue
            if a[0] == b[0] or a[5] == b[5] or tuple(sorted((str(a[0]), str(b[0])))) in done or not it.get("question"):
                continue
            done.add(tuple(sorted((str(a[0]), str(b[0])))))
            qid = c.execute("insert into question (tenant_id, body, why_asked, origin, priority) values (%s,%s,%s,'conflict',%s) returning id",
                            (tid, str(it["question"])[:900], str(it.get("note") or "")[:600], 1 if it.get("priority") == 1 else 2)).fetchone()[0]
            for fid in (a[0], b[0]):
                c.execute("insert into question_link (tenant_id, question_id, fact_id) values (%s,%s,%s)", (tid, qid, fid))
            c.execute("insert into fact_conflict (tenant_id, fact_a, fact_b, note, question_id) values (%s,%s,%s,%s,%s)",
                      (tid, a[0], b[0], str(it.get("note") or "")[:600], qid))
            c.execute("update fact set status='disputed' where id in (%s,%s) and status='draft'", (a[0], b[0]))
            found += 1
        c.commit()
    log_run(c, tid, "truth.conflicts", found, spent, problems); c.commit(); c.close()
    print(f"CONFLICTS SUMMARY: {len(groups)} groups judged, {found} contradictions recorded, spent ${spent:.2f}, problems {len(problems)}")


# ------------------------------------------------------------------ gaps

def gaps(m):
    c = db.connect(); tid = tenant_id(c, m)
    held = collections.defaultdict(set)
    for eid, a in c.execute("select distinct entity_id, attribute from fact where tenant_id=%s and status<>'retired'", (tid,)):
        held[eid].add(a)
    ent = {r[1]: (r[0], r[2]) for r in c.execute("select id, slug, name from entity where tenant_id=%s", (tid,))}
    core = [a for a in ATTRS if a not in ("feature", "other", "instruction", "variant", "accessory", "included")]
    added = 0
    for cat in m["scope"]["categories"]:
        prods = [e for e in m["entities"] if e["category"] == cat and e["kind"] == "product" and "withdrawn" not in e.get("note", "")]
        usual = [a for a in core if sum(a in held[ent[e["slug"]][0]] for e in prods) >= 0.6 * len(prods)]
        for e in prods:
            eid, name = ent[e["slug"]]
            if not held[eid]:
                body = f"We hold no document that states anything about the {name}. Is there a brochure, manual or data sheet for it?"
                why, pri = "Nothing can be said about this product, on the site or in a reply, until there is a source for it.", 2
            else:
                miss = [a.replace("_", " ") for a in usual if a not in held[eid]]
                if not miss:
                    c.execute("""update question set status='stale', why_asked=why_asked || ' Closed: the documents now state everything asked for.'
                                 where tenant_id=%s and origin='gap' and status='open' and id in (select question_id from question_link where entity_id=%s)""", (tid, eid))
                    continue
                body = f"For the {name}, no document we hold gives: {', '.join(miss)}. What are they?"
                why, pri = f"Most {cat} we hold documents for state these. This one's documents do not, so it cannot be compared with the others.", 3
            old = c.execute("select id, body from question where tenant_id=%s and origin='gap' and status='open' and id in (select question_id from question_link where entity_id=%s)", (tid, eid)).fetchone()
            if old:
                if old[1] != body:
                    c.execute("update question set body=%s, why_asked=%s, priority=%s where id=%s", (body, why, pri, old[0]))
                continue
            qid = c.execute("insert into question (tenant_id, body, why_asked, origin, priority) values (%s,%s,%s,'gap',%s) returning id", (tid, body, why, pri)).fetchone()[0]
            c.execute("insert into question_link (tenant_id, question_id, entity_id) values (%s,%s,%s)", (tid, qid, eid)); added += 1
        print(f"  {cat}: {len(prods)} products; usually stated: {', '.join(usual) or 'nothing in common'}")
    log_run(c, tid, "truth.gaps", added, 0, []); c.commit(); c.close()
    print(f"GAPS SUMMARY: {added} gap questions added")


# ------------------------------------------------------------------ what people ask that no fact answers

STOP = set("the a an and or of to in for on with is are was be it this that my our your we i he she they them his her do does can could would should have has had not no at as by from but if so what which who how when where why there their about get got need needs any some very just also than then into out up down over under more most much many will one two".split())


def threads(m, confirm):
    c = db.connect(); tid = tenant_id(c, m)
    pps = c.execute("""select p.id, p.name, count(*) from pain_point p join thread t on t.pain_point_id=p.id
                       where p.tenant_id=%s and t.verdict='keep' and t.question<>'' group by 1,2 having count(*)>=3 order by 3 desc""", (tid,)).fetchall()
    asked = {r[0] for r in c.execute("select l.pain_point_id from question q join question_link l on l.question_id=q.id where q.tenant_id=%s and q.origin='thread' and l.pain_point_id is not null", (tid,))}
    todo = pps if "--again" in sys.argv else [p for p in pps if p[0] not in asked]
    print(f"{len(pps)} pain points with three or more kept threads, {len(todo)} not yet done, estimate ${len(todo) * 0.04:.2f}")
    if not confirm or not todo:
        print("nothing asked: add --confirm" if todo else "nothing to do"); c.close(); return
    spent, problems, added = 0.0, [], 0
    for pid, pname, _ in todo:
        th = c.execute("""select id, question, pain from thread where tenant_id=%s and pain_point_id=%s and verdict='keep' and question<>''
                          order by closed, last_post desc nulls last limit 25""", (tid, pid)).fetchall()
        words = collections.Counter(w for t in [pname] + [x[1] for x in th] for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in STOP)
        tsq = " | ".join(w for w, _ in words.most_common(24))
        fs = c.execute("""select e.name, f.statement from fact f join entity e on e.id=f.entity_id
                          where f.tenant_id=%s and f.status<>'retired' and f.tsv @@ to_tsquery('english', %s)
                          order by ts_rank(f.tsv, to_tsquery('english', %s)) desc limit 45""", (tid, tsq, tsq)).fetchall()
        prompt = (f"PROBLEM: {pname}\n\nREAD: {m['scope']['read']}\nNOT READ: {m['scope']['not_read']}\n\nFORUM QUESTIONS\n"
                  + "\n".join(f"{i}. {t[1]}" for i, t in enumerate(th))
                  + "\n\nFACTS THE DOCUMENTS STATE\n" + ("\n".join(f"- {f[1]}" for f in fs) or "(none found)"))
        try:
            txt, cost = llm(prompt, JUDGE, THREAD_SYSTEM, 2500); spent += cost
        except Exception as e:
            problems.append(f"{pname}: {type(e).__name__}"); continue
        items = parse_items(txt)
        if not items:
            problems.append(f"{pname}: no questions returned")
        for it in items[:5]:
            if not it.get("question"):
                continue
            outside = bool(it.get("outside_what_was_read"))
            why = str(it.get("why") or "")[:500] + (" We did not collect this part of the site, so it may already be answered there." if outside else "")
            pri = 3 if outside else it.get("priority") if it.get("priority") in (1, 2, 3) else 2
            qid = c.execute("insert into question (tenant_id, body, why_asked, origin, priority) values (%s,%s,%s,'thread',%s) returning id",
                            (tid, str(it["question"])[:900], why, pri)).fetchone()[0]
            c.execute("insert into question_link (tenant_id, question_id, pain_point_id) values (%s,%s,%s)", (tid, qid, pid))
            for i in {x for x in it.get("threads") or [] if isinstance(x, int) and 0 <= x < len(th)}:
                c.execute("insert into question_link (tenant_id, question_id, thread_id) values (%s,%s,%s)", (tid, qid, th[i][0]))
            added += 1
        c.commit()
        if spent > MAX_RUN:
            problems.append("stopped at the spending cap"); break
    log_run(c, tid, "truth.threads", added, spent, problems); c.commit(); c.close()
    print(f"THREADS SUMMARY: {len(todo)} pain points read, {added} questions added, spent ${spent:.2f}, problems {len(problems)}")
    for p in problems[:8]:
        print("  problem:", p)


# ------------------------------------------------------------------ classify: what kind of fact is each, so the policy knows what proof it needs

CLASSIFY_SYSTEM = """You sort facts a company's own documents state about itself and its products into four kinds.
Each kind needs a different proof, so sort by WHAT WOULD PROVE IT, not by topic.

c  company statement. What the company or the maker says a product or the company is, does, is for, includes or
   offers: descriptions, features, intended users, available versions and accessories, services offered.
   Proof: the company saying so.
s  specification. A checkable property of a product, as product documentation gives it: any figure with a unit
   (loads, weights, dimensions, times, temperatures, intervals), a rating or class, a standard the product is
   certified to, warranty length, materials, which named products it fits, and the maker's care, charging,
   washing and operating instructions for that product. Proof: the maker's document.
e  external. A claim about the world outside the company and its products: what a law, standard, regulator or
   guideline requires in general, statistics, and any clinical or health-outcome claim (reduces pressure ulcers,
   prevents falls, improves recovery). Proof: an outside citation.
o  other. The company's own advice, recommendations, comparisons between products, policies and practice
   (delivery, servicing, training, returns), and anything that fits none of the above. Proof: a named person.

When torn between c and e, a benefit stated as a medical or safety OUTCOME is e; a description of what a feature
does mechanically is c. When torn between s and o, an instruction from the product's manual is s; general advice is o.

You get numbered lines: number | product | attribute | statement. Reply with a JSON array and nothing else, one
item per line: {"n": number, "k": "c" | "s" | "e" | "o"}."""
KINDS = {"c": "company_statement", "s": "specification", "e": "external", "o": "other"}


def classify(m, confirm):
    c = db.connect(); tid = tenant_id(c, m)
    rows = c.execute("""select f.id, coalesce(e.name, ''), coalesce(f.attribute, ''), f.statement from fact f left join entity e on e.id=f.entity_id
                        where f.tenant_id=%s and f.kind is null and f.status <> 'retired' order by f.entity_id, f.id""", (tid,)).fetchall()
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    batches = [rows[i:i + 70] for i in range(0, len(rows), 70)][:limit]
    print(f"{len(rows)} facts without a kind, {len(batches)} batches to run, estimate ${len(batches) * 0.012:.2f}")
    if not confirm or not rows:
        print("nothing classified: add --confirm" if rows else "nothing to classify"); c.close(); return
    spent, problems, done = 0.0, [], collections.Counter()
    for bi, batch in enumerate(batches):
        if spent > MAX_RUN:
            problems.append("stopped at the spending cap"); break
        text = "\n".join(f"{i} | {r[1][:50]} | {r[2]} | {squash(r[3])[:300]}" for i, r in enumerate(batch))
        try:
            txt, cost = llm(text, READER, CLASSIFY_SYSTEM, 2200); spent += cost
        except Exception as e:
            problems.append(f"batch {bi}: {type(e).__name__}"); continue
        seen = set()
        for it in parse_items(txt):
            try:
                i, k = int(it["n"]), KINDS[str(it["k"]).strip().lower()[:1]]
                fid = batch[i][0]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            if i in seen:
                continue
            seen.add(i); c.execute("update fact set kind=%s where id=%s", (k, fid)); done[k] += 1
        if len(seen) < len(batch):
            problems.append(f"batch {bi}: {len(batch) - len(seen)} facts left without a kind")
        c.commit()
    log_run(c, tid, "truth.classify", sum(done.values()), spent, problems); c.commit(); c.close()
    print(f"CLASSIFY SUMMARY: {sum(done.values())} facts given a kind {dict(done)}, spent ${spent:.2f}, problems {len(problems)}")
    for x in problems[:6]:
        print("  problem:", x)


def policy(m):
    """Apply the company's verification policy: accept what it takes on its source, return what it no longer takes."""
    c = db.connect(); tid = tenant_id(c, m)
    r = c.execute("select apply_policy(%s)", (tid,)).fetchone()[0]
    st = dict(c.execute("select status::text, count(*) from fact where tenant_id=%s group by 1", (tid,)).fetchall())
    log_run(c, tid, "truth.policy", r["accepted"], 0, []); c.commit(); c.close()
    print(f"POLICY SUMMARY: {r['accepted']} newly accepted, {r['returned_to_unverified']} returned to unverified; facts now {st}")


# ------------------------------------------------------------------ recheck: has a new document answered an open question?

RECHECK_SYSTEM = """You check whether a company's own documents already answer questions we were about to put to the company.
For each QUESTION you get the facts found in its documents that may bear on it. Reply with a JSON array and nothing
else, one item per question: {"q": number, "answered": "yes" | "partly" | "no", "facts": [fact numbers relied on],
"answer": "the answer in one or two sentences, using only those facts"}.
"yes" only when the facts settle the whole question as asked. A question asking which of two figures is right is not
answered by a fact that merely repeats one of them. A question about the company's position, advice or practice is
answered only by a fact stating that position. When in doubt answer "no"."""


def recheck(m, confirm):
    c = db.connect(); tid = tenant_id(c, m)
    qs = c.execute("select id, body from question where tenant_id=%s and status='open' and origin in ('thread','onboarding') order by priority, created_at", (tid,)).fetchall()
    batches = [qs[i:i + 6] for i in range(0, len(qs), 6)]
    print(f"{len(qs)} open questions to check against the facts, estimate ${len(batches) * 0.035:.2f}")
    if not confirm or not qs:
        print("nothing checked: add --confirm" if qs else "nothing to check"); c.close(); return
    spent, problems, closed, partly = 0.0, [], 0, 0
    for bi, batch in enumerate(batches):
        if spent > MAX_RUN:
            problems.append("stopped at the spending cap"); break
        text, held = [], []
        for qi, (qid, body) in enumerate(batch):
            words = [w for w, _ in collections.Counter(w for w in re.findall(r"[a-z0-9]{3,}", body.lower()) if w not in STOP).most_common(14)]
            fs = c.execute("""select f.id, e.name, f.statement from fact f join entity e on e.id=f.entity_id
                              where f.tenant_id=%s and f.status in ('draft','verified') and f.tsv @@ to_tsquery('english', %s)
                              order by ts_rank(f.tsv, to_tsquery('english', %s)) desc limit 14""", (tid, " | ".join(words), " | ".join(words))).fetchall() if words else []
            held.append(fs)
            text.append(f"QUESTION {qi}: {body}\n" + ("\n".join(f"  fact {i}: {f[2]}" for i, f in enumerate(fs)) or "  (no facts found)"))
        try:
            txt, cost = llm("\n\n".join(text), JUDGE, RECHECK_SYSTEM, 2500); spent += cost
        except Exception as e:
            problems.append(f"batch {bi}: {type(e).__name__}"); continue
        for it in parse_items(txt):
            try:
                qi = int(it["q"]); qid = batch[qi][0]; used = [held[qi][int(i)] for i in it.get("facts") or []]
            except (KeyError, ValueError, IndexError, TypeError):
                problems.append(f"batch {bi}: unusable item"); continue
            if it.get("answered") == "yes" and used and it.get("answer"):
                c.execute("update question set status='stale', why_asked = why_asked || %s where id=%s",
                          (f" ANSWERED BY THE DOCUMENTS ({dt.date.today().isoformat()}): {str(it['answer'])[:500]}", qid))
                for f in used:
                    c.execute("insert into question_link (tenant_id, question_id, fact_id) values (%s,%s,%s)", (tid, qid, f[0]))
                closed += 1
            elif it.get("answered") == "partly":
                partly += 1
        c.commit()
    log_run(c, tid, "truth.recheck", closed, spent, problems); c.commit(); c.close()
    print(f"RECHECK SUMMARY: {len(qs)} questions checked, {closed} already answered by the documents and closed, {partly} partly answered and left open, spent ${spent:.2f}, problems {len(problems)}")


# ------------------------------------------------------------------ knowledge base: one draft page per product, assembled, not written

HEADINGS = [("What it is and who it is for", ("intended_user", "not_for", "setting", "variant", "sizes")),
            ("Weights and limits", ("safe_working_load", "max_user_weight", "min_user_weight", "user_height", "product_weight", "heaviest_part_weight")),
            ("Dimensions", ("length_overall", "width_overall", "height_min", "height_max", "platform_length", "platform_width", "side_rail_height", "clearance_under", "lift_range", "turning_circle")),
            ("Standards, warranty and lifespan", ("standard", "warranty", "lifespan", "ip_rating", "inspection_interval", "service_interval")),
            ("Power and performance", ("battery", "charge_time", "capacity", "power", "noise_level", "energy_use", "speed")),
            ("Scope, delivery and credentials", ("deliverable", "method", "sector", "coverage_area", "accreditation", "lead_time", "price")),
            ("Washing and care", ("wash_temperature", "washing", "drying")),
            ("Materials and fittings", ("material", "attachment", "compatibility", "included", "accessory")),
            ("Using it", ("instruction",)),
            ("Other stated facts", ("feature", "other"))]


def kb(m):
    """No model writes these. Each page is the product's facts under fixed headings, every line carrying its source,
    so nothing on the page can say more than a document does. Prose comes later, from these."""
    c = db.connect(); tid = tenant_id(c, m)
    ents = c.execute("""select e.id, e.name, e.slug from entity e where e.tenant_id=%s and e.status='active' and e.kind='product'
                        and (select count(*) from fact f where f.entity_id=e.id and f.status<>'retired') >= 5 order by e.name""", (tid,)).fetchall()
    made = 0
    for eid, name, sl in ents:
        fs = c.execute("""select f.id, f.attribute, f.statement, f.status::text,
                          (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id=s.document_id where s.fact_id=f.id)
                          from fact f where f.entity_id=%s and f.status<>'retired' order by f.attribute, f.statement""", (eid,)).fetchall()
        nq = c.execute("select count(*) from question q join question_link l on l.question_id=q.id where l.entity_id=%s and q.status='open'", (eid,)).fetchone()[0]
        L = [f"# {name}", "", f"Draft assembled {dt.date.today().isoformat()} from {len(fs)} facts. Nothing here is verified. "
             + (f"{nq} open questions concern this product." if nq else ""), ""]
        for head, attrs in HEADINGS:
            sel = [f for f in fs if f[1] in attrs]
            if not sel:
                continue
            L += [f"## {head}", ""]
            for f in sel[:40]:
                L.append(f"- {f[2]}" + (" **(disputed: two documents disagree)**" if f[3] == "disputed" else "") + f" _[{f[4]}]_")
            if len(sel) > 40:
                L.append(f"- and {len(sel) - 40} more.")
            L.append("")
        body = "\n".join(L)
        old = c.execute("select id, body_md, status::text from article where tenant_id=%s and slug=%s", (tid, "kb-" + sl)).fetchone()
        if old and old[2] != "draft":
            continue                                             # a person has taken this page on: leave it alone
        if old:
            aid = old[0]
            if old[1] != body:
                c.execute("update article set body_md=%s, version=version+1, updated_at=now() where id=%s", (body, aid))
        else:
            aid = c.execute("insert into article (tenant_id, entity_id, slug, title, body_md) values (%s,%s,%s,%s,%s) returning id", (tid, eid, "kb-" + sl, name, body)).fetchone()[0]
            made += 1
        with c.cursor() as cur:
            cur.executemany("insert into article_fact values (%s,%s,%s) on conflict do nothing", [(tid, aid, f[0]) for f in fs])
    log_run(c, tid, "truth.kb", made, 0, []); c.commit()
    n = c.execute("select count(*) from article where tenant_id=%s", (tid,)).fetchone()[0]
    c.close()
    out = m["_dir"] / "kb"; out.mkdir(exist_ok=True)
    c = db.connect()
    for sl, body in c.execute("select slug, body_md from article where tenant_id=%s", (tid,)):
        (out / f"{sl}.md").write_text(body)
    c.close()
    print(f"KB SUMMARY: {len(ents)} products with five or more facts, {made} new draft pages, {n} held; copies written to {out}")


# ------------------------------------------------------------------ status and export

def status(m):
    c = db.connect(); tid = tenant_id(c, m)
    one = lambda s: c.execute(s, (tid,)).fetchall()
    print("documents:", dict(one("select kind::text, count(*) from document where tenant_id=%s group by 1")))
    print("entities:", dict(one("select status::text||' '||kind::text, count(*) from entity where tenant_id=%s group by 1")))
    print("facts:", dict(one("select status::text, count(*) from fact where tenant_id=%s group by 1")),
          "| with a figure:", one("select count(*) from fact where tenant_id=%s and value_num is not null")[0][0],
          "| resting on 2+ documents:", one("select count(*) from (select fact_id from fact_source where tenant_id=%s group by 1 having count(distinct document_id)>1) x")[0][0])
    print("facts without a source:", one("select count(*) from fact f where tenant_id=%s and not exists (select 1 from fact_source s where s.fact_id=f.id)")[0][0])
    print("conflicts:", one("select count(*) from fact_conflict where tenant_id=%s and resolved_at is null")[0][0])
    print("questions:", dict(one("select origin::text||' p'||priority, count(*) from question where tenant_id=%s and status='open' group by 1 order by 1")))
    print("spend by step:", dict(one("select step, sum(spent_usd)::float from job_run where tenant_id=%s group by 1 having sum(spent_usd)>0")))
    c.close()


def export(m):
    c = db.connect(); tid = tenant_id(c, m)
    qs = c.execute("""select q.id, q.origin::text, q.priority, q.body, q.why_asked,
        (select string_agg(distinct e.name, ', ') from question_link l join entity e on e.id=l.entity_id where l.question_id=q.id),
        (select string_agg(distinct p.name, ', ') from question_link l join pain_point p on p.id=l.pain_point_id where l.question_id=q.id),
        (select count(*) from question_link l where l.question_id=q.id and l.thread_id is not null)
        from question q where q.tenant_id=%s and q.status='open' order by q.priority, q.origin, q.created_at""", (tid,)).fetchall()
    cf_ = {r[0]: r[1:] for r in c.execute("""select x.question_id, a.statement, b.statement,
        (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id=s.document_id where s.fact_id=a.id),
        (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id=s.document_id where s.fact_id=b.id)
        from fact_conflict x join fact a on a.id=x.fact_a join fact b on b.id=x.fact_b where x.tenant_id=%s""", (tid,))}
    nf = c.execute("select count(*), count(distinct entity_id) from fact where tenant_id=%s", (tid,)).fetchone()
    nd = c.execute("select count(*) from document where tenant_id=%s", (tid,)).fetchone()[0]
    c.close()
    title = {"conflict": "Our documents disagree", "onboarding": "Open from the audit", "thread": "People ask this in public and nothing we hold answers it", "gap": "A product's documents never say"}
    L = [f"# Questions for {m['tenant'].title()}", "",
         f"Built {dt.date.today().isoformat()} from {nd} documents holding {nf[0]} draft facts about {nf[1]} products and ranges. "
         f"{len(qs)} questions are open. None has been sent to anyone.", "",
         "**What was read.** " + m["scope"]["read"], "", "**What was not.** " + m["scope"]["not_read"], "",
         "Every fact is a draft until a named person at the company confirms it. A question marked priority 3 is the least urgent.", ""]
    for origin in ("conflict", "onboarding", "thread", "gap"):
        sel = [q for q in qs if q[1] == origin]
        if not sel:
            continue
        L += [f"## {title[origin]} ({len(sel)})", ""]
        for n, q in enumerate(sel, 1):
            L.append(f"{n}. **{q[3]}**  ")
            about = " · ".join(x for x in (q[5], q[6], f"{q[7]} forum threads" if q[7] else "") if x)
            L.append(f"   Priority {q[2]}" + (f" · {about}" if about else "") + "  ")
            if q[4]:
                L.append(f"   Why: {q[4]}  ")
            if q[0] in cf_:
                a, b, da, dbb = cf_[q[0]]
                L += [f"   - {da}: {a}", f"   - {dbb}: {b}"]
            L.append("")
    out = m["_dir"] / f"QUESTIONS-{m['tenant']}-{dt.date.today().isoformat()}.md"
    out.write_text("\n".join(L))
    print("wrote", out, f"({len(qs)} questions)")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    step, m, ok = sys.argv[1], manifest(sys.argv[2]), "--confirm" in sys.argv
    {"load": lambda: load(m), "extract": lambda: extract(m, ok), "facts": lambda: facts(m), "conflicts": lambda: conflicts(m, ok),
     "gaps": lambda: gaps(m), "threads": lambda: threads(m, ok), "status": lambda: status(m), "export": lambda: export(m),
     "recheck": lambda: recheck(m, ok), "kb": lambda: kb(m), "classify": lambda: classify(m, ok), "policy": lambda: policy(m)}.get(step, lambda: sys.exit(__doc__))()
