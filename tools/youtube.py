#!/usr/bin/env python3
"""youtube.py -- reading a company's own YouTube transcripts.

    youtube.py status              every connected channel, what has been read, today's allowance
    youtube.py read COMPANY        one run for one company now (the same as the youtube.read job)
    youtube.py revoke              tell Google about every channel a company has disconnected, and destroy its token

How it works. The channel's owner signs in with Google (app/youtube.js) and the permission is kept as a refresh token
in the database's vault. With it we ask the YouTube Data API for two things only: the list of the channel's uploads,
and each video's caption track. Nothing is scraped, nothing is written to the channel, and nothing is read without
that permission.

Rules:
  - Public videos only. A private or unlisted video is listed as not read and its captions are never asked for.
  - A caption track written by a person is preferred to one YouTube made from the sound. Which it was is recorded.
  - Every transcript passes the same screen as an uploaded file before it is stored. One that trips it is held and
    its text is dropped.
  - Google allows 10,000 units a day for the whole project; a transcript costs 250 (50 to list the tracks, 200 to
    fetch one). The day's budget and the number of videos for one company in one run are settings. When the day's
    budget is used the rest waits, and the Sources screen says so.
  - The API is free, so nothing goes in the spend log. The units used are counted in youtube_quota.

The Google client's id and secret are read from the key file at the moment of use, never printed.
"""
import datetime as dt, hashlib, html, json, re, sys
import requests
import db, jobs, screen
from jobs import handler

API = "https://www.googleapis.com/youtube/v3/"
TOKEN, REVOKE = "https://oauth2.googleapis.com/token", "https://oauth2.googleapis.com/revoke"
COST = {"playlistItems": 1, "channels": 1, "videos": 1, "captions": 50, "captions/download": 200}


class NoAllowance(Exception):
    """The day's budget of Google's units is used. Nothing is wrong; the rest waits for tomorrow."""


class Withdrawn(Exception):
    """Google no longer accepts the permission: the owner withdrew it, or it expired."""


def client():
    try:
        with open(db.KEYS) as f:
            g = json.load(f).get("google_youtube") or {}
    except Exception:
        g = {}
    return (g.get("client_id"), g.get("client_secret")) if g.get("client_id") and g.get("client_secret") else None


def http(method, url, **kw):
    return requests.request(method, url, timeout=40, **kw)


def charge(c, units):
    """Count the units before they are spent. Raises NoAllowance if the day's budget would be passed."""
    lim = c.execute("select units_day from youtube_settings").fetchone()[0]
    r = c.execute("""insert into youtube_quota (day, units) values ((now() at time zone 'utc')::date, %s)
                     on conflict (day) do update set units = youtube_quota.units + %s where youtube_quota.units + %s <= %s returning units""", (units, units, units, lim)).fetchone()
    if not r or r[0] > lim:
        if r:
            c.execute("update youtube_quota set units = units - %s where day = (now() at time zone 'utc')::date", (units,))
        c.commit(); raise NoAllowance()
    c.commit()


def access(c, source_id, web=http):
    """A short-lived access token from the stored permission. Raises Withdrawn when Google refuses it."""
    cl = client()
    if not cl:
        raise jobs.Refuse("no Google client is set up for YouTube")
    tok = c.execute("select d.decrypted_secret from source_grant g join vault.decrypted_secrets d on d.id = g.secret_id where g.source_id=%s and g.revoked_at is null", (source_id,)).fetchone()
    if not tok:
        raise Withdrawn("this channel is not connected")
    r = web("POST", TOKEN, data={"client_id": cl[0], "client_secret": cl[1], "refresh_token": tok[0], "grant_type": "refresh_token"})
    if r.status_code == 400 and "invalid_grant" in r.text:
        raise Withdrawn("Google no longer accepts the permission for this channel. Its owner needs to connect it again.")
    if r.status_code != 200:
        raise RuntimeError("Google's sign-in service answered %s" % r.status_code)
    return r.json()["access_token"]


def ask(c, token, what, web=http, **params):
    charge(c, COST[what])
    r = web("GET", API + what, params=params, headers={"authorization": "Bearer " + token})
    if r.status_code == 401:
        raise Withdrawn("Google no longer accepts the permission for this channel. Its owner needs to connect it again.")
    if r.status_code == 403 and "quota" in r.text.lower():
        raise NoAllowance()
    return r


# ------------------------------------------------------------------ the transcript as text
def vtt_text(vtt):
    """WebVTT captions as plain paragraphs, one a minute or so, each starting with its time. Captions made from the
    sound repeat each line as it scrolls; a line already said is not said again."""
    out, para, last, start, mark = [], [], None, None, None
    for block in re.split(r"\n\s*\n", vtt.replace("\r", "")):
        lines = [l for l in block.strip().split("\n") if l.strip()]
        t = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if t is None:
            continue
        m = re.match(r"(?:(\d+):)?(\d\d):(\d\d)", lines[t].strip())
        secs = (int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) if m else 0
        for l in lines[t + 1:]:
            l = html.unescape(re.sub(r"<[^>]+>", "", l)).strip()
            l = re.sub(r"\s+", " ", l)
            if not l or l == last or re.fullmatch(r"\[[^\]]{1,30}\]|\([^)]{1,30}\)", l):      # [Music], (applause)
                continue
            if start is None or secs - start >= 60:
                if para:
                    out.append("[%s] %s" % (mark, " ".join(para)))
                para, start = [], secs
                mark = "%d:%02d:%02d" % (secs // 3600, secs % 3600 // 60, secs % 60) if secs >= 3600 else "%d:%02d" % (secs // 60, secs % 60)
            para.append(l); last = l
    if para:
        out.append("[%s] %s" % (mark, " ".join(para)))
    return "\n\n".join(out)


def pick_track(items):
    """The track to read: one that is being served and is not a draft; written by a person before made by YouTube."""
    ok = [i for i in items if (i.get("snippet") or {}).get("status", "serving") == "serving" and not (i.get("snippet") or {}).get("isDraft")]
    ok.sort(key=lambda i: (0 if (i["snippet"].get("trackKind") or "standard").lower() != "asr" else 1, 0 if (i["snippet"].get("language") or "").lower().startswith("en") else 1))
    return ok[0] if ok else None


# ------------------------------------------------------------------ one company's run
def list_uploads(c, token, sid, tid, uploads, web=http):
    """Every video on the channel, as YouTube lists it now. New ones wait to be read; one no longer listed is marked gone."""
    seen, page = set(), None
    while True:
        r = ask(c, token, "playlistItems", web, part="snippet,status,contentDetails", playlistId=uploads, maxResults=50, **({"pageToken": page} if page else {}))
        if r.status_code != 200:
            raise RuntimeError("the list of videos could not be read (HTTP %s)" % r.status_code)
        d = r.json()
        for it in d.get("items", []):
            vid = (it.get("contentDetails") or {}).get("videoId") or ((it.get("snippet") or {}).get("resourceId") or {}).get("videoId")
            if not vid:
                continue
            seen.add(vid); sn = it.get("snippet") or {}; priv = (it.get("status") or {}).get("privacyStatus", "")
            c.execute("""insert into youtube_video (source_id, video_id, tenant_id, title, published_at, privacy, state) values (%s,%s,%s,%s,%s,%s,%s)
                         on conflict (source_id, video_id) do update set title = excluded.title, privacy = excluded.privacy,
                           state = case when excluded.privacy <> 'public' then 'not_public' when youtube_video.state in ('not_public', 'gone') then 'waiting' else youtube_video.state end""",
                      (sid, vid, tid, (sn.get("title") or "")[:300], (it.get("contentDetails") or {}).get("videoPublishedAt") or sn.get("publishedAt"), priv, "waiting" if priv == "public" else "not_public"))
        page = d.get("nextPageToken")
        if not page:
            break
    gone = c.execute("update youtube_video set state='gone' where source_id=%s and state <> 'gone' and not (video_id = any(%s)) returning document_id", (sid, list(seen))).fetchall()
    c.execute("update document set gone_at = now() where id = any(%s) and gone_at is null", ([g[0] for g in gone if g[0]],))
    c.execute("update document d set gone_at = now() from youtube_video v where v.document_id = d.id and v.source_id=%s and v.state = 'not_public' and d.gone_at is null", (sid,))   # made private since: no longer used
    c.commit()
    return len(seen)


def read_video(c, token, sid, tid, vid, title, published, old, web=http):
    """One video's captions. Returns (state, note). old is (document_id, caption_updated) if it was read before."""
    s = c.execute("select min_chars from youtube_settings").fetchone()
    r = ask(c, token, "captions", web, part="snippet", videoId=vid)
    if r.status_code != 200:
        return "failed", "its caption tracks could not be listed (HTTP %s)" % r.status_code, None
    tr = pick_track(r.json().get("items", []))
    if not tr:
        return "no_captions", "it has no captions", None
    sn = tr["snippet"]; kind = "asr" if (sn.get("trackKind") or "").lower() == "asr" else "standard"
    meta = (kind, sn.get("language"), sn.get("lastUpdated"))
    if old and old[0] and old[1] == sn.get("lastUpdated"):
        return "read", "unchanged", meta
    charge(c, COST["captions/download"])
    d = web("GET", API + "captions/" + tr["id"], params={"tfmt": "vtt"}, headers={"authorization": "Bearer " + token})
    if d.status_code == 401:
        raise Withdrawn("Google no longer accepts the permission for this channel. Its owner needs to connect it again.")
    if d.status_code != 200:
        return "failed", "its captions could not be fetched (HTTP %s)" % d.status_code, meta
    body = vtt_text(d.content.decode("utf-8", "replace") if hasattr(d, "content") else d.text).replace("\x00", "")
    if len(re.sub(r"\s|\[\d+:\d\d(:\d\d)?\]", "", body)) < s[0]:
        return "too_short", "its captions are too short to say anything", meta
    why = screen.by_text(body)
    if why:
        return "held", why, meta                                  # the text is dropped here: not stored, not sent anywhere
    h = hashlib.sha256(body.encode()).hexdigest(); url = "https://www.youtube.com/watch?v=" + vid
    if old and old[0]:
        c.execute("update document set body=%s, content_hash=%s, title=%s, fetched_at=now(), changed_at=now(), analysed_at=null, gone_at=null, source_modified_at=%s where id=%s", (body, h, title[:200] or vid, sn.get("lastUpdated"), old[0]))
        did = old[0]
    else:
        did = c.execute("""insert into document (tenant_id, kind, url, title, content_hash, body, fetched_at, doc_type, source_created_at, source_modified_at)
                           values (%s,'video',%s,%s,%s,%s,now(),'Video transcript',%s,%s) returning id""", (tid, url, title[:200] or vid, h, body, published, sn.get("lastUpdated"))).fetchone()[0]
    c.execute("update youtube_video set document_id=%s where source_id=%s and video_id=%s", (did, sid, vid))
    return "read", "written by a person" if kind == "standard" else "made by YouTube from the sound", meta


def read_company(c, tid, web=http):
    """(transcripts stored or refreshed, summary, problems) for one company: every connected channel."""
    s = c.execute("select videos_per_run, recheck_days from youtube_settings").fetchone()
    n, said, problems = 0, [], []
    for sid, uploads, title in c.execute("select g.source_id, g.uploads_list, g.channel_title from source_grant g where g.tenant_id=%s and g.revoked_at is null", (tid,)).fetchall():
        try:
            token = access(c, sid, web)
            total = list_uploads(c, token, sid, tid, uploads, web)
            todo = c.execute("""select video_id, title, published_at, document_id, caption_updated from youtube_video where source_id=%s and privacy='public'
                                  and (state = 'waiting' or (state in ('no_captions', 'failed') and checked_at < now() - make_interval(days => %s)) or (state = 'read' and checked_at < now() - make_interval(days => %s)))
                                order by (state = 'waiting') desc, checked_at nulls first, published_at desc limit %s""", (sid, s[1], s[1], s[0])).fetchall()
            got = 0
            for vid, vtitle, pub, doc, upd in todo:
                st, note, meta = read_video(c, token, sid, tid, vid, vtitle, pub, (doc, upd), web)
                c.execute("update youtube_video set state=%s, note=%s, checked_at=now(), track_kind=coalesce(%s, track_kind), language=coalesce(%s, language), caption_updated=coalesce(%s, caption_updated) where source_id=%s and video_id=%s",
                          (st, note[:200], meta[0] if meta else None, meta[1] if meta else None, meta[2] if meta else None, sid, vid)); c.commit()
                got += st == "read" and note != "unchanged"
            n += got
            c.execute("update source_grant set last_ok_at=now(), last_error='' where source_id=%s", (sid,))
            c.execute("update source set last_run_at=now() where id=%s", (sid,)); c.commit()
            left = c.execute("select count(*) from youtube_video where source_id=%s and state='waiting'", (sid,)).fetchone()[0]
            said.append("%s: %d videos listed, %d transcripts read this run, %d still waiting" % (title or "a channel", total, got, left))
        except NoAllowance:
            c.rollback(); said.append("%s: today's allowance of Google's units is used; the rest waits until tomorrow" % (title or "a channel")); break
        except Withdrawn as e:
            c.rollback(); c.execute("update source_grant set last_error=%s where source_id=%s", (str(e)[:300], sid)); c.commit(); problems.append("%s: %s" % (title or "a channel", e))
    return n, "; ".join(said) or "no channel is connected", problems


@handler("youtube.read")
def job(ctx):
    c, tid = ctx.c, ctx.tid
    n, summary, problems = read_company(c, tid)
    waiting = c.execute("select body from document where tenant_id=%s and kind::text='video' and analysed_at is null and gone_at is null", (tid,)).fetchall()
    if waiting:                                       # the new transcripts are read for facts the way a changed page is
        import subprocess, truth, rescan
        ctx.check_cap(sum(len(truth.chunks(b)) for b, in waiting) * truth.EST_CHUNK * 1.6)
        m = rescan.manifest_for(c, tid, ctx.tenant["slug"])
        for step in (["extract", "--confirm"], ["facts"], ["classify", "--confirm"], ["conflicts", "--confirm"], ["policy"]):
            q = subprocess.run([sys.executable, str(rescan.HERE / "truth.py"), step[0], m] + step[1:], capture_output=True, text=True, timeout=3600)
            if q.returncode:
                problems.append("%s failed: %s" % (step[0], (q.stdout.strip().splitlines() or q.stderr.strip().splitlines() or ["no output"])[-1][:160])); break
        else:
            subprocess.run([sys.executable, str(rescan.HERE / "verify_facts.py"), ctx.tenant["slug"], "--confirm"], capture_output=True, text=True, timeout=3600)
        for step, usd in c.execute("select step, sum(spent_usd) from job_run where tenant_id=%s and ran_at >= (select started_at from job where id=%s) and (step like 'truth.%%' or step like 'verify%%') group by 1", (tid, ctx.job_id)).fetchall():
            if usd:
                ctx.spend("anthropic", float(usd), step)
        summary += "; %d transcripts read for facts; spent $%.2f" % (len(waiting), ctx.spent)
    return n, summary, problems


def due(c):
    """Companies with a connected channel and no run in the last day. Called from the job runner's tick."""
    n = 0
    if not client():                                  # no Google client: nothing can be read, so nothing is queued
        return 0
    for (tid,) in c.execute("""select distinct g.tenant_id from source_grant g where g.revoked_at is null and g.last_error = '' and g.channel_id not like 'UC_vctest%%'
                                and not exists (select 1 from job j where j.tenant_id = g.tenant_id and j.kind = 'youtube.read' and (j.state in ('queued', 'running') or j.created_at > now() - interval '24 hours'))""").fetchall():
        import billing
        if billing.runs(c, tid) and not c.execute("select is_free_check(%s)", (tid,)).fetchone()[0]:      # a company that may not run has nothing queued for it
            jobs.enqueue(c, tid, "youtube.read", max_attempts=2); n += 1
    return n + revoke(c, skip_test=True)


def revoke(c, web=http, skip_test=False):
    """A company disconnected: Google is told, and the token is destroyed whether or not Google answered."""
    n = 0
    for sid, secret in c.execute("select source_id, secret_id from source_grant where revoked_at is not null and revoke_done_at is null and (not %s or channel_id not like 'UC_vctest%%')", (skip_test,)).fetchall():
        tok = c.execute("select decrypted_secret from vault.decrypted_secrets where id=%s", (secret,)).fetchone() if secret else None
        try:
            if tok:
                web("POST", REVOKE, data={"token": tok[0]})
        except Exception:
            pass
        c.execute("delete from vault.secrets where id=%s", (secret,))
        c.execute("update source_grant set secret_id=null, revoke_done_at=now() where source_id=%s", (sid,)); c.commit(); n += 1
    return n


def main():
    a = sys.argv[1:]; c = db.connect()
    if a[:1] == ["status"]:
        print("Google client for YouTube: %s" % ("set" if client() else "NOT SET: nobody can connect a channel"))
        print("open to customers: %s; today's units: %s of %s" % c.execute("select (select open from youtube_settings), coalesce((select units from youtube_quota where day=(now() at time zone 'utc')::date), 0), (select units_day from youtube_settings)").fetchone())
        for r in c.execute("""select t.slug, g.channel_title, g.revoked_at is null, g.last_error, (select count(*) from youtube_video v where v.source_id=g.source_id and v.state='read'),
                                     (select count(*) from youtube_video v where v.source_id=g.source_id and v.state='waiting') from source_grant g join tenant t on t.id=g.tenant_id order by 1""").fetchall():
            print("  %s: %s, %s, %d read, %d waiting%s" % (r[0], r[1], "connected" if r[2] else "disconnected", r[4], r[5], "; PROBLEM: " + r[3] if r[3] else ""))
    elif a[:1] == ["read"] and len(a) == 2:
        print(read_company(c, jobs.tenant_id(c, a[1])))
    elif a[:1] == ["revoke"]:
        print("%d disconnected channel(s) closed at Google" % revoke(c))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
