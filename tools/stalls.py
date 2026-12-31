#!/usr/bin/env python3
"""stalls.py -- nobody watches a spinner over work that has stopped.

    stalls.py run        one look (cron runs this every minute, on its own: it does not depend on the job worker,
                         because the worker being down is one of the things it looks for)
    stalls.py list       what is open now

Covers the free check's stages and a paying company's set-up (its jobs in the days after it paid). Three ways work
stops, not one:
    no_heartbeat    a job is marked running and its worker has gone quiet
    not_picked_up   a job is due and nothing has taken it: the worker is not running
    not_queued      a stage finished and the next was never queued
and two more that need no guessing: too_long (running past its longest time, worker still alive) and failed.

What is done about it:
    - a stalled stage is tried once more: a dead job is put back in the queue, a missing one is queued;
    - if a free check's stage stalls again it is marked failed, the stages after it run, and the page says which part
      is missing and that we have been told;
    - a job that is still alive is never stopped, and nothing is ever stopped or failed for a paying company: its
      work is put back in the queue and the operator is told at once;
    - the operator is told once for each check or set-up, not once a retry; the person once, if results will be late.
A job that nothing has picked up cannot be retried into working. It is reported, not failed.
"""
import datetime as dt, json, sys
import db

MAX_RUNNING = 3            # read from jobs at run time when it can be; a due job waits honestly while the worker is full
WHAT = {"no_heartbeat": "its worker stopped part-way", "not_picked_up": "it was due and nothing took it: the job worker may not be running",
        "not_queued": "the stage before it finished and it was never queued", "too_long": "it has run past its longest time and is still running", "failed": "it failed"}


def _tell(c, tid, item_id, message, send, paying=False):
    """The operator is told once for a company's check or set-up. Later items are marked as known without a second message."""
    first = not c.execute("select 1 from stall_item where tenant_id=%s and told_at is not null and cleared_at is null", (tid,)).fetchone()
    if first:
        try:
            send(message, "error" if paying else "warning")
        except Exception:
            pass
    c.execute("update stall_item set told_at=now() where id=%s", (item_id,))
    return first


def _item(c, tid, job_id, kind, what, paying, seconds, error=""):
    """The open record for this stage or job, made if there is none. Returns (id, new, retried, failed)."""
    r = c.execute("select id, retried_at is not null, failed_at is not null from stall_item where tenant_id=%s and kind=%s and cleared_at is null order by id desc limit 1", (tid, kind)).fetchone()
    if r:
        c.execute("update stall_item set last_seen=now(), seconds=greatest(seconds, %s), what=%s, job_id=coalesce(%s, job_id), last_error=case when %s <> '' then %s else last_error end where id=%s", (int(seconds), what, job_id, error, error[:300], r[0]))
        return r[0], False, r[1], r[2]
    i = c.execute("insert into stall_item (tenant_id, job_id, kind, what, paying, seconds, last_error) values (%s,%s,%s,%s,%s,%s,%s) returning id", (tid, job_id, kind, what, paying, int(seconds), error[:300])).fetchone()[0]
    return i, True, False, False


def _busy(c, tid):
    """Is a due job waiting for an honest reason: another of this company's jobs is running, or the worker is full?"""
    return bool(c.execute("select exists (select 1 from job where state='running' and tenant_id is not distinct from %s and coalesce(heartbeat_at, started_at) > now() - interval '3 minutes') or (select count(*) from job where state='running') >= %s", (tid, MAX_RUNNING)).fetchone()[0])


def sweep(c, now=None, send=None, notify=None, only=None):
    """One look. now is the clock (the self-test moves it instead of waiting, and names the only companies it may
    touch). Returns a list of what was done, in words."""
    global MAX_RUNNING
    try:
        import jobs
        MAX_RUNNING = jobs.MAX_RUNNING
    except Exception:
        pass
    if send is None:
        import alert
        send = alert.send
    now = now or dt.datetime.now(dt.timezone.utc)
    s = c.execute("select stall_pickup_s, stall_heartbeat_s, setup_watch_days from signup_settings").fetchone()
    did = []

    # ---------------------------------------------------------------- free checks
    for fid, tid, chain, name, test in c.execute("""select f.id, f.tenant_id, f.chain, t.name, f.test from free_check f join tenant t on t.id=f.tenant_id
                                                    where f.state in ('queued','running') and f.subscribed_at is null and f.start_after <= %s and (%s::uuid[] is null or f.tenant_id = any(%s::uuid[]))""", (now, only, only)).fetchall():
        stages = c.execute("select free_check_stages(f, %s) from free_check f where f.id=%s", (now, fid)).fetchone()[0]
        label = "%s%s" % (name, " (a test)" if test else "")
        for st in stages:
            kind = "free." + st["key"]
            j = c.execute("select id, state, started_at, heartbeat_at, run_after, error, attempts, max_attempts from job where chain=%s and kind=%s order by id desc limit 1", (chain, kind)).fetchone()
            if st["state"] == "failed" and j and j[1] == "failed":                     # the stage gave up by itself, twice
                i, new, _r, failed = _item(c, tid, j[0], kind, "failed", False, 0, j[5] or "")
                if not failed:
                    c.execute("update stall_item set failed_at=now() where id=%s", (i,))
                    _tell(c, tid, i, "VeroContext: the free check for %s has a part that failed: %s. %s. The other stages run on, and the person sees which part is missing. It is in red on the System page, with a retry button." % (label, st["label"], (j[5] or "no error recorded")[:160]), send)
                    did.append("%s: %s failed; operator told" % (label, kind)); _late(c, tid, i, notify, did, label)
                continue
            if not st["stalled"]:
                continue
            if j is None:
                what = "not_queued"
            elif j[1] == "running":
                silent = (now - (j[3] or j[2])).total_seconds() > s[1]
                what = "no_heartbeat" if silent else "too_long"
            else:
                what = "not_picked_up"
                if _busy(c, tid):
                    continue
            secs = (now - ((j[2] if j and j[1] == "running" else j[4]) if j else now)).total_seconds() if j else s[0]
            i, new, retried, failed = _item(c, tid, j[0] if j else None, kind, what, False, max(secs, 0), (j[5] if j else "") or "")
            if failed:
                continue
            if what in ("not_picked_up", "too_long"):                                  # nothing a retry can do; say so once
                if not c.execute("select told_at is not null from stall_item where id=%s", (i,)).fetchone()[0]:
                    _tell(c, tid, i, "VeroContext: the free check for %s is stuck at \"%s\": %s. It is in red on the System page." % (label, st["label"], WHAT[what]), send)
                    did.append("%s: %s %s; operator told" % (label, kind, what)); _late(c, tid, i, notify, did, label)
            elif not retried:                                                          # tried once more
                if what == "not_queued":
                    jid = c.execute("insert into job (tenant_id, kind, args, chain, run_after, max_attempts) values (%s,%s,'{}'::jsonb,%s,%s,2) returning id", (tid, kind, chain, now)).fetchone()[0]
                    c.execute("update stall_item set job_id=%s where id=%s", (jid, i))
                else:
                    c.execute("update job set state='queued', run_after=%s, started_at=null, heartbeat_at=null, error=%s where id=%s and state='running'", (now, "put back in the queue: " + WHAT[what], j[0]))
                c.execute("update stall_item set retried_at=now() where id=%s", (i,))
                did.append("%s: %s %s; tried once more" % (label, kind, what))
            else:                                                                      # stalled again: this part is given up, the rest runs
                if j:
                    c.execute("update job set state='failed', finished_at=now(), error=%s where id=%s and state in ('running','queued')", ("stalled twice: " + WHAT[what], j[0]))
                c.execute("""update free_check set stages = (select jsonb_agg(case when x.s->>'key' = %s then x.s || jsonb_build_object('state', 'failed', 'note', 'Stopped twice without finishing.') else x.s end order by x.o)
                                                              from jsonb_array_elements(stages) with ordinality x(s, o)) where id=%s""", (st["key"], fid))
                c.execute("update stall_item set failed_at=now(), last_error=%s where id=%s", ("stalled twice: " + WHAT[what], i))
                _tell(c, tid, i, "VeroContext: the free check for %s lost a part: \"%s\" stalled twice (%s) and is marked failed. The stages after it run on, and the person sees which part is missing. It is in red on the System page, with a retry button." % (label, st["label"], WHAT[what]), send)
                did.append("%s: %s stalled twice; marked failed; operator told" % (label, kind)); _late(c, tid, i, notify, did, label)
            break                                                                       # one stage of a check at a time: the later ones wait on it
        c.commit()

    # ---------------------------------------------------------------- a paying company's set-up. Nothing here stops or fails anything.
    for tid, name in c.execute("select id, name from tenant t where setup_watched(t.id) and (%s::uuid[] is null or t.id = any(%s::uuid[]))", (only, only)).fetchall():
        for jid, kind, state, started, beat, run_after, error, longest in c.execute("""
                select j.id, j.kind, j.state, j.started_at, j.heartbeat_at, j.run_after, j.error, (select longest_s from stage_time x where x.kind = j.kind)
                  from job j where j.tenant_id = %s and j.created_at > %s - make_interval(days => %s) and j.state in ('queued', 'running', 'failed') order by j.id""", (tid, now, s[2])).fetchall():
            what = secs = None
            if state == "failed":
                what, secs = "failed", 0
            elif state == "running" and (now - (beat or started)).total_seconds() > s[1]:
                what, secs = "no_heartbeat", (now - started).total_seconds()
            elif state == "running" and longest and (now - started).total_seconds() > longest:
                what, secs = "too_long", (now - started).total_seconds()
            elif state == "queued" and run_after <= now and (now - run_after).total_seconds() > s[0] and not _busy(c, tid) \
                    and not c.execute("select 1 from job k where k.chain = (select chain from job where id=%s) and k.id < %s and k.state in ('queued','running')", (jid, jid)).fetchone():
                what, secs = "not_picked_up", (now - run_after).total_seconds()
            if not what:
                continue
            i, new, retried, _f = _item(c, tid, jid, kind, what, True, secs, error or "")
            if what == "failed" and new:
                c.execute("update stall_item set failed_at=now() where id=%s", (i,))
            if what == "no_heartbeat" and not retried:                                  # its worker died: back in the queue, where the worker takes it again
                c.execute("update job set state='queued', run_after=%s, started_at=null, heartbeat_at=null, attempts=greatest(attempts-1, 0), error=%s where id=%s and state='running'", (now, "put back in the queue: " + WHAT[what], jid))
                c.execute("update stall_item set retried_at=now() where id=%s", (i,))
            if new:
                first = _tell(c, tid, i, "VeroContext, a PAYING CUSTOMER: the set-up for %s is not moving. %s: %s. %s Nothing of theirs was stopped. It is in red on the System page, with a retry button." % (
                    name, kind, WHAT[what], ("Last error: " + error[:140] + ".") if error else ""), send, paying=True)
                did.append("%s (paying): %s %s%s" % (name, kind, what, "; operator told at once" if first else ""))
        c.commit()

    # ---------------------------------------------------------------- what has mended is taken off the list
    n = c.execute("""update stall_item i set cleared_at = now() where i.cleared_at is null and (%s::uuid[] is null or i.tenant_id = any(%s::uuid[])) and (
                       (i.job_id is not null and exists (select 1 from job j where j.id = i.job_id and j.state = 'done'))
                       or (i.kind like 'free.%%' and exists (select 1 from free_check f, jsonb_array_elements(f.stages) x where f.tenant_id = i.tenant_id and 'free.' || (x->>'key') = i.kind and x->>'state' = 'done'))
                       or (i.failed_at is null and i.job_id is not null and i.what in ('not_picked_up', 'no_heartbeat') and exists (select 1 from job j where j.id = i.job_id and j.state = 'running' and coalesce(j.heartbeat_at, j.started_at) > %s - interval '2 minutes')))
                     returning 1""", (only, only, now)).fetchall()
    c.commit()
    if n:
        did.append("%d mended and taken off the list" % len(n))
    return did


def _late(c, tid, item_id, notify, did, label):
    """The person is written to once if their results will be late or partial. Needs the switch and approved wording."""
    if c.execute("select 1 from stall_item where tenant_id=%s and person_told_at is not null", (tid,)).fetchone():
        return
    if notify is None:
        import signup
        notify = signup.notify
    r = notify(c, tid, "late")
    if r == "email sent":
        c.execute("update stall_item set person_told_at=now() where id=%s", (item_id,))
    did.append("%s: the person: %s" % (label, r))


def main():
    a = sys.argv[1:]; c = db.connect()
    if a[:1] == ["run"]:
        for line in sweep(c):
            print("%s %s" % (dt.datetime.now().isoformat(timespec="seconds"), line), flush=True)
    elif a[:1] == ["list"]:
        for r in c.execute("select i.id, coalesce(t.name,''), i.kind, i.what, i.paying, i.seconds, i.retried_at is not null, i.failed_at is not null, i.told_at is not null, i.last_error from stall_item i left join tenant t on t.id=i.tenant_id where i.cleared_at is null order by i.paying desc, i.id").fetchall():
            print(json.dumps(r, default=str))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
