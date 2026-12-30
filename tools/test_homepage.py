#!/usr/bin/env python3
"""test_homepage.py -- the version 4 homepage, checked on the rendered preview in a browser.

    python3 tools/test_homepage.py [--shots DIR]

Builds nothing live: it runs site/build.py (switch as it stands) and site/build.py --preview, which never touches index.html
beyond the normal build, and opens the two preview files from disk. Posts from the form are caught in the browser and go nowhere."""
import json, pathlib, re, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
RES = []
BANNED = ["publish widely", "distribute", "knowledge base", "source of truth", "signals", "\u2014", "\u2013", "*"]


def ok(name, good, got=None):
    RES.append(bool(good)); print("  %s  %s%s" % ("ok  " if good else "FAIL", name, "" if good else "   got: %r" % (got,)))


def strings(x, out):
    if isinstance(x, str):
        out.append(x)
    elif isinstance(x, list):
        for v in x:
            strings(v, out)
    elif isinstance(x, dict):
        for k, v in x.items():
            if not str(k).startswith("_"):
                strings(v, out)
    return out


norm = lambda s: re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()

GATHER = """() => {
  const out = [], demo = document.querySelector('.fv-demo');
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (w.nextNode()) { const n = w.currentNode, p = n.parentElement; if (!p || p.closest('script,style,[aria-hidden=true],.fv-visual')) continue; const t = n.textContent.trim(); if (t) out.push({ t: t, demo: !!(demo && demo.contains(p)) }); }
  document.querySelectorAll('[aria-label],[placeholder],[title],[alt]').forEach(el => !el.closest('.fv-visual') && ['aria-label', 'placeholder', 'title', 'alt'].forEach(a => { if (el.hasAttribute(a)) out.push({ t: el.getAttribute(a), demo: !!(demo && demo.contains(el)) }); }));
  out.push({ t: document.title, demo: false }); out.push({ t: document.querySelector('meta[name=description]').content, demo: false });
  return out; }"""


def main():
    from playwright.sync_api import sync_playwright
    shots = pathlib.Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
    sw = json.loads((SITE / "switches.json").read_text())
    ok("the homepage_v4 switch ships off", sw.get("homepage_v4") is False, sw.get("homepage_v4"))
    live = subprocess.run(["git", "show", "HEAD:site/index.html"], cwd=ROOT, capture_output=True).stdout
    subprocess.run([sys.executable, str(SITE / "build.py")], cwd=SITE, capture_output=True, check=True)
    ok("switch off: index.html is identical to the committed build, byte for byte", (SITE / "index.html").read_bytes() == live)
    subprocess.run([sys.executable, str(SITE / "build.py"), "--preview"], cwd=SITE, capture_output=True, check=True)
    ok("a preview leaves index.html alone", (SITE / "index.html").read_bytes() == live)
    copy = json.loads((SITE / "homepage-copy-draft.json").read_text()); fixture = json.loads((ROOT / "fixture" / "demo" / "manifest.json").read_text())
    c_all = [norm(s.replace("*", "")) for s in strings(copy, [])] + [norm(copy["demo_draft_label"].replace("NAME", copy["demo_person"]))]
    f_all = [norm(s) for s in strings(fixture, [])]
    shown_never = [norm(s.replace("*", "")) for s in copy["h1_options"] if s != copy["h1"]]
    BASE = "https://preview.verocontext.test/"            # a made-up address served from the files on disk, so the form's own paths resolve
    with sync_playwright() as p:
        b0 = p.chromium.launch()
        class B:                                            # every page gets the preview files and nothing from the network but fonts
            def new_page(self, **kw):
                pg = b0.new_page(**kw)
                pg.route(BASE + "*", lambda r: r.fulfill(status=200, content_type="text/html", body=(SITE / "preview" / r.request.url.split("/")[-1]).read_text()) if r.request.url.endswith(".html") else r.fulfill(status=204, body=""))
                return pg
            def close(self):
                b0.close()
        b = B()
        for name, terms in (("homepage-v4.html", False), ("homepage-v4-terms.html", True)):
            tag = "terms on" if terms else "terms off"; posts, errs = [], []
            pg = b.new_page(viewport={"width": 1280, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
            def catch(route):
                posts.append((route.request.url, route.request.post_data)); route.fulfill(status=200, content_type="application/json", body='{"ok":true}', headers={"access-control-allow-origin": "*"})
            pg.route("**/early-access", catch); pg.route("**/api/early-access", catch)
            pg.goto(BASE + name); pg.wait_for_timeout(700)
            got = pg.evaluate(GATHER)
            stray = [g["t"] for g in got if not any(norm(g["t"]) in s for s in (c_all + f_all))]
            ok("%s: every reader-visible string is in the copy file or the demo fixture (%d strings)" % (tag, len(got)), not stray, stray[:6])
            text = " \n ".join(g["t"] for g in got); low = text.lower()
            ok("%s: none of the barred words or marks appear" % tag, not [x for x in BANNED if x in low], [x for x in BANNED if x in low])
            allowed = set(re.findall(r"\d+(?:\.\d+)?", copy["proof_body"])) | {p_["index"].split()[0] for p_ in copy["pillars"]}
            badn = [n for g in got if not g["demo"] for n in re.findall(r"\d+(?:\.\d+)?", g["t"]) if n not in allowed]
            ok("%s: every number outside the demo panel is in proof_body or is a section index" % tag, not badn, badn)
            fx = " ".join(f_all); badd = [n for g in got if g["demo"] for n in re.findall(r"\d+(?:\.\d+)?", g["t"]) if n not in fx]
            ok("%s: every number inside the demo panel is in the demo fixture" % tag, not badd, badd)
            ok("%s: the headline is h1, with its italic phrase, and no alternative headline is shown" % tag, norm(pg.inner_text("h1")) == norm(copy["h1"].replace("*", "")) and pg.locator("h1 em").count() == 1 and not [s for s in shown_never if s in norm(text)])
            html = (SITE / "preview" / name).read_text(); cur = live.decode(); vi = cur.index('<div class="fv-visual"'); vis = cur[vi:cur.index("</section>", vi)]
            w0 = pg.inner_text("#fv-rotate"); pg.wait_for_timeout(3400)
            ok("%s: the circle image is the live page's, unchanged, and its word still rotates; the strip's side labels are gone" % tag, vis in html and pg.inner_text("#fv-rotate") != w0 and pg.locator(".fv-strip-label").count() == 0)
            ok("%s: the nav labels are the idea and product kickers, pointing at those sections" % tag, pg.locator(".fv-nav a[href='#idea']").inner_text() == copy["idea_kicker"] and pg.locator(".fv-nav a[href='#product']").inner_text() == copy["product_kicker"] and pg.locator("#idea, #product").count() == 2)
            ok("%s: the Google sentence is a quotation linked to its source" % tag, pg.locator(".fv-cite blockquote a").get_attribute("href") == copy["_sources"]["google_guidance"] and "It is critical to manually factcheck" in pg.inner_text(".fv-cite"))
            ok("%s: Glenn Gabe's name links to his video" % tag, pg.locator(".fv-shift-body a", has_text="Glenn Gabe").get_attribute("href") == copy["_sources"]["glenn_gabe"])
            tiles = [norm(t) for t in pg.locator(".fv-tile").all_inner_texts()]
            ok("%s: four plain tiles: 19 wrong, 9 no answer, 92 right, 0 of 30 named" % tag, [t.lower() for t in tiles] == ["19 wrong", "9 no answer", "92 right", "0 of 30 named"], tiles)
            ok("%s: 'one manufacturer, first day' is visible beside the tiles" % tag, pg.locator(".fv-proof-cap").is_visible() and norm(pg.inner_text(".fv-proof-cap")).lower() == "one manufacturer, first day")
            tabs = pg.locator(".fv-demo-tab"); seen = []
            for i in range(tabs.count()):
                tabs.nth(i).click(); pg.wait_for_timeout(120); seen.append((norm(tabs.nth(i).inner_text()), pg.locator(".fv-demo-main:visible").count(), pg.locator(".fv-demo-main:visible .fv-live-chip").inner_text()))
            ok("%s: three tabs, Record, Conversations, Answers, one panel at a time, each marked as an invented example" % tag, [s[0] for s in seen] == ["Record", "Conversations", "Answers"] and all(s[1] == 1 and s[2] == copy["demo_marker"] for s in seen), seen)
            marks = [norm(x).lower() for x in pg.locator(".fv-ans i").all_inner_texts()]
            ok("%s: Answers marks the assistants right, wrong and missing" % tag, marks == ["right", "wrong", "missing"], marks)
            ok("%s: the panel names no real assistant, forum or company" % tag, not re.search(r"chatgpt|gemini|perplexity|google|reddit|lisclare", pg.inner_text(".fv-demo").lower()))
            # the form
            bot = pg.locator("#fv-form input[name=company_site][tabindex='-1'][aria-hidden=true]").count()
            body = norm(pg.inner_text(".fv-cta-copy")); note = norm(pg.inner_text(".fv-form-note"))
            if terms:
                ok("terms on: the section does not promise one note, and the form's own wording replaces the note", "one note" not in (body + pg.inner_text(".fv-hero-note")).lower() and body == norm(copy["cta_body_with_sequence"]) and note == norm(copy["form"]["receive"]) and pg.locator("#fv-accept").count() == 1)
                pg.fill("#fv-email", "someone@example.com"); pg.evaluate("document.getElementById('fv-form').requestSubmit ? document.getElementById('fv-form').dispatchEvent(new Event('submit', {cancelable: true})) : 0"); pg.wait_for_timeout(300)
                ok("terms on: without the acceptance box nothing is sent", not posts and norm(pg.inner_text(".fv-form-note")) == copy["form"]["tick"], posts)
                pg.check("#fv-accept"); pg.click("#fv-form button[type=submit]"); pg.wait_for_selector(".fv-confirm", timeout=8000)
                d = json.loads(posts[0][1]) if posts else {}
                ok("terms on: it posts to the app's record of people as before, with the acceptance and its wording", len(posts) == 1 and posts[0][0] == "https://app.verocontext.com/api/early-access" and d == {"email": "someone@example.com", "company_site": "", "accept": True, "wording": "ea-1"}, posts)
            else:
                ok("terms off: the section and the note are cta_body and cta_note, with no acceptance box", body == norm(copy["cta_body"]) and note == norm(copy["cta_note"]) and pg.locator("#fv-accept").count() == 0)
                pg.fill("#fv-email", "someone@example.com"); pg.click("#fv-form button[type=submit]"); pg.wait_for_selector(".fv-confirm", timeout=8000)
                d = json.loads(posts[0][1]) if posts else {}
                ok("terms off: it posts to /early-access as before, with the email and the bot field", len(posts) == 1 and posts[0][0].endswith("/early-access") and "api" not in posts[0][0] and d == {"email": "someone@example.com", "company_site": ""}, posts)
            said = norm(pg.inner_text(".fv-confirm"))
            ok("%s: the thank-you is the form's own wording, with the address" % tag, "someone@example.com" in said and copy["form"]["done_title"] in said, said)
            ok("%s: the bot field is still in the form and out of sight" % tag, bot == 1, bot)
            ok("%s: no script error" % tag, not errs, errs)
            if shots:
                pg.reload(); pg.wait_for_timeout(900); pg.screenshot(path=str(shots / ("v4-desktop%s.png" % ("-terms" if terms else ""))), full_page=True)
            pg.close()
            # reduced motion and phone width
            ph = b.new_page(viewport={"width": 390, "height": 800}, reduced_motion="reduce"); ph.goto(BASE + name); ph.wait_for_timeout(700)
            ok("%s: nothing moves under prefers-reduced-motion" % tag, ph.evaluate("getComputedStyle(document.querySelector('.fv-orbit')).animationIterationCount") == "1" and float(ph.evaluate("parseFloat(getComputedStyle(document.querySelector('.fv-orbit')).animationDuration)")) < 0.001)
            wide = ph.evaluate("[...document.querySelectorAll('.vc-root *')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right > innerWidth + 1 && !e.closest('.fv-visual, .fv-cta') && getComputedStyle(e).position !== 'absolute'; }).map(e => e.className).slice(0, 5)")
            ok("%s: at phone width nothing runs off the side" % tag, not wide, wide)
            for i in range(3):
                ph.locator(".fv-demo-tab").nth(i).click(); ph.wait_for_timeout(100)
            ok("%s: at phone width the three tabs still work" % tag, ph.locator(".fv-demo-main:visible").count() == 1 and ph.locator(".fv-demo-main:visible").get_attribute("data-panel") == "t2")
            if shots:
                ph.locator(".fv-demo-tab").nth(0).click(); ph.evaluate("scrollTo(0,0)"); ph.screenshot(path=str(shots / ("v4-phone%s.png" % ("-terms" if terms else ""))), full_page=True)
                if not terms:
                    d2 = b.new_page(viewport={"width": 1280, "height": 900}); d2.goto(BASE + name)
                    for i, nm in enumerate(("record", "conversations", "answers")):
                        d2.locator(".fv-demo-tab").nth(i).click(); d2.wait_for_timeout(150); d2.locator(".fv-demo").screenshot(path=str(shots / ("v4-tab-%s.png" % nm)))
                    d2.close()
            ph.close()
        b.close()
    print("TEST SUMMARY: %d of %d passed" % (sum(RES), len(RES))); sys.exit(0 if all(RES) else 1)


if __name__ == "__main__":
    main()
