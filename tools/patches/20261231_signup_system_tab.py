#!/usr/bin/env python3
"""System gains a Sign-ups tab for operators: the switches, what is not ready, and people by state. Counts only: no
address is shown. The nightly self-test gains a sign-up group that needs no network. Idempotent, anchor-checked."""
import pathlib, sys
R = pathlib.Path(__file__).resolve().parents[2]
P = R / "app" / "app.js"; s = P.read_text(); T = R / "tools" / "selftest.py"; t = T.read_text()
if "signupTab" in s:
    sys.exit("already applied")
def once(s, a, b, name):
    if s.count(a) != 1:
        sys.exit("%s: anchor found %d times, nothing written" % (name, s.count(a)))
    return s.replace(a, b)
s = once(s, 'billing: "billing", watch: "watch", check: "check" })[route().sub]', 'billing: "billing", signups: "signups", watch: "watch", check: "check" })[route().sub]', "routes")
s = once(s, '["billing", "Billing"], ["watch", "Watch"]', '["billing", "Billing"], ["signups", "Sign-ups"], ["watch", "Watch"]', "tab")
s = once(s, 'k !== "billing" && k !== "watch" && k !== "check") tabs3[k].n.textContent', 'k !== "billing" && k !== "signups" && k !== "watch" && k !== "check") tabs3[k].n.textContent', "counts")
s = once(s, 'else if (k === "billing") billingTab(); else if (k === "watch")', 'else if (k === "billing") billingTab(); else if (k === "signups") signupTab(); else if (k === "watch")', "show")
s = once(s, "      function billingTab() {\n", r'''      function signupTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("signup_counts", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "Sign-ups could not be loaded."))); return; }
          var d = r.data, sw = d.switches || {}, rd = d.ready || {}, pe = d.people || {}, se = d.sent || {}, cp = rd.copy || {};
          list.appendChild(el("p", "hint", "People who gave us their details on verocontext.com, and the emails sent to them. Counts only: no address is shown here. Each switch is changed on the server, on Adrian's word, never from this page."));
          function tbl(title, rows) { var p = el("div", "panel"); list.appendChild(p); p.appendChild(el("h2", null, title)); var tb = el("table", "spec"); rows.forEach(function (x) { var tr = el("tr"); tr.appendChild(el("th", null, x[0])); var td = el("td", x[2] ? "bad" : null, String(x[1])); tr.appendChild(td); tb.appendChild(tr); }); p.appendChild(tb); return p; }
          tbl("Switches", [["Early-access emails", sw.early_access_sequence ? "ON" : "Off"], ["Free check sign-up", sw.signup_open ? "ON" : "Off"], ["Paid sign-up", sw.signup_paid_open ? "ON" : "Off"], ["Test addresses that may use sign-up while it is closed", d.test_addresses || 0]]);
          var word = function (st) { return cp[st] === "approved" ? "Approved" : cp[st] === "drafted" ? "Drafted, not approved" : "Not written"; };
          tbl("Before anything can be sent", [["Terms and privacy policy published", rd.terms ? "Yes" : "No", !rd.terms], ["A sending address", rd.from ? "Set" : "Not set", !rd.from], ["A reply address that is read", rd.reply_to ? "Set" : "Not set", !rd.reply_to],
            ["First email: confirm the address", word("confirm"), cp.confirm !== "approved"], ["Second email: the problem", word("problem"), cp.problem !== "approved"], ["Third email: the product and the offer", word("offer"), cp.offer !== "approved"]]);
          tbl("People", [["Recorded", pe.recorded || 0], ["From early access", pe.early_access || 0], ["From the sign-up page", pe.signup || 0], ["On the list before there were terms (sent nothing)", pe.before_terms || 0], ["Accepted the terms", pe.accepted || 0], ["Confirmed their address", pe.confirmed || 0],
            ["Asked for product news", pe.news || 0], ["Unsubscribed", pe.unsubscribed || 0], ["Bounced", pe.bounced || 0]]);
          tbl("Emails sent", [["First: confirm the address", se.confirm || 0], ["Second: the problem", se.problem || 0], ["Third: the product and the offer", se.offer || 0]]);
        });
      }
      function billingTab() {
''', "tab body")
t = once(t, "def billing_checks(tid, ok):\n", '''def signup_checks(ok):
    """The record of people and the early-access emails. No network, no email. Its own connection; everything is rolled back."""
    import signup
    c = db.connect(); signup_done = signup.done; signup.done = lambda c_: None; sent = []

    class R:
        status_code = 202
    try:
        ok("sign-up", "every switch is off", c.execute("select early_access_sequence or signup_open or signup_paid_open from signup_settings").fetchone()[0] is False)
        sub = lambda **p: c.execute("select signup_submit(%s)", (json.dumps(dict({"form": "early_access", "wording": "ea-1"}, **p)),)).fetchone()[0]
        c.execute("update signup_settings set terms_version=null")
        ok("sign-up", "with no published terms nobody can be recorded", sub(email="st-a@verocontext.com", accept=True).get("why") == "terms_not_published")
        c.execute("update signup_settings set terms_version='t', privacy_version='p', from_email='a@verocontext.com', reply_to='b@verocontext.com'")
        ok("sign-up", "a submission without the acceptance box is refused", sub(email="st-a@verocontext.com").get("why") == "accept_needed")
        r = sub(email="st-a@verocontext.com", accept=True); sub(email="st-u@verocontext.com", accept=True)
        ok("sign-up", "with it, the wording version is recorded", r.get("ok") and c.execute("select wording_version from signup_person where id=%s", (r["person"],)).fetchone()[0] == "ea-1", r)
        for st in signup.STEPS:
            c.execute("insert into email_copy (step, version, subject, body, approved_at, approved_by) values (%s, 9001, %s, 'Body.', now(), 'self-test')", (st, "T " + st))
        go = lambda: (sent.clear(), signup.run(c, send=lambda m: sent.append(m) or R(), bounces=lambda: []))[1][0]
        ok("sign-up", "with the sequence switched off nothing is sent", go() == 0 and not sent)
        c.execute("update signup_settings set early_access_sequence=true"); c.execute("update signup_person set unsubscribed_at=now() where email='st-u@verocontext.com'")
        n = go(); to = [m["personalizations"][0]["to"][0]["email"] for m in sent]
        ok("sign-up", "switched on, the first email goes out, and never to an unsubscribed address", to == ["st-a@verocontext.com"], to)
        ok("sign-up", "it carries the one-click unsubscribe header and the registered office", sent and "List-Unsubscribe-Post" in sent[0]["headers"] and "NI637079" in sent[0]["content"][0]["value"])
        c.execute("update signup_person set accepted_at = now() - interval '9 days'")
        ok("sign-up", "an unconfirmed address gets the first email only", go() == 0 and not sent)
        c.execute("set local role authenticated")
        try:
            c.execute("select count(*) from signup_person"); seen = True
        except Exception:
            seen = False
        ok("sign-up", "a signed-in browser cannot read the record of people", not seen)
    finally:
        c.rollback(); signup.done = signup_done
        ok("sign-up", "and all of that was rolled back: the switches are off", c.execute("select early_access_sequence or signup_open or signup_paid_open from signup_settings").fetchone()[0] is False
           and c.execute("select count(*) from signup_person where email like 'st-%%@verocontext.com'").fetchone()[0] == 0)
        c.close()


def billing_checks(tid, ok):
''', "selftest group")
t = once(t, '''    try:                                                    # the loop a client lives in''', '''    try:
        signup_checks(ok)
    except Exception as e:
        ok("sign-up", "these checks could be run", False, "%s: %s" % (type(e).__name__, db.scrub(str(e))[:180]))
    try:                                                    # the loop a client lives in''', "selftest call")
P.write_text(s); T.write_text(t); print("applied")
