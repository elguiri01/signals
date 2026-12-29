#!/usr/bin/env python3
"""forum_reddit.py -- Reddit as a source for the tracker, through reddit_api.py (reads only). Job kinds:

    tracker.reddit_scan       once a day: newest posts in the watched subreddits and for the watched searches
    tracker.reddit_backfill   dates, text and closed state for Reddit conversations a search found
    tracker.follow            re-read conversations someone marked as replied to; tell the operator when replies arrive

What is watched is tracker_state.config.reddit. Every read is one row in spend. A post with no filter word is kept
and ruled off topic, never sent to a model.
"""
import datetime as dt, re
from jobs import handler, Refuse
from forum import new_thread

FOLLOW_DAYS = 14          # a conversation is followed for two weeks after the reply, then left alone


def day(ts):
    try:
        return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).date()
    except Exception:
        return None


def post_id(url):
    m = re.search(r"/comments/([a-z0-9]+)", url or "")
    return m.group(1) if m else None


@handler("tracker.reddit_scan")
def scan(ctx):
    import reddit_api as ra
    c, tid, cfg = ctx.c, ctx.tid, ctx.cfg
    R = cfg.get("reddit")
    if not R:
        return 0, "Reddit is not set up for this company", []
    care, today = re.compile(cfg["care_terms"], re.I), dt.date.today()
    todo = [("sub", s) for s in R.get("subreddits", [])] + [("search", q) for q in R.get("queries", [])]
    cap = min(len(todo), R.get("max_calls_per_scan", 40))
    ctx.check_cap(cap * ra.READ_COST)
    cl, new, kept, seen, bad = ra.Client(cap), 0, 0, 0, []
    known = {post_id(u) for (u,) in c.execute("select url from thread where tenant_id=%s and host like '%%reddit.com'", (tid,))}
    for kind, what in todo:
        if cl.calls >= cap:
            bad.append("%s %s: the cap on reads for one scan was reached" % (kind, what)); continue
        if kind == "sub":
            d, err = cl.read("/api/reddit/posts", subreddit=what, sort="new", limit=100)
        else:
            d, err = cl.read("/api/reddit/search", q=what, sort="new", limit=50)
        ctx.spend("redditapis", ra.READ_COST, "%s %s" % (kind, what))
        if err:
            bad.append("%s %s: %s" % (kind, what, err)); continue
        for p in d.get("posts") or []:
            if not p.get("id") or p.get("stickied"):
                continue
            if p["id"] in known:
                seen += 1; continue
            known.add(p["id"])
            url = "https://www.reddit.com" + p["permalink"]
            text, when = (p.get("text") or "").strip(), day(p.get("created_utc")) or today
            th, was_new = new_thread(c, tid, url, host="reddit.com", registered=True, title=(p.get("title") or "")[:300], snippet=text[:600], first_seen=today,
                                     last_seen=today, fetched=True, basis="reddit",
                                     fetch_note="first post only, from the Reddit data service" if text else "title only: the search listing carries no text",
                                     excerpt=text[:2600], first_post=when, last_post=when, locked=bool(p.get("locked") or p.get("archived")))
            if not was_new:
                seen += 1; continue
            c.execute("insert into thread_hit (tenant_id, run_date, route, query, thread_id) values (%s,%s,'reddit',%s,%s) on conflict do nothing", (tid, today, "%s:%s" % (kind, what), th))
            new += 1
            if care.search((p.get("title") or "") + " " + text):
                kept += 1
            else:
                c.execute("""update thread set label='off_topic', family='none', uk='unknown', answered='unknown', has_error=false,
                             reason='rule: no filter word in the Reddit post, not sent to the model' where id=%s""", (th,))
        c.commit()
    return new, "%d reads; %d new posts, %d already known; %d of the new carry a filter word and go on to be read" % (cl.calls, new, seen, kept), bad


@handler("tracker.reddit_backfill")
def backfill(ctx):
    import reddit_api as ra
    c, tid = ctx.c, ctx.tid
    rows = [(i, u, post_id(u)) for i, u in c.execute("""select id, url from thread where tenant_id=%s and host like '%%reddit.com'
                                                        and basis in ('snippet', 'none') and first_post is null""", (tid,))]
    rows = [r for r in rows if r[2]]
    if not rows:
        return 0, "every Reddit conversation has its date", []
    n = -(-len(rows) // 100)
    ctx.check_cap(n * ra.READ_COST)
    cl, done, bad = ra.Client(n), 0, []
    for k in range(0, len(rows), 100):
        part = rows[k:k + 100]
        d, err = cl.read("/api/reddit/by_id/" + ",".join("t3_" + i for _t, _u, i in part))
        ctx.spend("redditapis", ra.READ_COST, "dates for %d posts" % len(part))
        if err:
            bad.append(err); continue
        got = {p["id"]: p for p in (d.get("posts") or [])}
        for th, _u, i in part:
            p = got.get(i)
            if not p:
                continue
            when, text = day(p.get("created_utc")), (p.get("text") or "").strip()
            c.execute("""update thread set first_post=%s, last_post=coalesce(last_post, %s), locked=%s, excerpt=case when excerpt='' then %s else excerpt end,
                         fetch_note=fetch_note || '; date and closed state from the Reddit data service' where id=%s""",
                      (when, when, bool(p.get("locked") or p.get("archived")), text[:2600], th))
            done += 1
        c.commit()
    return done, "%d reads, %d of %d conversations dated" % (cl.calls, done, len(rows)), bad


@handler("tracker.follow")
def follow(ctx):
    """Conversations somebody marked as replied to: has anyone answered since? The first look records the count."""
    import reddit_api as ra
    c, tid, cfg = ctx.c, ctx.tid, ctx.cfg
    rows = [(i, u, t, n) for i, u, t, n in c.execute("""select t.id, t.url, t.title, t.follow_comments from mark m join thread t on t.id=m.thread_id
                                                        where m.tenant_id=%s and m.status='commented' and m.marked_at >= now() - make_interval(days => %s)
                                                          and t.url like '%%reddit.com%%'""", (tid, FOLLOW_DAYS)) if post_id(u)]
    if not rows:
        return 0, "nothing marked as replied to on Reddit in the last %d days" % FOLLOW_DAYS, []
    cap = min(len(rows), (cfg.get("reddit") or {}).get("max_calls_per_follow", 30))
    ctx.check_cap(cap * ra.READ_COST)
    cl, moved, bad = ra.Client(cap), [], []
    for th, u, title, old in rows[:cap]:
        d, err = cl.read("/api/reddit/by_id/t3_" + post_id(u))
        ctx.spend("redditapis", ra.READ_COST, "replies on one post")
        p = ((d or {}).get("posts") or [None])[0]
        if err or not p:
            bad.append("%s: %s" % (u, err or "post not returned")); continue
        n = int(p.get("comments") or 0)
        if old is None:
            c.execute("update thread set follow_comments=%s, follow_checked=now() where id=%s", (n, th))
        elif n > old:
            c.execute("update thread set follow_comments=%s, follow_checked=now(), follow_changed=now() where id=%s", (n, th))
            moved.append((th, u, title or "", n - old))
        else:
            c.execute("update thread set follow_checked=now() where id=%s", (th,))
    c.commit()
    sent = "none to send"
    if moved:
        msg = "%s: new replies on %d conversation(s) you replied to\n" % (ctx.tenant["name"], len(moved)) + "\n".join("- %s (+%d)\n  %s" % (t[:80], k, u) for _i, u, t, k in moved)
        try:
            import alert as notify
            notify.send(msg, "info"); sent = "sent to the operator"
            c.execute("update thread set follow_notified=now() where id = any(%s)", ([m[0] for m in moved],))
        except Exception as e:
            sent = "NOT SENT (%s)" % type(e).__name__
    return len(moved), "%d reads, %d conversations with new replies, notification %s" % (cl.calls, len(moved), sent), bad
