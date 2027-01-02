#!/usr/bin/env python3
"""test_youtube_pages.py -- the YouTube panel on Sources and its Help, in a real browser, on the deployed app.
The page's data is stood in for; nobody is sent to Google.
    python3 tools/test_youtube_pages.py [--shots DIR]"""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import selftest
from playwright.sync_api import sync_playwright

APP = "https://app.verocontext.com"
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
res = []
def check(name, ok, detail=""):
    res.append(bool(ok)); print(("  ok    " if ok else "  FAIL  ") + name + ((" | " + str(detail)[:500]) if detail and not ok else ""))
J = lambda r, o: r.fulfill(status=200, content_type="application/json", body=json.dumps(o))
SRC = [{"id": "s-web", "kind": "website", "config": {"domain": "northflow.example.test"}, "last_run_at": None, "last_problems": None},
       {"id": "s-a", "kind": "youtube", "config": {"channel_url": "https://www.youtube.com/@northflow"}, "last_run_at": None, "last_problems": None},
       {"id": "s-b", "kind": "youtube", "config": {"channel_url": "https://www.youtube.com/@northflow-service"}, "last_run_at": None, "last_problems": None}]
base = {"connected": False, "channel_title": None, "problem": None, "videos": 0, "read": 0, "waiting": 0, "no_captions": 0, "not_public": 0, "held": 0, "other": 0, "made_by_youtube": 0, "day_used_up": False, "can_connect": True}
world = {"status": [dict(base, source="s-a"), dict(base, source="s-b")], "begin": [], "off": [], "went": []}

with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    tok = selftest.session(selftest.PEOPLE["admin"])
    for width, name in ((1280, "desktop"), (390, "phone")):
        pg = b.new_page(viewport={"width": width, "height": 1500}); pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
        pg.route("**/rest/v1/source?select=*", lambda r: J(r, SRC) if r.request.method == "GET" else r.continue_())
        pg.route("**/rest/v1/rpc/youtube_status", lambda r: J(r, world["status"]))
        pg.route("**/rest/v1/rpc/youtube_connect_begin", lambda r: (world["begin"].append(json.loads(r.request.post_data)), J(r, "c" * 64))[1])
        pg.route("**/rest/v1/rpc/youtube_disconnect", lambda r: (world["off"].append(json.loads(r.request.post_data)), J(r, True))[1])
        pg.route("**/connect/youtube/go/*", lambda r: (world["went"].append(r.request.url), r.fulfill(status=200, content_type="text/html", body="<p id=google>stand-in for Google</p>"))[1])
        pg.goto(APP + "/#access_token=%s&refresh_token=%s&expires_in=3600" % (tok["access_token"], tok["refresh_token"])); pg.wait_for_timeout(2500)
        def sources():
            pg.goto(APP + "/#/sources"); pg.reload(); pg.wait_for_selector("[data-vc=youtube] .conn", timeout=25000); pg.wait_for_timeout(400); return pg.locator("[data-vc=youtube]")
        world["status"] = [dict(base, source="s-a"), dict(base, source="s-b")]
        yt = sources(); t = yt.inner_text()
        if name == "desktop":
            check("a saved channel that is not connected says nothing is read, and offers Connect with Google", "Not connected, so nothing is read" in t and yt.locator("[data-vc=youtube-connect]").count() == 2 and yt.locator("[data-vc=youtube-connect]").first.inner_text() == "Connect with Google")
            check("the panel says what Google's page will ask for and that we only read", "see, edit and delete" in t and "We only read" in t and "Private and unlisted videos are never read" in t)
            check("the old 'not available yet' wording is gone", "not available yet" not in t)
            world["status"] = [dict(base, source="s-a", can_connect=False), dict(base, source="s-b", can_connect=False)]; yt = sources()
            check("while the switch is off for this company the button cannot be pressed", yt.locator("[data-vc=youtube-connect]").first.is_disabled())
            world["status"] = [dict(base, source="s-a", connected=True, channel_title="Northflow TV", videos=42, read=30, waiting=5, no_captions=4, not_public=2, held=1, made_by_youtube=12, day_used_up=True),
                               dict(base, source="s-b", connected=True, channel_title="Northflow Service", videos=3, read=3, problem="Google no longer accepts the permission for this channel. Its owner needs to connect it again.")]
            yt = sources(); rows = yt.locator(".conn"); a, bb = rows.nth(0).inner_text(), rows.nth(1).inner_text()
            check("a connected channel shows its name and what was read, waiting, without captions, private, and held", "Northflow TV" in a and "30 of 42 videos read, 5 waiting, 4 with no captions, 2 private or unlisted and not read, 1 held." in a, a)
            check("it says how many transcripts YouTube made from the sound, and that they can mishear", "12 transcripts were made by YouTube from the sound" in a and "mishear" in a)
            check("it says when the day's allowance is used and the rest wait", "Today's allowance from Google is used" in a)
            check("a connected channel has Disconnect and no Connect button", rows.nth(0).get_by_text("Disconnect").count() == 1 and rows.nth(0).locator("[data-vc=youtube-connect]").count() == 0)
            check("a channel whose permission was withdrawn shows the problem and offers Connect again", "connect it again" in bb and rows.nth(1).locator("[data-vc=youtube-connect]").inner_text() == "Connect again", bb)
            if SHOTS: yt.screenshot(path=SHOTS + "/youtube-connected.png")
            rows.nth(0).get_by_text("Disconnect").click(); pg.wait_for_timeout(600)
            check("Disconnect asks the database for that channel only", world["off"] == [{"p_source": "s-a"}], world["off"])
            world["status"] = [dict(base, source="s-a"), dict(base, source="s-b")]; yt = sources()
            yt.locator("[data-vc=youtube-connect]").nth(1).click(); pg.wait_for_selector("#google", timeout=10000)
            check("Connect asks for a one-time word for that channel and goes to our own route with it, nothing else in the address", world["begin"] == [{"p_source": "s-b"}] and world["went"] == [APP + "/connect/youtube/go/" + "c" * 64], (world["begin"], world["went"]))
            pg.goto(APP + "/#/help/sources-overview"); pg.reload(); pg.wait_for_timeout(2500); h = pg.locator("main").inner_text() if pg.locator("main").count() else pg.inner_text("body")
            check("Help for Sources explains connecting, the permission Google shows, captions made from sound, and the daily limit", all(x in h for x in ("Connect with Google", "see, edit and delete", "made from the sound", "limits how many transcripts")), h[:300])
            check("and no longer says videos are not read", "not read yet" not in h)
        else:
            world["status"] = [dict(base, source="s-a", connected=True, channel_title="Northflow TV", videos=42, read=30, waiting=5, made_by_youtube=12), dict(base, source="s-b")]; yt = sources()
            over = pg.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")
            check("at phone width the panel fits with nothing cut off", not over and yt.locator("[data-vc=youtube-connect]").first.is_visible())
            if SHOTS: yt.screenshot(path=SHOTS + "/youtube-phone.png")
        pg.close()
    check("no script error on any page", not errs, errs)
    b.close()
print("\n%d of %d passed" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
