#!/usr/bin/env python3
"""uploads.py run [--no-analyse] -- read the documents companies have uploaded. Run every few minutes by cron.

For each upload waiting: fetch the file from the private bucket (service key, read at run time, never printed),
read its text in an isolated process, screen the name and the text on this machine (screen.py), then either
hold it for the company's admin (text discarded; only the name and the reason are kept) or store it as a document.
A file the admin released is read without the screen. A removed upload has its file deleted from the bucket.
Then, for each company with newly read documents and a known manifest, the truth steps run (extract, facts,
classify, conflicts, policy), under their own caps and a daily cap here. Facts resting only on uploads are
marked internal. Every read is recorded in job_run. Files are untrusted: hashed names, never executed.
"""
import hashlib, json, pathlib, re, subprocess, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import requests
import db, screen
import billing

HERE = pathlib.Path(__file__).parent
MANIFESTS = json.loads((HERE / "manifests.json").read_text()) if (HERE / "manifests.json").exists() else {}
DAILY_CAP = 5.00            # dollars of model spend per company per day from uploads; past it, analysis waits
MAX_BYTES = 40 * 1024 * 1024
import pypdf
LIB = str(pathlib.Path(pypdf.__file__).parent.parent)


def storage(method, path):
    k = db.secret_key()
    return requests.request(method, f"{db.SUPA_URL}/storage/v1/object/uploads/{path}", headers={"apikey": k, "authorization": "Bearer " + k}, timeout=120, stream=method == "GET")


def read_one(c, u, work):
    uid, tid, name, path, status = u
    r = storage("GET", path)
    if r.status_code != 200:
        return "failed", "the file could not be fetched from storage", None
    data = b""
    for part in r.iter_content(65536):
        data += part
        if len(data) > MAX_BYTES:
            return "failed", "the file is over 40 MB", None
    if status == "received":                                   # the name is checked before the contents are opened
        why = screen.by_name(name)
        if why:
            return "held", why, None
    f = work / (hashlib.sha256(path.encode()).hexdigest()[:24] + ".bin"); f.write_bytes(data)
    try:
        p = subprocess.run([sys.executable, "-I", str(HERE / "doc_text.py"), str(f), LIB], capture_output=True, text=True, timeout=180)
        got = json.loads(p.stdout) if p.returncode == 0 else None
    except (subprocess.TimeoutExpired, ValueError):
        got = None
    finally:
        f.unlink(missing_ok=True)
    if not got:
        return "failed", "we could not read this file. PDFs, Word documents and plain text are read", None
    body = re.sub(r"[ \t]+\n", "\n", got["text"]).replace("\x00", "").strip()
    if len(re.sub(r"\s", "", body)) < 200:
        return "failed", "no text could be read from it (a scanned PDF has pictures of pages, not text)", None
    if status == "received":
        why = screen.by_text(body)
        if why:
            return "held", why, None                           # the text is dropped here: it is not stored or sent anywhere
    h = hashlib.sha256(body.encode()).hexdigest()
    # The same document read by a different tool differs in spacing, so compare letters and digits only.
    same = c.execute("""select title from document where tenant_id=%s and gone_at is null
                        and md5(left(regexp_replace(lower(body), '[^a-z0-9]', '', 'g'), 20000)) = md5(left(regexp_replace(lower(%s), '[^a-z0-9]', '', 'g'), 20000)) limit 1""", (tid, body)).fetchone()
    if same:
        return "failed", f"we already hold this document as \"{same[0]}\"", None
    title = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name)[:200]
    if c.execute("select 1 from document where tenant_id=%s and kind='upload' and title=%s", (tid, title)).fetchone():
        title = f"{title} ({str(uid)[:8]})"
    kind = {"pdf": "PDF", "docx": "Word document", "text": "Text file"}[got["type"]]
    did = c.execute("""insert into document (tenant_id, kind, title, storage_path, content_hash, body, fetched_at, upload_id, doc_type, source_created_at, source_modified_at)
                       values (%s,'upload',%s,%s,%s,%s,now(),%s,%s,%s,%s) returning id""",
                    (tid, title, "uploads/" + path, h, body, uid, kind, got.get("created"), got.get("modified") or got.get("created"))).fetchone()[0]
    return "read", "", did


def run():
    c = db.connect(); n = {"read": 0, "held": 0, "failed": 0, "removed": 0}
    todo = c.execute("select id, tenant_id, name, storage_path, status from upload where status in ('received','released') order by created_at limit 40").fetchall()
    with tempfile.TemporaryDirectory(prefix="vc-upload-") as tmp:
        for u in todo:
            try:
                status, reason, did = read_one(c, u, pathlib.Path(tmp))
            except Exception as e:
                c.rollback(); status, reason, did = "failed", "something went wrong reading this file", None
                print("problem:", u[2][:60], type(e).__name__)
            c.execute("update upload set status=%s, reason=%s, document_id=%s, updated_at=now() where id=%s and status in ('received','released')", (status, reason, did, u[0]))
            c.execute("insert into job_run (tenant_id, step, n, spent_usd, problems) values (%s,'uploads.read',1,0,%s)", (u[1], json.dumps([{"file": u[2], "result": status, "reason": reason}])))
            c.commit(); n[status] += 1
            if status == "failed":
                storage("DELETE", u[3])
    for uid, path in c.execute("select id, storage_path from upload where status='removed' and reason <> 'file deleted'").fetchall():
        if storage("DELETE", path).status_code in (200, 400, 404):
            c.execute("update upload set reason='file deleted', updated_at=now() where id=%s", (uid,)); c.commit(); n["removed"] += 1
    waiting = c.execute("""select t.id, t.slug, count(*) from upload u join tenant t on t.id=u.tenant_id join document d on d.id=u.document_id
                           where u.status='read' group by 1,2""").fetchall()
    for tid, slug, k in waiting:
        m = MANIFESTS.get(slug)
        if "--no-analyse" in sys.argv or not m:
            print(f"{slug}: {k} read and waiting; " + ("analysis not run on request" if m else "no manifest set for this company")); continue
        spent = c.execute("select coalesce(sum(spent_usd),0) from job_run where tenant_id=%s and ran_at > now() - interval '24 hours' and step like 'truth.%%'", (tid,)).fetchone()[0]
        if not billing.runs(c, tid):
            print(f"{slug}: {k} read and waiting; this account's paid work is stopped"); continue
        if spent >= DAILY_CAP:
            print(f"{slug}: {k} read and waiting; today's analysis cap of ${DAILY_CAP:.2f} is reached"); continue
        ok = True
        for step in (["extract", "--confirm"], ["facts"], ["classify", "--confirm"], ["conflicts", "--confirm"], ["policy"]):
            p = subprocess.run([sys.executable, str(HERE / "truth.py"), step[0], m] + step[1:], capture_output=True, text=True)
            print(f"{slug} {step[0]}:", (p.stdout.strip().splitlines() or ["no output"])[-1][:200])
            if p.returncode:
                ok = False; print("problem:", slug, step[0], "failed"); break
        if not ok:
            continue
        # Rule 5: a fact that rests only on uploaded documents is internal until a person at the company says otherwise.
        c.execute("""update fact f set internal = true where f.tenant_id=%s and not f.internal and f.status <> 'verified'
                     and exists (select 1 from fact_source s where s.fact_id=f.id)
                     and not exists (select 1 from fact_source s left join document d on d.id=s.document_id where s.fact_id=f.id and (d.id is null or d.kind <> 'upload'))""", (tid,))
        subprocess.run([sys.executable, str(HERE / "versions.py"), slug], capture_output=True, text=True)   # does this upload look like a new version of something held?
        c.execute("""update upload u set status='analysed', updated_at=now() from document d
                     where d.id=u.document_id and u.tenant_id=%s and u.status='read' and d.analysed_at is not null""", (tid,))
        c.commit()
    c.close()
    if any(n.values()) or waiting:
        print("UPLOADS SUMMARY:", n)


if __name__ == "__main__":
    run() if sys.argv[1:2] == ["run"] else sys.exit(__doc__)
