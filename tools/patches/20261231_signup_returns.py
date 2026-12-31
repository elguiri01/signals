#!/usr/bin/env python3
"""signup.py: the "late or partial" notice, the return emails after an abandoned Checkout, the copy briefs for both,
and the acceptance line. Idempotent, anchor-checked, backs up first."""
import pathlib, shutil, sys
P = pathlib.Path(__file__).resolve().parents[1] / "signup.py"
s = P.read_text()
if "def run_returns" in s:
    sys.exit("already applied")
EDITS = [
('''        step = {"first": "results_first", "done": "results_done"}[which]''',
 '''        step = {"first": "results_first", "done": "results_done", "late": "results_late"}[which]'''),
('''You are getting this because you asked for a free check of your website. There are two of these emails and no more.''',
 '''You are getting this because you asked for a free check of your website. There are at most three of these emails.'''),
('''NOTICES = ("results_first", "results_done")''', '''NOTICES = ("results_first", "results_done", "results_late")'''),
('''def write_one(step, llm=None):
    """(subject, body, notes). Each paragraph is passed sentence by sentence through the fact gate."""
    import context as cx
    facts = [(i, f) for i, f in enumerate(NOTICE_FACTS if step in NOTICES else FACTS)]''',
 '''LATE_FACTS = [
 "You asked VeroContext for a free check of your company's website.",
 "One part of your free check is taking longer than it should, or could not be finished.",
 "We have been told and we are looking at it.",
 "Everything found so far is kept, and you can see it now.",
 "Your results may be late, or one part of them may be missing.",
 "We will send one more email when the check is finished.",
 "You do not need to do anything.",
 "You sign in with the link below. There is no password.",
]
BRIEF["results_late"] = "A short notice, sent once, when a part of the person's free check has stalled or failed. Three or four sentences. Say plainly that a part is late or could not be finished, that we know, that what was found so far can be seen now, and that one more email follows when it is finished. Do not apologise more than once. Do not explain causes."

# The return emails after an abandoned Checkout. Two people reach Checkout: one with a finished free check, one with
# no company yet. Two emails each at most. Marketing email: one-click unsubscribe and the company footer are added.
RETURNS = ("return_free_1", "return_free_2", "return_paid_1", "return_paid_2")
def return_facts(s):
    return [
 "You started to subscribe to VeroContext and left before paying.",
 "Nothing was charged.",
 "The link below takes you back to where you were.",
 "The link works once, and for %d days." % int(s["return_link_days"]),
 "You pay on Stripe's own page. We never see your card.",
 "You can cancel at any time. Cancellation takes place at the end of the billing period.",
 "Your free check is finished and its results are waiting for you.",
 "The results of a free check are kept for %d days and then deleted, unless you subscribe." % int(s["free_keep_days"]),
 "If you subscribe, the free check becomes your account and nothing is read a second time.",
 "The rest of the results stay hidden unless you subscribe.",
 "No account was made, and the details you gave are kept, so you do not need to fill in the form again.",
 "If your email address is at your website's own domain, the same page also offers a free one-off check of your website, with no card.",
 "We will send one more reminder and then no more.",
 "This is the last email we will send about this.",
 "VeroContext cannot promise that an AI assistant's answers will change. It shows whether they did.",
]
BRIEF["return_free_1"] = "For a person whose free check is finished, who pressed Subscribe and left Stripe's page without paying. Sent an hour later. Three or four sentences. Use facts 0, 1, 6, 2 and 12, and 8 if it fits. Do not use facts 10 or 11. No pressure, no urgency."
BRIEF["return_free_2"] = "The second and last, to the same person, the next day. Three or four sentences, different in wording from a first reminder. Use facts 0, 1, 7, 9, 2, 3 and 13. Do not use facts 10 or 11. No pressure, no urgency."
BRIEF["return_paid_1"] = "For a person who chose to subscribe on the sign-up page, reached Stripe's page and left without paying. They have no account and no results. Sent an hour later. Three or four sentences. Use facts 0, 1, 10, 2, 4 and 12. Do not use facts 6, 7, 8 or 9. No pressure, no urgency."
BRIEF["return_paid_2"] = "The second and last, to the same person, the next day. Three or four sentences, different in wording from a first reminder. Use facts 0, 1, 2, 3, 11, 5 and 13. Do not use facts 6, 7, 8 or 9. No pressure, no urgency."

LINE_SYSTEM = """You write ONE sentence that sits under the acceptance tick box on a sign-up form for VeroContext, a software product.

Reply with a JSON object and nothing else: {"sentence": "..."}

Rules, all of them hard:
- Use ONLY the numbered FACTS. End the sentence with the number of each fact it rests on, in square brackets, like this [0] [1].
- One sentence, at most 30 words. Plain UK English at the reading age of a 12 year old. Write "we" for VeroContext and "you" for the reader.
- It must say that pressing the button starts the read. No exclamation mark, no em-dash, no praise words, no promise.
"""
LINE_FACTS = [
 "Pressing the button starts a read of the public website you have named.",
 "We read its public pages only.",
 "The first few pages are read at once, and the rest after you open the sign-in link we email you.",
]


def write_line(c, confirm, llm=None):
    """The acceptance line, as a new consent wording version that is NOT current. Making it current is Adrian's."""
    import context as cx, providers
    facts = list(enumerate(LINE_FACTS))
    if not confirm:
        print("would write one sentence with DeepSeek, under a cent. Add --confirm."); return
    txt, cost = (llm or (lambda p, sy: providers.write(p, system=sy, max_tokens=300)))("FACTS\\n" + "\\n".join("[%d] %s" % f for f in facts), LINE_SYSTEM)
    g = cx.gate_text(str(cx.parse(txt).get("sentence") or ""), facts)
    if not g or "\\u2014" in g[0] or "!" in g[0] or "button" not in g[0].lower():
        raise RuntimeError("the writer returned no sentence that passes the fact gate")
    cur = c.execute("select version, accept_label, news_label from consent_wording where form='signup' and current").fetchone()
    v = "su-%d" % (max(int(r[0].split("-")[1]) for r in c.execute("select version from consent_wording where form='signup'").fetchall()) + 1)
    c.execute("insert into consent_wording (version, form, current, accept_label, news_label, read_line) values (%s, 'signup', false, %s, %s, %s)", (v, cur[1], cur[2], g[0]))
    c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (null, 'signup.draft', 'deepseek', 'the acceptance line', 1, %s)", (round(float(cost or 0), 5),)); c.commit()
    print("%s drafted, NOT current (the form still shows %s):\\n   %s" % (v, cur[0], g[0]))


def run_returns(c, send=None, now_note=None):
    """Send the return emails that are due. Returns (sent, notes). Nothing while the switch is off. The link's secret
    is made here, put in the one email, and only its hash is kept."""
    import hashlib, secrets
    s, notes, n = settings(c), [], 0
    if not s["checkout_return_emails"]:
        return 0, ["the return emails are switched off: nothing sent"]
    if not (s.get("from_email") and s.get("reply_to")):
        return 0, ["no sending or reply address is set: nothing sent"]
    if send is None:
        import mail
        send = mail.send
    cols = ("person_id", "email", "n", "kind", "checkout_id", "unsub_token", "step", "version", "subject", "body")
    for row in [dict(zip(cols, r)) for r in c.execute("select * from return_due()").fetchall()][:MAX_RUN]:
        if not c.execute("select 1 from return_due(%s) where n=%s", (row["person_id"], row["n"])).fetchone():      # asked again at the moment of sending
            continue
        token = secrets.token_hex(32); h = hashlib.sha256(token.encode()).hexdigest()
        test = bool(NEVER.search(row["email"]))
        rid = c.execute("select return_issue(%s,%s,%s,%s,%s,%s,%s)", (row["person_id"], row["checkout_id"], row["n"], row["kind"], h, row["version"], "refused" if test else "sent")).fetchone()[0]; done(c)
        if not rid or test:
            continue
        m = compose(dict(row, body=row["body"].strip() + "\\n\\nPick up where you left off:\\n%s/return/%s" % (APP, token), confirm_token=""), s)
        try:
            ok = send(m).status_code in (200, 202)
        except Exception:
            ok = False
        if not ok:
            c.execute("update signup_return set state='failed' where id=%s", (rid,)); done(c); notes.append("one email was refused by the mail service and will not be tried again")
        n += ok
    return n, notes


def write_one(step, llm=None, s=None):
    """(subject, body, notes). Each paragraph is passed sentence by sentence through the fact gate."""
    import context as cx
    facts = [(i, f) for i, f in enumerate(LATE_FACTS if step == "results_late" else NOTICE_FACTS if step in NOTICES else return_facts(s or settings(db.connect())) if step in RETURNS else FACTS)]'''),
('''(st, v, subject, body, json.dumps(NOTICE_FACTS if st in NOTICES else FACTS)))''',
 '''(st, v, subject, body, json.dumps(LATE_FACTS if st == "results_late" else NOTICE_FACTS if st in NOTICES else return_facts(settings(c)) if st in RETURNS else FACTS)))'''),
('''        st = [x for x in a[1:] if x in STEPS + NOTICES] or list(STEPS); draft(c, st, "--confirm" in a)
    elif cmd == "show":
        show(c, [x for x in a[1:] if x in STEPS + NOTICES] or list(STEPS))
    elif cmd == "approve" and len(a) == 4 and a[1] in STEPS + NOTICES:''',
 '''        st = [x for x in a[1:] if x in STEPS + NOTICES + RETURNS] or list(STEPS); draft(c, st, "--confirm" in a)
    elif cmd == "line":
        write_line(c, "--confirm" in a)
    elif cmd == "returns":
        n, notes = run_returns(c)
        if n or (notes and "switched off" not in notes[0]):
            print("%d sent%s" % (n, "; " + "; ".join(notes) if notes else ""))
    elif cmd == "show":
        show(c, [x for x in a[1:] if x in STEPS + NOTICES + RETURNS] or list(STEPS))
    elif cmd == "approve" and len(a) == 4 and a[1] in STEPS + NOTICES + RETURNS:'''),
('''             compose({"email": "person@their-company.example", "step": st, "subject": r[1], "body": r[2], "confirm_token": "CONFIRM-TOKEN", "unsub_token": "UNSUBSCRIBE-TOKEN"}, s))''',
 '''             compose({"email": "person@their-company.example", "step": st, "subject": r[1], "body": r[2] + ("\\n\\nPick up where you left off:\\n%s/return/ONE-USE-LINK" % APP if st in RETURNS else ""), "confirm_token": "CONFIRM-TOKEN", "unsub_token": "UNSUBSCRIBE-TOKEN"}, s))'''),
]
for old, new in EDITS:
    if s.count(old) != 1:
        sys.exit("ABORT, nothing written: an anchor matched %d times: %s" % (s.count(old), old[:80]))
    s = s.replace(old, new)
shutil.copy(P, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/signup.py.before-returns")
P.write_text(s); print("patched signup.py")
