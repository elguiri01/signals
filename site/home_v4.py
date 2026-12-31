"""home_v4.py -- the version 4 homepage, built by build.py behind the homepage_v4 switch.

Every reader-visible string comes from homepage-copy-draft.json or from the invented demo company in fixture/demo.
No copy is written in this file. A string the page needs and the file lacks is an error, not a place to improvise:
run site/copy_fill.py, which asks DeepSeek for it."""
import html as H, json, pathlib, re

HERE = pathlib.Path(__file__).resolve().parent
COPY = HERE / "homepage-copy-draft.json"
DEMO = HERE.parent / "fixture" / "demo" / "manifest.json"

MARK = ('<svg viewBox="0 0 24 24" fill="none"><path d="M6 7.5 12 12m6-4.5L12 12m0 0v6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"></path>'
        '<circle cx="6" cy="6" r="2.4" stroke="currentColor" stroke-width="1.6"></circle><circle cx="18" cy="6" r="2.4" stroke="currentColor" stroke-width="1.6"></circle>'
        '<circle cx="12" cy="12" r="2.1" fill="currentColor"></circle><circle cx="12" cy="18" r="2.4" stroke="currentColor" stroke-width="1.6"></circle></svg>')

CSS4 = r"""
.fv-hero h1 em { display:block; }
.fv-strip-inner { justify-content:center; text-align:center; }
.fv-shift-body p + p { margin-top:18px; } .fv-shift-body a { color:var(--ink); text-decoration:underline!important; text-underline-offset:3px; text-decoration-color:var(--moss)!important; } .fv-shift-body a:hover { color:var(--moss); }
.fv-cite { margin:22px 0; padding:22px 24px; background:var(--cream); } .fv-cite blockquote { font:500 17px/1.55 'Manrope',sans-serif; letter-spacing:-.3px; color:var(--ink); } .fv-cite blockquote a { text-decoration:none!important; } .fv-cite blockquote a:hover { color:var(--moss); }
.fv-loop { margin-top:64px; padding-top:34px; border-top:1px solid var(--line); font:500 clamp(20px,2.3vw,27px)/1.4 'Manrope',sans-serif; letter-spacing:-.8px; color:var(--ink); }
.fv-contrast { margin-top:18px; color:#607287; font-size:14px; line-height:1.75; }
.fv-proof { border-top:1px solid var(--line); } .fv-proof-grid { display:grid; grid-template-columns:1fr 1fr; gap:72px; align-items:start; } .fv-proof-body { margin-top:26px; max-width:500px; color:#607287; font-size:15px; line-height:1.8; }
.fv-proof-cap { font:10px 'DM Mono',monospace; letter-spacing:1.2px; text-transform:uppercase; color:var(--ink); margin-bottom:14px; display:flex; align-items:center; gap:10px; } .fv-proof-cap:before { content:""; width:7px; height:7px; border-radius:50%; background:var(--lime); }
.fv-tiles { display:grid; grid-template-columns:1fr 1fr; border-top:1px solid var(--line); border-left:1px solid var(--line); } .fv-tile { border-right:1px solid var(--line); border-bottom:1px solid var(--line); padding:26px 24px 24px; }
.fv-tile b { display:block; font:600 clamp(38px,4.6vw,56px)/1 'Manrope',sans-serif; letter-spacing:-2.6px; color:var(--ink); white-space:nowrap; } .fv-tile span { display:block; margin-top:12px; font:11px 'DM Mono',monospace; letter-spacing:1px; text-transform:uppercase; color:#52677B; }
.fv-work h2 { font:600 clamp(36px,4.3vw,54px)/1.08 'Manrope',sans-serif; letter-spacing:-2.8px; margin:16px 0 0; } .fv-work h2 em { font-family:Georgia,serif; font-weight:400; color:var(--moss); }
.fv-demo-main { min-width:0; } .fv-demo-top { gap:14px; } .fv-live-chip { white-space:nowrap; }
.fv-rec { margin-top:19px; padding:20px; background:var(--cream); } .fv-rec .fv-source-label { margin-bottom:10px; } .fv-rec-fact { font:600 17px/1.4 'Manrope',sans-serif; letter-spacing:-.4px; color:var(--ink); } .fv-rec-src { margin-top:13px; font-size:11px; color:#415D79; line-height:1.6; } .fv-rec-src b { font:9px 'DM Mono',monospace; letter-spacing:.7px; text-transform:uppercase; margin-right:8px; color:#415D79; }
.fv-flag { margin-top:14px; border:1px solid var(--line); padding:18px 20px; } .fv-flag-head { display:inline-block; background:var(--lime); color:var(--deep); font:9px 'DM Mono',monospace; letter-spacing:.6px; text-transform:uppercase; padding:6px 9px; } .fv-flag-pair { display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:14px; } .fv-flag-pair div { font-size:12px; color:var(--ink); line-height:1.55; } .fv-flag-pair small { display:block; margin-top:6px; color:#607287; font-size:11px; } .fv-flag p { margin-top:14px; color:#536A82; font-size:11px; line-height:1.65; }
.fv-thread { margin-top:19px; border:1px solid var(--line); padding:18px 20px; } .fv-thread small { font:9px 'DM Mono',monospace; letter-spacing:.7px; text-transform:uppercase; color:#607287; } .fv-thread h4 { font:600 15px 'Manrope',sans-serif; letter-spacing:-.3px; margin:8px 0 8px; } .fv-thread p { font-size:12px; line-height:1.7; color:#415D79; }
.fv-picked { margin-top:12px; display:flex; flex-wrap:wrap; gap:10px; align-items:baseline; font-size:12px; color:var(--ink); } .fv-picked b { font:9px 'DM Mono',monospace; letter-spacing:.7px; text-transform:uppercase; color:var(--coral); }
.fv-draft { margin-top:14px; padding:18px 20px; background:var(--cream); } .fv-draft p { margin-top:10px; font-size:12px; line-height:1.7; color:var(--ink); }
.fv-ask { margin-top:19px; font:600 16px/1.45 'Manrope',sans-serif; letter-spacing:-.35px; } .fv-says { margin-top:12px; padding:14px 18px; background:var(--cream); font-size:12px; line-height:1.65; color:var(--ink); } .fv-says b { display:block; font:9px 'DM Mono',monospace; letter-spacing:.7px; text-transform:uppercase; color:#415D79; margin-bottom:6px; }
.fv-ans { display:grid; grid-template-columns:96px 1fr auto; gap:14px; align-items:start; padding:13px 0; border-top:1px solid rgba(16,41,65,.11); } .fv-ans:first-of-type { margin-top:16px; } .fv-ans b { font:9px 'DM Mono',monospace; letter-spacing:.6px; text-transform:uppercase; color:#607287; padding-top:3px; } .fv-ans span { font-size:12px; line-height:1.6; color:#294661; }
.fv-ans i { font:9px 'DM Mono',monospace; font-style:normal; letter-spacing:.7px; text-transform:uppercase; padding:5px 8px; border:1px solid var(--line); color:var(--ink); white-space:nowrap; } .fv-ans i.wrong { background:var(--ink); color:var(--paper); border-color:var(--ink); } .fv-ans i.right { background:var(--lime); border-color:var(--lime); color:var(--deep); }
.fv-demo-note { margin-top:16px; color:#536A82; font-size:11px; line-height:1.6; }
.fv-also { margin-top:60px; padding-top:26px; border-top:1px solid var(--line); color:#607287; font-size:14px; line-height:1.75; }
.fv-accept { display:flex; gap:9px; align-items:flex-start; margin:13px 0 0; font-size:11px; line-height:1.5; color:var(--ink); cursor:pointer; } .fv-accept input { margin:2px 0 0; width:14px; height:14px; accent-color:var(--deep); flex:0 0 auto; } .fv-accept a { text-decoration:underline!important; }
@media (max-width:850px) { .fv-proof-grid { grid-template-columns:1fr; gap:38px; } .fv-loop { margin-top:44px; } .fv-pillars { grid-template-columns:1fr; } .fv-pillar { border-right:0; border-bottom:1px solid var(--line); min-height:0; padding:24px 0; } .fv-pillar + .fv-pillar { padding-left:0; } .fv-pillar p { max-width:none; } .fv-demo { grid-template-columns:1fr; } .fv-demo-nav { grid-template-columns:repeat(3,1fr); } .fv-demo-tab { justify-content:center; } .fv-demo-status { margin-top:16px; } }
@media (max-width:600px) { .fv-section { padding:76px 0; } .fv-flag-pair { grid-template-columns:1fr; } .fv-ans { grid-template-columns:1fr auto; } .fv-ans span { grid-column:1 / -1; grid-row:2; } .fv-demo-main { padding:22px 18px 24px; } .fv-demo-tab { font-size:10px; padding:10px 4px; gap:6px; } .fv-tile { padding:20px 16px; } .fv-tile b { letter-spacing:-2px; } .fv-cite { padding:18px; } .fv-cite blockquote { font-size:15px; } .fv-demo-top { align-items:flex-start; } .fv-strip-phrase { line-height:1.9; } }
"""


def need(d, *keys):
    missing = [k for k in keys if k not in d]
    if missing:
        raise SystemExit("ABORT: the copy file has no %s. Run site/copy_fill.py; nothing written." % ", ".join(missing))


def e(s):
    return H.escape(str(s), quote=True)


def em(s):
    """A phrase in *asterisks* becomes the italic emphasis. Asterisks never reach the page."""
    out = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", e(s))
    if "*" in out:
        raise SystemExit("ABORT: a stray asterisk in %r; nothing written." % s)
    return out


def demo_strings():
    m = json.loads(DEMO.read_text())
    def doc(line):
        for d in m["documents"]:
            if line in d["body"]:
                return d
        raise SystemExit("ABORT: the demo fixture no longer holds %r; nothing written." % line)
    def one(rows, key, val):
        for r in rows:
            if r[key] == val:
                return r
        raise SystemExit("ABORT: the demo fixture no longer holds %s; nothing written." % val)
    fact, other, says = "The membrane lasts 24 months.", "Replace the membrane every 36 months.", "The RO5 is for water that is already safe from bacteria. On a private well, disinfect the water first."
    th = one(m["threads"], "key", "orange-stains")
    return {"company": one(m["entities"], "kind", "organisation")["name"], "fact": fact, "fact_doc": doc(fact), "other": other, "other_doc": doc(other), "says": says, "says_doc": doc(says),
            "thread": th, "forum": one(m["sources"], "host", th["host"])["name"], "pain": [p for p in m["pain_points"] if p[0] == "well-water-iron-sulfur"][0][1]}


SHIFT_CSS = r""".fv-shift-body p + p { margin-top:18px; } .fv-shift-body a { color:var(--ink); text-decoration:underline!important; text-underline-offset:3px; text-decoration-color:var(--moss)!important; } .fv-shift-body a:hover { color:var(--moss); }
.fv-cite { margin:22px 0; padding:22px 24px; background:var(--cream); } .fv-cite blockquote { font:500 17px/1.55 'Manrope',sans-serif; letter-spacing:-.3px; color:var(--ink); } .fv-cite blockquote a { text-decoration:none!important; } .fv-cite blockquote a:hover { color:var(--moss); }"""


def shift_section(c):
    src = c["_sources"]
    q = re.match(r'^(.*?)"([^"]+)"\s*(.*)$', c["shift_body"], re.S)
    if not q or "Glenn Gabe" not in q.group(3):
        raise SystemExit("ABORT: shift_body no longer holds the quotation and Glenn Gabe's name; nothing written.")
    before, quote, after = q.group(1).strip(), q.group(2), q.group(3)
    cut = before.rfind(". ") + 1
    intro, leadin = before[:cut].strip(), before[cut:].strip()
    after = e(after).replace("Glenn Gabe", '<a href="%s" target="_blank" rel="noopener">Glenn Gabe</a>' % e(src["glenn_gabe"]), 1)
    shift = ('<p>%s</p><p>%s</p><div class="fv-cite"><blockquote cite="%s"><a href="%s" target="_blank" rel="noopener">%s</a></blockquote></div><p>%s</p>'
             % (e(intro), e(leadin), e(src["google_guidance"]), e(src["google_guidance"]), e(quote), after))
    return '<section class="fv-container fv-section" id="shift"><div class="fv-intro"><div><div class="fv-kicker">%s</div><h2>%s</h2></div><div class="fv-intro-body fv-shift-body">%s</div></div></section>' % (e(c["shift_kicker"]), em(c["shift_h2"]), shift)


def render(css, js_check, sw, terms, live_visual, live_rotate):
    c = json.loads(COPY.read_text()); f = c.get("form") or {}
    need(c, "h1", "title", "meta_description", "hero_kicker", "hero_lead", "hero_body", "hero_button", "hero_link", "hero_note", "hero_nodes", "hero_hub", "strip", "shift_kicker", "shift_h2", "shift_body",
         "idea_kicker", "idea_h2", "idea_body", "pillars", "loop_line", "contrast_line", "proof_kicker", "proof_h2", "proof_body", "proof_tiles", "proof_caption", "product_kicker", "product_h2", "product_body",
         "pull_quote", "pull_quote_aside", "also_line", "cta_kicker", "cta_h2", "cta_body", "cta_label", "cta_note", "footer_tagline", "cta_body_with_sequence", "hero_note_with_sequence", "hero_visual_label", "form",
         "demo_tabs", "demo_tabs_label", "demo_marker", "demo_marker_note", "demo_record_heading", "demo_fact_label", "demo_source_label", "demo_contradiction_label", "demo_contradiction_note",
         "demo_conversations_heading", "demo_problem_label", "demo_person", "demo_draft_label", "demo_reply", "demo_answers_heading", "demo_question", "demo_record_says_label", "demo_assistants",
         "demo_wrong_answer", "demo_right_answer")
    d = demo_strings(); src = c["_sources"]
    if c["proof_caption"] not in c["proof_body"]:
        raise SystemExit("ABORT: the words beside the tiles are no longer in proof_body; nothing written.")
    states = re.search(r"\b(right), (wrong) or (missing)\b", c["pillars"][2]["p"])            # the three marks, in the copy's own words
    if not states:
        raise SystemExit("ABORT: the third pillar no longer names the three marks; nothing written.")
    right, wrong, missing = states.groups()

    # The shift: the Google sentence is set as a quotation linked to its source, and Glenn Gabe's name to his video.
    shift_html = shift_section(c)

    icons = ["shield-check", "circle-question-mark", "search"]
    nodes = "".join('<div class="fv-node %s"><b>{{%s}}%s</b><span>%s</span></div>' % (cls, ic, e(n["label"]), e(n["text"])) for cls, ic, n in zip(("establish", "distribute", "evolve"), icons, c["hero_nodes"]))
    strip = " <span>\u2022</span> ".join(e(x.strip()) for x in c["strip"].split("\u2022"))
    pillars = "".join('<article class="fv-pillar"><div class="fv-pillar-top"><span class="fv-pillar-index">%s</span><span class="fv-pillar-icon">{{%s}}</span></div><h3>%s</h3><p>%s</p></article>'
                      % (e(p["index"]), ic, e(p["h3"]), e(p["p"])) for ic, p in zip(icons, c["pillars"]))
    tiles = "".join('<div class="fv-tile"><b>%s</b><span>%s</span></div>' % (e(t["n"]), e(t["label"])) for t in c["proof_tiles"])
    tabs = "".join('<button class="fv-demo-tab%s" role="tab" aria-selected="%s" data-tab="t%d">{{%s}} %s</button>' % (" active" if i == 0 else "", "true" if i == 0 else "false", i, ic, e(t))
                   for i, (ic, t) in enumerate(zip(icons, c["demo_tabs"])))
    chip = '<span class="fv-live-chip">%s</span>' % e(c["demo_marker"])
    top = lambda small, h3: '<div class="fv-demo-top"><div><small>%s</small><h3>%s</h3></div>%s</div>' % (e(small), e(h3), chip)
    a, b, x = c["demo_assistants"]
    panels = (
        '<div class="fv-demo-main" data-panel="t0">' + top(d["company"], c["demo_record_heading"]) +
        '<div class="fv-rec"><div class="fv-source-label">{{shield-check}} %s</div><p class="fv-rec-fact">%s</p><p class="fv-rec-src"><b>%s</b>%s</p></div>'
        % (e(c["demo_fact_label"]), e(d["fact"]), e(c["demo_source_label"]), e(d["fact_doc"]["title"])) +
        '<div class="fv-flag"><span class="fv-flag-head">%s</span><div class="fv-flag-pair"><div>%s<small>%s</small></div><div>%s<small>%s</small></div></div><p>%s</p></div></div>'
        % (e(c["demo_contradiction_label"]), e(d["fact"]), e(d["fact_doc"]["title"]), e(d["other"]), e(d["other_doc"]["title"]), e(c["demo_contradiction_note"])) +
        '<div class="fv-demo-main" data-panel="t1" hidden>' + top(d["company"], c["demo_conversations_heading"]) +
        '<div class="fv-thread"><small>%s</small><h4>%s</h4><p>%s</p><div class="fv-picked"><b>%s</b>%s</div></div>'
        % (e(d["forum"]), e(d["thread"]["title"]), e(d["thread"]["text"]), e(c["demo_problem_label"]), e(d["pain"])) +
        '<div class="fv-draft"><div class="fv-source-label">%s</div><p>%s</p></div></div>' % (e(c["demo_draft_label"].replace("NAME", c["demo_person"])), e(c["demo_reply"])) +
        '<div class="fv-demo-main" data-panel="t2" hidden>' + top(d["company"], c["demo_answers_heading"]) +
        '<p class="fv-ask">%s</p><div class="fv-says"><b>%s</b>%s</div>' % (e(c["demo_question"]), e(c["demo_record_says_label"]), e(d["says"])) +
        '<div class="fv-ans"><b>%s</b><span>%s</span><i class="right">%s</i></div><div class="fv-ans"><b>%s</b><span>%s</span><i class="wrong">%s</i></div><div class="fv-ans"><b>%s</b><span></span><i>%s</i></div></div>'
        % (e(a), e(c["demo_right_answer"]), e(right), e(b), e(c["demo_wrong_answer"]), e(wrong), e(x), e(missing)))

    if terms:
        accept = ('<label class="fv-accept"><input type="checkbox" id="fv-accept" required><span>%s<a href="%s" target="_blank" rel="noopener">%s</a>%s<a href="%s" target="_blank" rel="noopener">%s</a>%s</span></label>'
                  % (e(f["accept_before"]), e(sw.get("terms_url") or "#terms-not-published"), e(f["accept_terms"]), e(f["accept_between"]), e(sw.get("privacy_url") or "#privacy-not-published"), e(f["accept_privacy"]), e(f["accept_after"])))
        note, cta_body, hero_note = f["receive"], c["cta_body_with_sequence"], c["hero_note_with_sequence"]
    else:
        accept, note, cta_body, hero_note = "", c["cta_note"], c["cta_body"], c["hero_note"]
    brand = '<a class="fv-brand" href="#top" aria-label="%s"><span class="fv-mark" aria-hidden="true">%s</span><span class="fv-wordmark"><span class="fv-wordmark-vero">Vero</span><span class="fv-wordmark-context">Context</span></span></a>' % (e(f["home_label"]), MARK)

    body = f"""<div class="vc-root"><div class="fv-grain" aria-hidden="true"></div><header class="fv-container fv-header">{brand}<nav class="fv-nav" aria-label="{e(f["nav_label"])}"><a href="#idea">{e(c["idea_kicker"])}</a><a href="#product">{e(c["product_kicker"])}</a><a class="fv-nav-cta" href="#early-access">{e(c["hero_button"])} {{{{arrow-up-right:14}}}}</a></nav></header>
<main id="top"><section class="fv-container fv-hero"><div><div class="fv-kicker">{e(c["hero_kicker"])}</div><h1>{em(c["h1"])}</h1><p class="fv-hero-copy"><strong>{e(c["hero_lead"])}</strong><br>{e(c["hero_body"])}</p><div class="fv-hero-actions"><a class="fv-button" href="#early-access">{e(c["hero_button"])} {{{{arrow-right}}}}</a><a class="fv-text-link" href="#idea">{e(c["hero_link"])} {{{{arrow-down-right}}}}</a></div><p class="fv-hero-note">{e(hero_note)}</p></div>
{live_visual}</section>
<div class="fv-strip"><div class="fv-container fv-strip-inner"><div class="fv-strip-phrase">{strip}</div></div></div>
{shift_html}
<section class="fv-container fv-section fv-proof" id="idea"><div class="fv-intro"><div><div class="fv-kicker">{e(c["idea_kicker"])}</div><h2>{em(c["idea_h2"])}</h2></div><div class="fv-intro-body">{e(c["idea_body"])}</div></div><div class="fv-pillars">{pillars}</div><p class="fv-loop">{e(c["loop_line"])}</p><p class="fv-contrast">{e(c["contrast_line"])}</p></section>
<section class="fv-container fv-section fv-proof" id="proof"><div class="fv-proof-grid"><div><div class="fv-kicker">{e(c["proof_kicker"])}</div><h2>{em(c["proof_h2"])}</h2><p class="fv-proof-body">{e(c["proof_body"])}</p></div><div><div class="fv-proof-cap">{e(c["proof_caption"])}</div><div class="fv-tiles">{tiles}</div></div></div></section>
<section class="fv-work" id="product"><div class="fv-container"><div class="fv-work-head"><div><div class="fv-kicker">{e(c["product_kicker"])}</div><h2>{em(c["product_h2"])}</h2></div><p>{e(c["product_body"])}</p></div>
<div class="fv-demo"><aside class="fv-demo-side"><div class="fv-demo-brand"><span aria-hidden="true">{MARK}</span>VeroContext</div><div class="fv-demo-nav" role="tablist" aria-label="{e(c["demo_tabs_label"])}">{tabs}</div><div class="fv-demo-status">{e(c["demo_marker"])}</div></aside>{panels}</div><p class="fv-demo-note">{e(c["demo_marker_note"])}</p></div></section>
<section class="fv-container fv-quote-section"><div class="fv-quote-grid"><div><div class="fv-quote-mark" aria-hidden="true">\u201c</div></div><div><blockquote class="fv-quote">{em(c["pull_quote"])}</blockquote><div class="fv-quote-aside">{e(c["pull_quote_aside"])}</div></div></div><p class="fv-also">{e(c["also_line"])}</p></section>
<section class="fv-cta" id="early-access"><div class="fv-container fv-cta-inner"><div><div class="fv-kicker">{e(c["cta_kicker"])}</div><h2>{em(c["cta_h2"])}</h2><p class="fv-cta-copy">{e(cta_body)}</p></div>
<div class="fv-signup"><form id="fv-form"><label class="fv-signup-label" for="fv-email">{e(c["cta_label"])}</label><div class="fv-form-row"><input id="fv-email" required autocomplete="email" placeholder="{e(f["placeholder"])}" type="email"><button type="submit" aria-label="{e(f["submit_label"])}">{{{{arrow-right}}}}</button></div><input type="text" name="company_site" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px">{accept}<p class="fv-form-note">{e(note)}</p></form></div></div></section></main>
<footer class="fv-footer"><div class="fv-container fv-footer-inner">{brand}<span class="fv-footer-domain">{e(c["footer_tagline"])}</span><div class="fv-footer-right"><a href="#idea">{e(c["idea_kicker"])}</a><a href="#early-access">{e(c["cta_kicker"])} {{{{chevron-right:12}}}}</a></div></div></footer></div>"""

    S = lambda k: json.dumps(f[k])
    if terms:
        send = ("if (!document.getElementById('fv-accept').checked) { btn.disabled = false; note.textContent = %s; return; }\n"
                "  fetch('https://app.verocontext.com/api/early-access', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: mail, company_site: form.company_site.value, accept: true, wording: 'ea-1' }) })" % S("tick"))
        done = "%s, %s, %s" % (S("done_title"), S("sent_before"), S("sent_after"))
    else:
        send = "fetch('/early-access', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: mail, company_site: form.company_site.value }) })"
        done = "%s, %s, %s" % (S("done_title"), S("done_before"), S("done_after"))
    js = live_rotate + """
document.querySelectorAll('.fv-demo-tab').forEach(function (t) {
  t.addEventListener('click', function () {
    document.querySelectorAll('.fv-demo-tab').forEach(function (o) { var on = o === t; o.classList.toggle('active', on); o.setAttribute('aria-selected', on); });
    document.querySelectorAll('.fv-demo-main').forEach(function (p) { p.hidden = p.dataset.panel !== t.dataset.tab; });
  });
});
document.getElementById('fv-form').addEventListener('submit', function (e) {
  e.preventDefault();
  var form = this, box = form.parentNode, mail = document.getElementById('fv-email').value.trim(), note = form.querySelector('.fv-form-note'), said = [DONE];
  var btn = form.querySelector('button'); btn.disabled = true;
  SEND
    .then(function (r) { return r.json().then(function (d) { return { ok: r.ok && d.ok, message: d.message }; }); })
    .then(function (r) {
      if (!r.ok) { btn.disabled = false; note.textContent = TERMS_MSG || FAILED; return; }
      box.innerHTML = '<div class="fv-confirm"><span class="fv-confirm-icon">CHECK</span><div><b></b><p></p></div></div>';
      box.querySelector('b').textContent = said[0]; box.querySelector('p').textContent = said[1] + mail + said[2];
    })
    .catch(function () { btn.disabled = false; note.textContent = FAILED; });
});
""".replace("DONE", done).replace("SEND", send).replace("TERMS_MSG", "r.message" if terms else "null").replace("FAILED", S("failed")).replace("CHECK", js_check)
    return c, css + CSS4, body, js
