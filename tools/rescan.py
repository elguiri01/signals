#!/usr/bin/env python3
"""rescan.py -- read a company's website again, and deal with what has changed. Job kind truth.rescan.

  python3 tools/jobs.py run COMPANY truth.rescan            scan the site now and apply what changed
  arg {"dry": true}    scan and report what would change; apply nothing, read nothing

The scan itself is scan.py, run as the company's website source says (robots.txt obeyed unless the owner said
otherwise, one page every few seconds, an honest user agent, the company's own site only). Then, page by page:

  unchanged   nothing happens
  changed     the new text replaces the old, the page is marked to be read again, and every fact whose quoted words
              are no longer on the page (and that no other document supports) goes back to a person, with the reason
  new         stored as a document and read
  missing     counted; a page missing from two scans running is marked as gone
  new PDFs    listed for a person. Files are never fetched here.

Two guards. If the scan did not finish, or returned fewer than 60%% of the pages we hold, nothing is marked missing.
If more than 25%% of the pages we hold look changed, nothing is applied at all: the scanner removes text that repeats
across pages, so a change to the site's menu can make every page look different, and re-reading a whole site by
mistake costs money and unsettles good facts. A person is asked to look (the watch shows it).

Then the changed and new pages are read: extract, facts, classify, contradictions, policy, second check. Paid, under
the company's daily cap; estimated before anything is spent.
"""
import hashlib, json, pathlib, re, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import jobs
from jobs import handler

WORK = HERE.parent / "work"
MAX_CHANGED = 0.25


def manifest_for(c, tid, slug):
    """The manifest the truth steps need. A company set up by hand has one on disk; any other gets one written from
    the database, so a new company needs no file made for it."""
    known = json.loads((HERE / "manifests.json").read_text()).get(slug) if (HERE / "manifests.json").exists() else None
    if known and pathlib.Path(known).exists():
        return known
    d = WORK / slug; d.mkdir(parents=True, exist_ok=True)
    ents = [{"kind": k, "relation": r, "name": n, "slug": s, "category": (a or {}).get("category") or "all", "note": (a or {}).get("note") or "", "aliases": al or []}
            for k, r, n, s, a, al in c.execute("""select e.kind::text, e.relation::text, e.name, e.slug, e.attributes, (select array_agg(alias) from entity_alias x where x.entity_id=e.id)
                                                  from entity e where e.tenant_id=%s and e.status='active'""", (tid,)).fetchall()]
    (d / "manifest.json").write_text(json.dumps({"tenant": slug, "entities": ents, "documents": [], "questions": []}, indent=1))
    return str(d / "manifest.json")


def bare(s):
    """Letters and digits only. A scan may lay a table out differently from the last one (cells split by bars, or by
    spaces, or by lines), and that is not the page changing: on 28 December 2026 a stricter comparison sent back 60
    facts of which 46 were still on their pages."""
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def apply_scan(c, tid, scan, own, finished=True, dry=False):
    """Compare a scan with the documents held. Returns what was found; changes the database unless dry."""
    import truth
    held = {u: (i, h, m) for i, u, h, m in c.execute("select id, url, content_hash, missing_scans from document where tenant_id=%s and kind='page' and gone_at is null and url is not null", (tid,)).fetchall()}
    pages = {p["url"]: p for p in scan.get("pages", []) if p.get("url") and len(p.get("body") or "") >= 200}
    new = [u for u in pages if u not in held]
    changed = [u for u in pages if u in held and hashlib.sha256(pages[u]["body"].replace("\x00", "").encode()).hexdigest() != held[u][1]]
    ours = [u for u in held if any(re.match(r"https?://([a-z0-9-]+\.)*%s/" % re.escape(d), u + "/") for d in own)]
    missing = [u for u in ours if u not in pages]
    res = {"scanned": scan.get("scanned"), "pages": len(pages), "n_held": len(held), "new": len(new), "changed": len(changed), "missing": len(missing), "gone": 0, "facts_sent_back": 0}
    pdfs_held = {r[0] for r in c.execute("select url from document where tenant_id=%s and url is not null", (tid,)).fetchall()}
    stem = lambda n: re.sub(r"(-\d{1,2})+$", "", re.sub(r"\.pdf$", "", n, flags=re.I).lower())      # WordPress adds -1, -2 when the same file is uploaded again
    names = {stem((u or "").rsplit("/", 1)[-1]) for u in pdfs_held} | {stem(r[0]) for r in c.execute("select title from document where tenant_id=%s and kind::text in ('pdf','upload')", (tid,)).fetchall()}
    noted = set((c.execute("select config->'pdf_notes' from source where tenant_id=%s and kind='website'", (tid,)).fetchone() or [None])[0] or {})   # links a person already knows cannot be fetched
    res["new_pdfs"] = [u for u in scan.get("pdfs", []) if u not in pdfs_held and u not in noted and stem(u.rsplit("/", 1)[-1].split("?")[0]) not in names][:40]
    if held and len(changed) > MAX_CHANGED * len(held) and not scan.get("force"):
        res["held"] = ("%d of the %d pages we hold look changed. That is more than a quarter, which usually means the site's shared text (menu, footer) changed, not the pages. "
                       "Nothing was applied. Run it again with {\"force\": true} if the change is real." % (len(changed), len(held)))
        return dict(res, applied=False, read=[])
    if dry:
        return dict(res, applied=False, read=[], examples={"new": new[:5], "changed": changed[:5], "missing": missing[:5]})
    for u in changed:
        body = pages[u]["body"].replace("\x00", ""); did = held[u][0]
        tight = bare(body)
        c.execute("update document set body=%s, content_hash=%s, title=%s, analysed_at=null, changed_at=now(), missing_scans=0 where id=%s", (body, hashlib.sha256(body.encode()).hexdigest(), pages[u]["title"][:200], did))
        for fid, in c.execute("""select distinct f.id from fact f join fact_source s on s.fact_id=f.id where s.document_id=%s and f.status in ('accepted','draft')
                                 and not exists (select 1 from fact_source o where o.fact_id=f.id and o.document_id is distinct from %s)""", (did, did)).fetchall():
            quotes = [bare(q[0]) for q in c.execute("select quote from fact_source where fact_id=%s and document_id=%s", (fid, did)).fetchall()]
            if quotes and not any(q and q in tight for q in quotes):
                c.execute("update fact set check_result='not_stated', check_note=%s, checked_at=now() where id=%s",
                          ("The page changed and no longer says this (seen %s). Confirm it from another source, or retire it." % (scan.get("scanned") or "at the last scan"), fid))
                res["facts_sent_back"] += 1
    for u in new:
        body = pages[u]["body"].replace("\x00", "")
        c.execute("insert into document (tenant_id, kind, url, title, content_hash, body, fetched_at) values (%s,'page',%s,%s,%s,%s,now())", (tid, u, pages[u]["title"][:200], hashlib.sha256(body.encode()).hexdigest(), body))
    c.execute("update document set missing_scans=0 where tenant_id=%s and kind='page' and url = any(%s) and missing_scans<>0", (tid, list(pages)))
    if finished and len(pages) >= 0.6 * max(len(ours), 1):
        for u in missing:
            if held[u][2] >= 1:
                c.execute("update document set gone_at=now(), missing_scans=missing_scans+1 where id=%s", (held[u][0],)); res["gone"] += 1
            else:
                c.execute("update document set missing_scans=missing_scans+1 where id=%s", (held[u][0],))
    elif missing:
        res["note"] = "the scan was incomplete, so no page was counted as missing"
    if res["facts_sent_back"]:
        c.execute("select apply_policy(%s)", (tid,))
    return dict(res, applied=True, read=changed + new)


@handler("truth.rescan")
def rescan(ctx):
    c, tid, T = ctx.c, ctx.tid, ctx.tenant
    web = c.execute("select id, config from source where tenant_id=%s and kind='website'", (tid,)).fetchone()
    if not web or not (web[1] or {}).get("domain"):
        raise jobs.Refuse("this company has no website set as a source")
    WORK.joinpath(T["slug"]).mkdir(parents=True, exist_ok=True)
    out = WORK / T["slug"] / "site-scan.json"
    p = subprocess.run([sys.executable, str(HERE / "sources.py"), "scan", T["slug"], str(out)], capture_output=True, text=True, timeout=5400)
    problems = [l.strip()[9:] for l in p.stdout.splitlines() if l.strip().startswith("problem:")][:8]
    if not out.exists() or (p.returncode and not json.loads(out.read_text() or "{}").get("pages")):
        raise RuntimeError("the scan did not produce anything: " + (p.stdout.strip().splitlines() or p.stderr.strip().splitlines() or ["no output"])[-1][:200])
    scan = json.loads(out.read_text()); scan["force"] = bool(ctx.args.get("force"))
    own = [web[1]["domain"]] + list(web[1].get("extra_domains") or [])
    res = apply_scan(c, tid, scan, own, finished=p.returncode == 0, dry=bool(ctx.args.get("dry")))
    read = res.pop("read", [])
    c.execute("update source set last_result=%s where id=%s", (json.dumps(res), web[0])); c.commit()
    summary = "%d pages scanned against %d held: %d new, %d changed, %d missing (%d now marked gone), %d PDFs we do not hold" % (res["pages"], res["n_held"], res["new"], res["changed"], res["missing"], res["gone"], len(res["new_pdfs"]))
    if not res.get("applied"):
        return 0, summary + ("; NOTHING APPLIED, too many pages look changed" if res.get("held") else "; nothing applied: a trial run"), problems
    if read:
        import truth
        parts = sum(len(truth.chunks(b)) for b, in c.execute("select body from document where tenant_id=%s and analysed_at is null and gone_at is null", (tid,)).fetchall())
        ctx.check_cap(parts * truth.EST_CHUNK * 1.6)
        m = manifest_for(c, tid, T["slug"])
        for step in (["extract", "--confirm"], ["facts"], ["classify", "--confirm"], ["conflicts", "--confirm"], ["policy"]):
            q = subprocess.run([sys.executable, str(HERE / "truth.py"), step[0], m] + step[1:], capture_output=True, text=True, timeout=3600)
            if q.returncode:
                problems.append("%s failed: %s" % (step[0], (q.stdout.strip().splitlines() or q.stderr.strip().splitlines() or ["no output"])[-1][:160])); break
        q = subprocess.run([sys.executable, str(HERE / "verify_facts.py"), T["slug"], "--confirm"], capture_output=True, text=True, timeout=3600)
        for step, usd in c.execute("select step, sum(spent_usd) from job_run where tenant_id=%s and ran_at >= (select started_at from job where id=%s) and (step like 'truth.%%' or step like 'verify%%') group by 1", (tid, ctx.job_id)).fetchall():
            if usd:
                ctx.spend("anthropic", float(usd), step)
        summary += "; %d pages read again, %d facts sent back to a person" % (len(read), res["facts_sent_back"])
    return len(read), summary + "; spent $%.2f" % ctx.spent, problems
