#!/usr/bin/env python3
"""The early-access form gains the acceptance box and the line saying what will be sent, behind a switch that ships
off (site/switches.json). With the switch off build.py writes index.html exactly as before. --preview writes the new
form to site/preview/ only. Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[2] / "site" / "build.py"; s = P.read_text()
if "switches.json" in s:
    sys.exit("already applied")
def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written" % (name, s.count(a)))
    return s.replace(a, b)
s = once(s, "import pathlib, re\n", '''import json, pathlib, re, sys

SW = json.loads(pathlib.Path(__file__).with_name("switches.json").read_text())
PREVIEW = "--preview" in sys.argv
TERMS = PREVIEW or SW.get("early_access_terms") is True       # the new early-access form: off unless switched on, or a preview
if TERMS and not PREVIEW and not (SW.get("terms_url") and SW.get("privacy_url")):
    sys.exit("ABORT: the new early-access form is switched on but the terms and privacy policy have no published address. A person cannot accept terms that are not published.")
WORDING = "ea-1"                                              # must match consent_wording in the database, word for word
ACCEPT = 'I accept the <a href="%s" target="_blank" rel="noopener">terms</a> and the <a href="%s" target="_blank" rel="noopener">privacy policy</a>.' % (SW.get("terms_url") or "#terms-not-published", SW.get("privacy_url") or "#privacy-not-published")
RECEIVE = "You will receive a few emails about how VeroContext works and news of when it opens. Every email has an unsubscribe link."
''', "imports")
s = once(s, '''pathlib.Path(__file__).with_name("index.html").write_text(html)
print("wrote index.html", len(html), "bytes;", html.count("<svg"), "icons")''', '''if TERMS:
    def swap(h, a, b):
        if h.count(a) != 1:
            sys.exit("ABORT: the early-access form is not as this build expects; nothing written")
        return h.replace(a, b)
    html = swap(html, "</style></head>", ".fv-accept { display:flex; gap:9px; align-items:flex-start; margin:13px 0 0; font-size:11px; line-height:1.5; color:var(--ink); cursor:pointer; } .fv-accept input { margin:2px 0 0; width:14px; height:14px; accent-color:var(--deep); flex:0 0 auto; } .fv-accept a { text-decoration:underline!important; }</style></head>")
    html = swap(html, '<label class="fv-signup-label" for="fv-email">A note when early access opens</label>', '<label class="fv-signup-label" for="fv-email">Hear how it works, and when it opens</label>')
    html = swap(html, '<p class="fv-form-note">Just the useful details. No account or commitment required. We use your email only to tell you when early access opens.</p>',
                '<label class="fv-accept"><input type="checkbox" id="fv-accept" required><span>' + ACCEPT + '</span></label><p class="fv-form-note">' + RECEIVE + ' No account or commitment required.</p>')
    html = swap(html, "fetch('/early-access', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: mail, company_site: form.company_site.value }) })",
                "if (!document.getElementById('fv-accept').checked) { btn.disabled = false; note.textContent = 'Please tick the box to accept the terms and the privacy policy.'; return; }\\n  fetch('https://app.verocontext.com/api/early-access', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: mail, company_site: form.company_site.value, accept: true, wording: '" + WORDING + "' }) })")
    html = swap(html, ".then(function (r) { return r.json().then(function (d) { return { ok: r.ok && d.ok }; }); })", ".then(function (r) { return r.json().then(function (d) { return { ok: r.ok && d.ok, message: d.message }; }); })")
    html = swap(html, "if (!r.ok) throw new Error('refused');", "if (!r.ok) { btn.disabled = false; note.textContent = r.message || 'That did not go through. Please check the address and try again.'; return; }")
    html = swap(html, "<p>We’ll send one note to ' + mail.replace(/[<>&\\"]/g, '') + ' when early access opens.</p>", "<p>We have sent an email to ' + mail.replace(/[<>&\\"]/g, '') + '. Open it and confirm your address to hear from us.</p>")
out = pathlib.Path(__file__).parent / "preview" / "early-access-terms.html" if PREVIEW else pathlib.Path(__file__).with_name("index.html")
out.write_text(html)
print("wrote", out.name, len(html), "bytes;", html.count("<svg"), "icons;", "NEW early-access form" if TERMS else "early-access form as before")''', "output")
P.write_text(s); print("applied")
