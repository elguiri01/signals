#!/usr/bin/env python3
"""test_youtube.py -- the rules for reading a company's YouTube transcripts, with Google stood in for.

Runs on the hand-dryer and consultancy fixtures. Everything it makes is removed at the end, and the day's count of
Google's units is put back as it was. No call leaves the machine: Google is a stand-in."""
import json, sys, uuid
import db, jobs, youtube

c = db.connect(); PASS = N = 0


def check(name, ok, detail=None):
    global PASS, N
    N += 1; PASS += bool(ok)
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or detail is None else " | " + str(detail)[:400]))


def cue(t, text):
    return "%s --> %s\n%s\n" % (t, t, text)


LONG = " ".join("The Northflow unit dries hands in ten seconds and uses 550 watts of power in normal running." for _ in range(6))
VTT = "WEBVTT\nKind: captions\n\n" + cue("00:00:01.000", "Welcome to the <c>channel</c>.") + "\n" + cue("00:00:03.000", "Welcome to the <c>channel</c>.") + "\n" + cue("00:00:04.000", "[Music]") + "\n" + cue("00:01:10.000", LONG) + "\n" + cue("01:02:03.000", "Thanks &amp; goodbye.")


class R:
    def __init__(self, code, body):
        self.status_code = code; self._b = body
        self.text = body if isinstance(body, str) else json.dumps(body); self.content = self.text.encode()
    def json(self):
        return self._b


class Google:
    def __init__(self):
        self.videos, self.tracks, self.text, self.calls, self.refuse = {}, {}, {}, [], False
    def add(self, vid, privacy="public", tracks=(("standard", "en"),), text=VTT, updated="2026-12-01T00:00:00Z"):
        self.videos[vid] = {"title": "Video " + vid, "privacy": privacy}
        self.tracks[vid] = [{"id": "%s-%s-%s" % (vid, k, l), "snippet": {"trackKind": k, "language": l, "lastUpdated": updated, "status": "serving", "isDraft": False}} for k, l in tracks]
        self.text[vid] = text
    def __call__(self, method, url, **kw):
        self.calls.append((method, url.replace(youtube.API, ""), dict(kw.get("params") or {})))
        if url == youtube.TOKEN:
            return R(400, '{"error": "invalid_grant"}') if self.refuse else R(200, {"access_token": "at"})
        if url == youtube.REVOKE:
            return R(200, {})
        what, p = url.replace(youtube.API, ""), kw.get("params") or {}
        if what == "playlistItems":
            return R(200, {"items": [{"snippet": {"title": v["title"], "publishedAt": "2026-11-01T00:00:00Z"}, "status": {"privacyStatus": v["privacy"]}, "contentDetails": {"videoId": k}} for k, v in self.videos.items()]})
        if what == "captions":
            return R(200, {"items": self.tracks.get(p["videoId"], [])})
        if what.startswith("captions/"):
            return R(200, self.text[what.split("/")[1].split("-")[0]])
        return R(404, "{}")
    def asked(self, what):
        return [x for x in self.calls if x[1].startswith(what)]


print("the transcript as text")
t = youtube.vtt_text(VTT)
check("a line repeated as captions scroll is said once, and markup is removed", t.count("Welcome to the channel.") == 1 and "<c>" not in t, t[:120])
check("sound labels such as [Music] are left out", "Music" not in t)
check("paragraphs start with the time they were said, and hours are shown past an hour", t.startswith("[0:01] ") and "\n\n[1:10] " in t and "[1:02:03] Thanks & goodbye." in t, t[-60:])
tr = lambda k, l="en", **s: {"id": k + l, "snippet": dict({"trackKind": k, "language": l, "status": "serving", "isDraft": False}, **s)}
check("a track written by a person is chosen over one YouTube made from the sound", youtube.pick_track([tr("asr"), tr("standard")])["id"] == "standarden")
check("a draft or a track that is not being served is never chosen", youtube.pick_track([tr("standard", isDraft=True), tr("standard", "fr", status="failed")]) is None)
check("with only YouTube's own track, that is used", youtube.pick_track([tr("asr")])["snippet"]["trackKind"] == "asr")

print("who may connect, and what the browser can reach")
tid = jobs.tenant_id(c, "vc-test-dryers"); other = jobs.tenant_id(c, "vc-test-engineers")
real = c.execute("select id from tenant where kind='real' limit 1").fetchone()
c.execute("delete from source where tenant_id = any(%s) and kind='youtube' and config->>'channel_url' like '%%vctest%%'", ([tid, other],)); c.commit()
sid = c.execute("insert into source (tenant_id, kind, config) values (%s,'youtube',%s) returning id", (tid, json.dumps({"channel_url": "https://www.youtube.com/@vctest-dryers"}))).fetchone()[0]; c.commit()
stranger, admin = str(uuid.uuid4()), str(uuid.uuid4())


def as_user(uid):
    c.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps({"sub": uid, "role": "authenticated"}),)); c.execute("set local role authenticated")


def refused(sql, args=()):
    try:
        with c.transaction():
            c.execute(sql, args).fetchall()
        return None
    except Exception as e:
        return str(e)


as_user(stranger)
for tbl in ("source_grant", "youtube_connect", "youtube_video", "youtube_quota", "youtube_settings"):
    check("a signed-in person cannot read %s" % tbl, "permission denied" in (refused("select * from " + tbl) or ""))
check("someone outside the company cannot start a connection for it", "cannot connect" in (refused("select youtube_connect_begin(%s)", (sid,)) or ""))
check("nor disconnect it", "cannot change" in (refused("select youtube_disconnect(%s)", (sid,)) or ""))
check("nor see its channels", c.execute("select youtube_status(%s)", (tid,)).fetchone()[0] == [])
for fn in ("youtube_connect_ticket('x')", "youtube_connect_finish('x','r','c','t','u','s')"):
    check("the worker's step %s cannot be called from a browser" % fn.split("(")[0], "permission denied" in (refused("select " + fn) or ""))
c.rollback()
c.execute("insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (tid, admin)); as_user(admin)
word = c.execute("select youtube_connect_begin(%s)", (sid,)).fetchone()[0]
check("an admin of a fixture company can start a connection while the switch is off, and gets a one-time word", len(word) == 64)
c.execute("reset role")
check("the word is kept only as a hash", c.execute("select count(*) from youtube_connect where state_hash=%s", (word,)).fetchone()[0] == 0 and c.execute("select count(*) from youtube_connect").fetchone()[0] >= 1)
tk = c.execute("select youtube_connect_ticket(%s)", (word,)).fetchone()[0]
check("the word leads to the saved channel address", tk and tk["channel_url"].endswith("@vctest-dryers"), tk)
check("a made-up word leads nowhere", c.execute("select youtube_connect_ticket(%s)", ("0" * 64,)).fetchone()[0] is None)
check("finishing with no permission from Google stores nothing", c.execute("select youtube_connect_finish(%s,'','UC_vctest1','T','UU1','s')", (word,)).fetchone()[0]["ok"] is False and not c.execute("select 1 from source_grant where source_id=%s", (sid,)).fetchone())
fin = c.execute("select youtube_connect_finish(%s,'refresh-token-one','UC_vctest1','Northflow TV','UU_vctest1','scope')", (word,)).fetchone()[0]
g = c.execute("select secret_id, channel_title, granted_by::text from source_grant where source_id=%s", (sid,)).fetchone()
check("finishing stores the grant against the person who gave it", fin["ok"] and g and g[1] == "Northflow TV" and g[2] == admin, (fin, g))
check("the token is in the vault, encrypted, and nowhere in the grant row", c.execute("select decrypted_secret from vault.decrypted_secrets where id=%s", (g[0],)).fetchone()[0] == "refresh-token-one" and "refresh-token-one" not in str(c.execute("select to_jsonb(g) from source_grant g where source_id=%s", (sid,)).fetchone()[0]))
check("the stored secret itself is not the token in the clear", "refresh-token-one" not in str(c.execute("select secret from vault.secrets where id=%s", (g[0],)).fetchone()[0]))
check("a first reading is queued at once", c.execute("select count(*) from job where tenant_id=%s and kind='youtube.read' and state='queued'", (tid,)).fetchone()[0] == 1)
check("the word works once", c.execute("select youtube_connect_finish(%s,'again','UC_vctest1','T','UU1','s')", (word,)).fetchone()[0]["ok"] is False and c.execute("select youtube_connect_ticket(%s)", (word,)).fetchone()[0] is None)
c.execute("update youtube_connect set created_at = now() - interval '11 minutes', used_at = null"); check("and not after ten minutes", c.execute("select youtube_connect_ticket(%s)", (word,)).fetchone()[0] is None)
as_user(admin); st = c.execute("select youtube_status(%s)", (tid,)).fetchone()[0]; c.execute("reset role")
check("the screen is told the channel is connected, and is never given the token", st[0]["connected"] and st[0]["channel_title"] == "Northflow TV" and "refresh" not in json.dumps(st) and "secret" not in json.dumps(st), st)
sec = g[0]; c.execute("delete from source where id=%s", (sid,))
check("removing the channel destroys its token", c.execute("select count(*) from vault.secrets where id=%s", (sec,)).fetchone()[0] == 0)
c.rollback()
if real:
    rs = c.execute("insert into source (tenant_id, kind, config) values (%s,'youtube',%s) returning id", (real[0], json.dumps({"channel_url": "https://www.youtube.com/@vctest-real"}))).fetchone()[0]
    c.execute("insert into member (tenant_id, user_id, is_admin) values (%s,%s,true)", (real[0], stranger))
    as_user(stranger); why = refused("select youtube_connect_begin(%s)", (rs,)) or ""
    check("with the switch off, an admin of a real company cannot connect", "not open yet" in why, why)
    c.rollback()

print("reading, with Google stood in for")
youtube.client = lambda: ("client-id", "client-secret")
before = c.execute("select units from youtube_quota where day=(now() at time zone 'utc')::date").fetchone()
settings = c.execute("select units_day, videos_per_run, recheck_days from youtube_settings").fetchone()
units = lambda: (c.execute("select units from youtube_quota where day=(now() at time zone 'utc')::date").fetchone() or [0])[0]
try:
    c.execute("update youtube_settings set units_day = 1000000, videos_per_run = 10"); c.commit()
    sec = c.execute("select vault.create_secret('refresh-token-test', %s)", ("vctest-" + str(sid),)).fetchone()[0]
    c.execute("insert into source_grant (source_id, tenant_id, secret_id, channel_id, channel_title, uploads_list) values (%s,%s,%s,'UC_vctest1','Northflow TV','UU_vctest1')", (sid, tid, sec)); c.commit()
    G = Google()
    G.add("v1"); G.add("v2", tracks=(("asr", "en"),)); G.add("v3", tracks=()); G.add("v4", privacy="private"); G.add("v5", privacy="unlisted")
    G.add("v6", text=VTT.replace("Thanks", "This recording is strictly confidential. Thanks")); G.add("v7", text="WEBVTT\n\n" + cue("00:00:01.000", "Hello."))
    u0 = units(); n, said, problems = youtube.read_company(c, tid, G)
    state = dict(c.execute("select video_id, state from youtube_video where source_id=%s", (sid,)).fetchall())
    check("two transcripts are stored and the run says so", n == 2 and not problems and "2 transcripts read" in said, (n, said, problems))
    check("each video ends in the right state", state == {"v1": "read", "v2": "read", "v3": "no_captions", "v4": "not_public", "v5": "not_public", "v6": "held", "v7": "too_short"}, state)
    docs = c.execute("select d.kind::text, d.url, d.doc_type, d.title, left(d.body, 7), d.analysed_at, v.track_kind from document d join youtube_video v on v.document_id=d.id where v.source_id=%s order by v.video_id", (sid,)).fetchall()
    check("a transcript is a document of its own kind, with the video's address and title", len(docs) == 2 and docs[0][:5] == ("video", "https://www.youtube.com/watch?v=v1", "Video transcript", "Video v1", "[0:01] ") and docs[0][5] is None, docs)
    check("whether a person wrote the captions or YouTube made them is recorded", [d[6] for d in docs] == ["standard", "asr"])
    check("captions of private and unlisted videos are never asked for", not [x for x in G.asked("captions") if x[2].get("videoId") in ("v4", "v5") or x[1].split("/")[-1].startswith(("v4", "v5"))])
    check("a transcript that trips the screen is held and its text is kept nowhere", c.execute("select note from youtube_video where source_id=%s and video_id='v6'", (sid,)).fetchone()[0] == "it is marked confidential" and not c.execute("select 1 from document where tenant_id=%s and body like '%%strictly confidential%%'", (tid,)).fetchone())
    check("only reading calls are made: nothing is written to the channel", all(m == "GET" or u in (youtube.TOKEN,) for m, u, _ in [(a, b if b.startswith("http") else "", d) for a, b, d in G.calls]) and all(x[0] in ("GET", "POST") for x in G.calls) and [x for x in G.calls if x[0] == "POST"] == [x for x in G.calls if x[1] == youtube.TOKEN])
    check("the units are counted as Google charges them: 1 for the list, 50 a video looked at, 200 a transcript fetched", units() - u0 == 1 + 50 * 5 + 200 * 4, units() - u0)
    st = c.execute("select youtube_status(%s)", (tid,)).fetchone()[0][0]
    check("the screen's figures match", (st["videos"], st["read"], st["no_captions"], st["not_public"], st["held"], st["other"], st["made_by_youtube"]) == (7, 2, 1, 2, 1, 1, 1), st)
    ss = {r[0]: r for r in c.execute("select * from source_status(%s)", (tid,)).fetchall()}
    check("Sources counts transcripts under YouTube", ss.get("youtube") and ss["youtube"][1] == 2, ss.get("youtube"))
    check("Documents says they came from YouTube", {r[0] for r in c.execute("select origin from document_list(%s, 'Video transcript')", (tid,)).fetchall()} == {"YouTube"})
    G.calls.clear(); u0 = units(); n, said, _ = youtube.read_company(c, tid, G)
    check("a second run reads nothing again and costs one unit", n == 0 and units() - u0 == 1 and not G.asked("captions"), (n, units() - u0))
    did = c.execute("select document_id from youtube_video where source_id=%s and video_id='v1'", (sid,)).fetchone()[0]
    c.execute("update document set analysed_at=now() where id=%s", (did,)); c.execute("update youtube_video set checked_at = now() - interval '40 days' where source_id=%s and video_id='v1'", (sid,)); c.commit()
    G.calls.clear(); n, _, _ = youtube.read_company(c, tid, G)
    check("after the recheck period, unchanged captions are looked at but not fetched again", n == 0 and len(G.asked("captions")) == 1 and c.execute("select analysed_at is not null from document where id=%s", (did,)).fetchone()[0], G.asked("captions"))
    G.add("v1", text=VTT.replace("550 watts", "480 watts"), updated="2026-12-20T00:00:00Z"); c.execute("update youtube_video set checked_at = now() - interval '40 days' where source_id=%s and video_id='v1'", (sid,)); c.commit()
    n, _, _ = youtube.read_company(c, tid, G); d = c.execute("select body like '%%480 watts%%', analysed_at, changed_at is not null from document where id=%s", (did,)).fetchone()
    check("changed captions replace the text in the same document, which waits to be read for facts again", n == 1 and d == (True, None, True) and c.execute("select count(*) from document where tenant_id=%s and url like '%%v=v1'", (tid,)).fetchone()[0] == 1, d)
    G.videos["v2"]["privacy"] = "private"; del G.videos["v1"]; youtube.read_company(c, tid, G)
    gone = c.execute("select v.video_id, v.state, d.gone_at is not null from youtube_video v join document d on d.id=v.document_id where v.source_id=%s order by 1", (sid,)).fetchall()
    check("a video made private or taken down is no longer used", gone == [("v1", "gone", True), ("v2", "not_public", True)], gone)
    c.execute("update youtube_settings set videos_per_run = 1"); c.commit()
    for v in ("n1", "n2", "n3"):
        G.add(v, text=VTT.replace("Northflow", "Northflow " + v))
    n, said, _ = youtube.read_company(c, tid, G)
    check("one company's run stops at the per-run limit and the rest wait", n == 1 and "2 still waiting" in said, said)
    c.execute("update youtube_settings set videos_per_run = 10, units_day = %s", (units() + 100,)); c.commit()
    G.calls.clear(); u0 = units(); n, said, problems = youtube.read_company(c, tid, G)
    check("when the day's allowance is used, nothing more is fetched, the run says so and nothing is marked failed", n == 0 and "allowance" in said and not problems and not G.asked("captions/") and units() <= u0 + 100 and c.execute("select count(*) from youtube_video where source_id=%s and state='waiting'", (sid,)).fetchone()[0] == 2, (said, units() - u0))
    check("the screen says the rest wait for tomorrow", c.execute("select youtube_status(%s)", (tid,)).fetchone()[0][0]["day_used_up"] is True)
    c.execute("update youtube_settings set units_day = 1000000"); c.commit()
    G.refuse = True; n, said, problems = youtube.read_company(c, tid, G)
    st = c.execute("select youtube_status(%s)", (tid,)).fetchone()[0][0]
    check("permission withdrawn at Google: reported as a problem, shown on the screen, documents kept", n == 0 and problems and "connect it again" in (st["problem"] or "") and c.execute("select count(*) from document where tenant_id=%s and kind::text='video' and gone_at is null", (tid,)).fetchone()[0] >= 1, (problems, st["problem"]))
    check("a channel with a problem, and the test channel, are not queued by the daily look", youtube.due(c) == 0 and not c.execute("select 1 from job where tenant_id=%s and kind='youtube.read' and state='queued'", (tid,)).fetchone())
    c.rollback(); G.refuse = False; G.calls.clear()
    c.execute("update source_grant set revoked_at = now() where source_id=%s", (sid,)); c.commit()
    k = youtube.revoke(c, G)
    check("disconnecting tells Google and destroys the token", k == 1 and [x for x in G.calls if x[1] == youtube.REVOKE] and c.execute("select count(*) from vault.secrets where id=%s", (sec,)).fetchone()[0] == 0 and c.execute("select secret_id is null and revoke_done_at is not null from source_grant where source_id=%s", (sid,)).fetchone()[0])
    n, said, _ = youtube.read_company(c, tid, G)
    check("a disconnected channel is not read", n == 0 and said == "no channel is connected")
    check("another company sees none of this", c.execute("select count(*) from youtube_video where tenant_id=%s", (other,)).fetchone()[0] == 0 and c.execute("select count(*) from document where tenant_id=%s and kind::text='video'", (other,)).fetchone()[0] == 0)
finally:
    c.rollback()
    c.execute("delete from document where tenant_id=%s and kind::text='video'", (tid,))
    c.execute("delete from source where tenant_id=%s and kind='youtube' and config->>'channel_url' like '%%vctest%%'", (tid,))
    c.execute("delete from vault.secrets where name like 'vctest-%%'")
    c.execute("update youtube_settings set units_day=%s, videos_per_run=%s, recheck_days=%s", settings)
    if before:
        c.execute("update youtube_quota set units=%s where day=(now() at time zone 'utc')::date", (before[0],))
    else:
        c.execute("delete from youtube_quota where day=(now() at time zone 'utc')::date")
    c.commit()
left = c.execute("select (select count(*) from source where kind='youtube' and config->>'channel_url' like '%%vctest%%'), (select count(*) from document where kind::text='video' and tenant_id=%s), (select count(*) from vault.secrets where name like 'vctest-%%')", (tid,)).fetchone()
check("nothing the test made is left behind", left == (0, 0, 0), left)
print("\n%d of %d passed" % (PASS, N)); sys.exit(0 if PASS == N else 1)
