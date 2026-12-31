#!/usr/bin/env python3
"""signup.py -- the people who gave us their details, and the early-access emails.

    python3 tools/signup.py counts                    people by state, the switches, and what is not ready
    python3 tools/signup.py import [--confirm]        bring the early-access list across from the homepage's store, marked before_terms
    python3 tools/signup.py draft [STEP] [--confirm]  write the emails (DeepSeek, behind the fact gate); kept as unapproved drafts
    python3 tools/signup.py show [STEP]               the newest draft of each email, as a person would receive it
    python3 tools/signup.py approve STEP VERSION WHO  record Adrian's approval of one version. Run on his word only.
    python3 tools/signup.py set KEY=VALUE ...         change a setting (never a switch: see `switch`)
    python3 tools/signup.py switch NAME on|off        early_access_sequence, signup_open, signup_paid_open. On Adrian's go only.

job kind  system.signup   every ten minutes: sends whatever signup_due() says is due. With the switch off that is nothing.

Rules this file keeps:
  * Who may be sent what is decided in one place, the database function signup_due, and asked again for the one
    person at the moment of sending.
  * Nothing is sent unless the switch is on, the terms are published, a reply address is set and that email's
    newest approved version exists. A draft is never sent.
  * An unsubscribed or bounced address is never sent to. Bounces and spam reports are read back from the mail service.
  * An address ending .test or .example is never handed to the mail service at all.
  * Every email carries the unsubscribe link, the one-click unsubscribe headers and the company footer. They are
    added here, not by the model that wrote the body.
"""
import json, re, sys, pathlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import db

APP = "https://app.verocontext.com"
FOOTER = ("VeroContext is a product of Galena Hall Consulting Ltd, company number NI637079.\n"
          "Registered office: c/o Hill Vellacott, Chamber of Commerce House, 22 Great Victoria Street, Belfast BT2 7BA.")
STEPS = ("confirm", "problem", "offer")
SWITCHES = ("early_access_sequence", "signup_open", "signup_paid_open", "free_emails", "checkout_return_emails")
NEVER = re.compile(r"\.(test|example|invalid|localhost)$|@example\.(com|org|net)$")
MAX_RUN = 50                                                   # emails in one run of the job


# ---------------------------------------------------------------- composing and sending
def compose(row, settings):
    """One email, ready for the mail service. row is a line of signup_due()."""
    unsub, confirm = "%s/unsubscribe/%s" % (APP, row["unsub_token"]), "%s/confirm/%s" % (APP, row["confirm_token"])
    body = row["body"].strip()
    if row["step"] == "confirm":
        body += "\n\nConfirm your address:\n%s\n\nIf you did not ask for this, do nothing and you will hear no more." % confirm
    text = "%s\n\n--\n%s\n\nUnsubscribe in one click: %s\n" % (body, FOOTER, unsub)
    return {"personalizations": [{"to": [{"email": row["email"]}]}],
            "from": {"email": settings["from_email"], "name": settings["from_name"]}, "reply_to": {"email": settings["reply_to"]},
            "subject": row["subject"], "content": [{"type": "text/plain", "value": text}],
            "headers": {"List-Unsubscribe": "<%s>" % unsub, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"},
            "tracking_settings": {"click_tracking": {"enable": False, "enable_text": False}, "open_tracking": {"enable": False}, "subscription_tracking": {"enable": False}}}


def compose_notice(email, subject, body, settings):
    """One of the free check's two notices. A service message: it has no unsubscribe link because it is not
    marketing, it is sent at most twice, and it says why the person is getting it."""
    text = "%s\n\nSee your results:\n%s/\n\nYou are getting this because you asked for a free check of your website. There are at most three of these emails.\n\n--\n%s\n" % (body.strip(), APP, FOOTER)
    return {"personalizations": [{"to": [{"email": email}]}],
            "from": {"email": settings["from_email"], "name": settings["from_name"]}, "reply_to": {"email": settings["reply_to"]},
            "subject": subject, "content": [{"type": "text/plain", "value": text}],
            "tracking_settings": {"click_tracking": {"enable": False, "enable_text": False}, "open_tracking": {"enable": False}, "subscription_tracking": {"enable": False}}}


def notify(c, tenant_id, which, send=None):
    """Send one of the free check's two notices, if everything it needs is in place. Returns what happened, in
    words. Never raises: a notice that cannot be sent must not fail the check."""
    try:
        step = {"first": "results_first", "done": "results_done", "late": "results_late"}[which]
        s = settings(c)
        who = c.execute("select free_check_people(%s)", (tenant_id,)).fetchone()[0] or {}
        if not s.get("free_emails"):
            return "no email: the free check's emails are switched off"
        if who.get("test") or not who.get("email"):
            return "no email: a test check has nobody to write to"
        if (who.get("notified") or {}).get(which):
            return "no email: already sent"
        if NEVER.search(who["email"]):
            return "no email: a test address is never handed to the mail service"
        if not (s.get("from_email") and s.get("reply_to")):
            return "no email: no sending or reply address is set"
        cp = c.execute("select subject, body from email_copy where step=%s and approved_at is not null order by version desc limit 1", (step,)).fetchone()
        if not cp:
            return "no email: the wording for it has not been approved"
        if c.execute("select 1 from signup_person where lower(email)=lower(%s) and bounced_at is not null", (who["email"],)).fetchone():
            return "no email: this address bounced before"
        if send is None:
            import mail
            send = mail.send
        r = send(compose_notice(who["email"], cp[0], cp[1], s))
        if getattr(r, "status_code", 500) >= 300:
            return "the email was refused by the mail service (%s)" % getattr(r, "status_code", "?")
        c.execute("update free_check set notified = notified || jsonb_build_object(%s::text, now()) where tenant_id=%s", (which, tenant_id))
        return "email sent"
    except Exception as e:
        return "no email: %s" % type(e).__name__


def settings(c):
    r = c.execute("select row_to_json(s) from signup_settings s").fetchone()[0]
    return r


DUE = ("person_id", "email", "step", "version", "subject", "body", "confirm_token", "unsub_token")


def due(c, person=None):
    return [dict(zip(DUE, r)) for r in c.execute("select * from signup_due(%s)", (person,)).fetchall()]


def suppressed(get=None):
    """Addresses the mail service will no longer deliver to: bounces, blocks' hard failures and spam reports."""
    import mail, requests
    out = []
    for path in ("/suppression/bounces", "/suppression/spam_reports", "/suppression/invalid_emails"):
        r = (get or requests.get)(mail.SG_BASE + path, headers=mail.headers(), params={"limit": 500}, timeout=30)
        if r.status_code == 200:
            out += [x.get("email", "") for x in r.json() if x.get("email")]
    return out


done = lambda c: c.commit()                                    # a test stands in for this, so nothing it sets is ever kept


def run(c, send=None, bounces=None):
    """Send what is due. Returns (sent, notes). send and bounces can be stood in for by a test."""
    s, notes, n = settings(c), [], 0
    if not s["early_access_sequence"]:
        return 0, ["the sequence is switched off: nothing sent"]
    try:
        gone = bounces() if bounces else suppressed()
        if gone:
            b = c.execute("select signup_bounced(%s)", (gone,)).fetchone()[0]; done(c)
            if b:
                notes.append("%d address%s marked as bounced" % (b, "" if b == 1 else "es"))
    except Exception as e:
        return 0, ["the mail service's bounce list could not be read (%s), so nothing was sent" % type(e).__name__]
    if send is None:
        import mail
        send = mail.send
    for row in due(c)[:MAX_RUN]:
        again = due(c, row["person_id"])                       # asked again, for this one person, at the moment of sending
        row = next((x for x in again if x["step"] == row["step"]), None)
        if not row:
            continue
        if NEVER.search(row["email"]):
            c.execute("select signup_sent(%s,%s,%s,'refused',%s)", (row["person_id"], row["step"], row["version"], "a test address is never handed to the mail service")); done(c)
            continue
        try:
            r = send(compose(row, s))
            ok = r.status_code in (200, 202)
            c.execute("select signup_sent(%s,%s,%s,%s,%s)", (row["person_id"], row["step"], row["version"], "sent" if ok else "failed", "" if ok else "HTTP %s" % r.status_code))
            n += ok
        except Exception as e:
            c.execute("select signup_sent(%s,%s,%s,'failed',%s)", (row["person_id"], row["step"], row["version"], type(e).__name__))
        done(c)
    return n, notes


def job(ctx):
    n, notes = run(ctx.c)
    return n, ("%d sent" % n) + ("; " + "; ".join(notes) if notes else ""), []


# ---------------------------------------------------------------- the copy
# What the emails may say. Each line is something this repository already records as true: the spec, the billing
# brief, the sign-up brief and the invented demo company. The writer may use nothing else, and the gate drops any
# sentence that does not cite one of these or that carries a figure they do not.
FACTS = [
 "VeroContext reads what a company has published and draws out the facts it states, each kept with the passage it came from.",
 "VeroContext shows where a company's own documents disagree with each other.",
 "VeroContext finds outside websites that describe the company's products and shows where they differ from the company's own documents.",
 "A person at the company confirms which figure is right, and nothing is treated as verified until they do.",
 "VeroContext finds the forums where the problems a company's customers have are discussed, and follows those conversations.",
 "VeroContext puts a fixed set of questions to AI assistants again and again and scores each answer against the company's facts.",
 "The assistants VeroContext asks include ChatGPT, Gemini, Perplexity and Google's AI Mode.",
 "VeroContext builds pages from the confirmed facts for the company to put on its own website. The company publishes them. VeroContext hosts and publishes nothing.",
 "VeroContext never posts on a forum. A named person at the company decides what is said.",
 "AI assistants answer buyers' questions from what is published about a company, on its own website and on other websites.",
 "VeroContext cannot promise that an AI assistant's answers will change. It shows whether they did.",
 "The first plan costs 197 US dollars a month for one company.",
 "A subscription can be cancelled at any time and runs to the end of the month already paid for.",
 "VeroContext is not open for sign-up yet.",
 "When sign-up opens there will be a free check: VeroContext reads a company's public website once and shows a sample of what it found.",
 "We will write to you when sign-up opens.",
 "You asked to hear about VeroContext by entering your email address on verocontext.com.",
 "After you confirm your address you will get two more emails over the next week, one about the problem VeroContext addresses and one about the product.",
 "Every email from VeroContext has an unsubscribe link.",
 "Merrowbrook Water is an invented company, made up by VeroContext as an example. It is not a real business.",
 "In the invented example, Merrowbrook Water's brochure for its RO5 water filter says the membrane lasts 24 months, and its own manual for the same product says 36 months.",
 "In the invented example, Merrowbrook Water's brochure says its H10 filter cartridge treats 100,000 gallons, and its owner's manual says 80,000 gallons.",
 "In the invented example, a retailer's website gives the flow of the Merrowbrook H15 filter as 20 gallons a minute, where the company's own documents say 15.",
 "A buyer who asks an AI assistant how long the membrane lasts could be told either figure, and the company would not know which.",
 "VeroContext is made by Galena Hall Consulting Ltd.",
]
BRIEF = {
 "confirm": "The first email, sent at once. Purpose: confirm the address. Say what VeroContext is in three short sentences, then what happens next. Do NOT write the confirm link or mention a button: the link is added after your text under the words 'Confirm your address:'. End on a sentence that leads into it. Under 110 words.",
 "problem": "The second email, three days later. Purpose: the problem. AI assistants answer buyers from what is published about a company; a company's own documents often disagree with each other and with other sites. Use the Merrowbrook Water example and say plainly, before giving it, that Merrowbrook Water is an invented example. Do not describe the product's features here beyond one closing sentence. 120 to 180 words.",
 "offer": "The third email, a week after the first. Purpose: the product and the offer. What the product does, in a few plain sentences; the price of the first plan; the free check. Sign-up is not open yet: say we will write when it opens. Include the sentence that we cannot promise an assistant's answers will change. 130 to 190 words.",
}
NOTICES = ("results_first", "results_done", "results_late")                    # the free check's two emails. Service messages: sent because the person asked for the check
NOTICE_FACTS = [
 "You asked VeroContext for a free check of your company's website.",
 "The free check reads your public website once.",
 "The first results of your free check are ready to look at.",
 "The first results are the facts we found on your website, and the places where two of your own pages disagree.",
 "We are still looking for forum conversations in your field and for other websites that describe what you sell.",
 "We will send one more email when the rest is ready.",
 "Your free check is finished.",
 "The results show how many facts, outside sources, contradictions, forum conversations and pain points we found, and the best three of each in full.",
 "The rest of the results stay hidden unless you subscribe.",
 "Nobody at your company has confirmed any of the facts. Some are marked as checked against the page they came from, and some are not yet checked.",
 "The results of a free check are kept for 60 days and then deleted, unless you subscribe.",
 "If you subscribe, the free check becomes your account and nothing is read a second time.",
 "You sign in with the link below. There is no password.",
 "VeroContext cannot promise that an AI assistant's answers will change. It shows whether they did.",
]
BRIEF["results_first"] = "A short notice, sent when the first results of the person's free check are ready. Three or four sentences. Say the first results are ready and what they are, that the rest is still being worked on, and that one more email will follow. Do NOT write a link: it is added after your text under the words 'See your results:'."
BRIEF["results_done"] = "A short notice, sent when the person's free check is finished. Four or five sentences. Say it is finished, what the results show, that nobody at their company has confirmed the facts, how long the results are kept, and what subscribing changes. Do NOT write a link or a price: the link is added after your text under the words 'See your results:'."

SYSTEM = """You write one plain-text email for VeroContext, a software product, to a person who asked to hear about it.

Reply with a JSON object and nothing else: {"subject": "...", "paragraphs": ["...", "..."]}

Rules, all of them hard:
- Use ONLY the numbered FACTS. Every sentence in every paragraph ends with the number of the fact it rests on, in
  square brackets, like this [4]. A sentence with no number is deleted. A sentence may cite two facts [3] [7].
- Any figure you write must appear in the fact you cite, exactly.
- Plain UK English at the reading age of a 12 year old. Short sentences. Active voice. Write "we" for VeroContext and "you" for the reader.
- No greeting line with a name, no sign-off name, no exclamation marks, no questions used as hooks, no em-dashes, no bullet lists.
- Never promise or imply a ranking, a citation, traffic, sales or revenue. No praise words: leading, powerful, seamless, innovative, unlock, transform, effortless.
- No link, no address and no unsubscribe wording: those are added after your text.
- The subject is under 60 characters, sentence case, no number in square brackets, and states what the email is.
"""


LATE_FACTS = [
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
    txt, cost = (llm or (lambda p, sy: providers.write(p, system=sy, max_tokens=300)))("FACTS\n" + "\n".join("[%d] %s" % f for f in facts), LINE_SYSTEM)
    g = cx.gate_text(str(cx.parse(txt).get("sentence") or ""), facts)
    if not g or "\u2014" in g[0] or "!" in g[0] or "button" not in g[0].lower():
        raise RuntimeError("the writer returned no sentence that passes the fact gate")
    cur = c.execute("select version, accept_label, news_label from consent_wording where form='signup' and current").fetchone()
    v = "su-%d" % (max(int(r[0].split("-")[1]) for r in c.execute("select version from consent_wording where form='signup'").fetchall()) + 1)
    c.execute("insert into consent_wording (version, form, current, accept_label, news_label, read_line) values (%s, 'signup', false, %s, %s, %s)", (v, cur[1], cur[2], g[0]))
    c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (null, 'signup.draft', 'deepseek', 'the acceptance line', 1, %s)", (round(float(cost or 0), 5),)); c.commit()
    print("%s drafted, NOT current (the form still shows %s):\n   %s" % (v, cur[0], g[0]))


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
        m = compose(dict(row, body=row["body"].strip() + "\n\nPick up where you left off:\n%s/return/%s" % (APP, token), confirm_token=""), s)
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
    facts = [(i, f) for i, f in enumerate(LATE_FACTS if step == "results_late" else NOTICE_FACTS if step in NOTICES else return_facts(s or settings(db.connect())) if step in RETURNS else FACTS)]
    prompt = "FACTS\n" + "\n".join("[%d] %s" % (i, f) for i, f in facts) + "\n\nTHE EMAIL TO WRITE\n" + BRIEF[step]
    if llm is None:
        import providers
        txt, cost = providers.write(prompt, system=SYSTEM, max_tokens=1500)
    else:
        txt, cost = llm(prompt, SYSTEM)
    d = cx.parse(txt); notes, paras = [], []
    for p in d.get("paragraphs") or []:
        asked = len(cx.sentences(p)) if isinstance(p, str) else 0
        g = cx.gate_text(p, facts)
        if g:
            paras.append(g[0])
        if not g or (asked and len(re.findall(r"[.?)](?:\s|$)", g[0])) < asked):
            notes.append("a sentence the gate refused was dropped from: %s" % " ".join(str(p).split())[:90])
    subject = cx.body_of(str(d.get("subject") or "")).strip()[:80]
    if not subject or not paras:
        raise RuntimeError("the writer returned nothing usable for %s" % step)
    body = "\n\n".join(paras)
    if "\u2014" in body or "!" in body:
        raise RuntimeError("the draft for %s breaks the style rules" % step)
    return subject, body, notes, cost


def draft(c, steps, confirm):
    if not confirm:
        print("would write %d email%s with DeepSeek, about 1 cent in all. Add --confirm." % (len(steps), "" if len(steps) == 1 else "s")); return
    for st in steps:
        subject, body, notes, cost = write_one(st)
        v = c.execute("select coalesce(max(version), 0) + 1 from email_copy where step=%s", (st,)).fetchone()[0]
        c.execute("insert into email_copy (step, version, subject, body, facts) values (%s,%s,%s,%s,%s)", (st, v, subject, body, json.dumps(LATE_FACTS if st == "results_late" else NOTICE_FACTS if st in NOTICES else return_facts(settings(c)) if st in RETURNS else FACTS)))
        c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (null, 'signup.draft', 'deepseek', %s, 1, %s)", ("email copy: " + st, round(float(cost or 0), 5)))
        c.commit()
        print("%s: version %d drafted, not approved ($%.4f)%s" % (st, v, cost, "".join("\n   note: " + n for n in notes)))


def show(c, steps):
    s = settings(c)
    s = dict(s, from_email=s["from_email"] or "(no sending address set)", reply_to=s["reply_to"] or "(no reply address set)")
    for st in steps:
        r = c.execute("select version, subject, body, approved_at, approved_by from email_copy where step=%s order by version desc limit 1", (st,)).fetchone()
        if not r:
            print("== %s: not drafted\n" % st); continue
        m = (compose_notice("person@their-company.example", r[1], r[2], s) if st in NOTICES else
             compose({"email": "person@their-company.example", "step": st, "subject": r[1], "body": r[2] + ("\n\nPick up where you left off:\n%s/return/ONE-USE-LINK" % APP if st in RETURNS else ""), "confirm_token": "CONFIRM-TOKEN", "unsub_token": "UNSUBSCRIBE-TOKEN"}, s))
        print("== %s, version %d, %s" % (st, r[0], ("approved by %s on %s" % (r[4], r[3].date())) if r[3] else "NOT APPROVED"))
        print("From: %s <%s>   Reply-To: %s\nSubject: %s\n\n%s" % (m["from"]["name"], m["from"]["email"], m["reply_to"]["email"], m["subject"], m["content"][0]["value"]))


# ---------------------------------------------------------------- the list that was there before
def bring_across(c, confirm):
    """The homepage kept addresses in a key-value store the job runner cannot read. Copy them here, marked
    before_terms: they accepted nothing and are sent nothing. Nothing is removed from the old store."""
    import requests
    sys.path.insert(0, str(HERE.parent / "site"))
    import deploy as site
    cf, h, acct, zid, _ = site.ctx()
    nid = site.namespace(cf, h, acct, False)
    if not nid:
        print("no early-access store found"); return
    keys = [k["name"] for k in (requests.get(f"{cf.API}/accounts/{acct}/storage/kv/namespaces/{nid}/keys", headers=h, params={"prefix": "ea:", "limit": 1000}, timeout=60).json().get("result") or [])]
    have = {r[0] for r in c.execute("select email from signup_person").fetchall()}
    new = [k for k in keys if k[3:].lower() not in have]
    print("on the old list: %d. Already here: %d. To bring across: %d." % (len(keys), len(keys) - len(new), len(new)))
    if not confirm or not new:
        if new:
            print("Add --confirm to copy them. No address is printed.")
        return
    for k in new:
        v = requests.get(f"{cf.API}/accounts/{acct}/storage/kv/namespaces/{nid}/values/{requests.utils.quote(k, safe='')}", headers=h, timeout=60)
        try:
            at = json.loads(v.text).get("at")
        except ValueError:
            at = None
        c.execute("insert into signup_person (email, source, before_terms, created_at) values (%s, 'early_access', true, coalesce(%s::timestamptz, now())) on conflict (email) do nothing", (k[3:].lower(), at))
    c.commit(); print("copied %d, each marked before_terms" % len(new))


def counts(c):
    s = settings(c)
    p = c.execute("""select count(*), count(*) filter (where before_terms), count(*) filter (where accepted_at is not null), count(*) filter (where confirmed_at is not null),
                            count(*) filter (where unsubscribed_at is not null), count(*) filter (where bounced_at is not null) from signup_person""").fetchone()
    print("people: %d recorded, %d from before the terms, %d accepted, %d confirmed, %d unsubscribed, %d bounced" % p)
    print("sent:", dict(c.execute("select step, count(*) from signup_send where state='sent' group by step").fetchall()) or "nothing")
    print("switches:", {k: ("ON" if s[k] else "off") for k in SWITCHES})
    miss = [w for w, ok in (("published terms and privacy policy", s["terms_version"] and s["privacy_version"]), ("a sending address", s["from_email"]), ("a reply address that is read", s["reply_to"])) if not ok]
    miss += ["an approved '%s' email" % st for st in STEPS if not c.execute("select 1 from email_copy where step=%s and approved_at is not null", (st,)).fetchone()]
    print("not ready:", "; ".join(miss) if miss else "nothing")


def main():
    a = sys.argv[1:]; cmd = a[0] if a else ""; c = db.connect()
    if cmd == "counts":
        counts(c)
    elif cmd == "import":
        bring_across(c, "--confirm" in a)
    elif cmd == "draft":
        st = [x for x in a[1:] if x in STEPS + NOTICES + RETURNS] or list(STEPS); draft(c, st, "--confirm" in a)
    elif cmd == "line":
        write_line(c, "--confirm" in a)
    elif cmd == "returns":
        n, notes = run_returns(c)
        if n or (notes and "switched off" not in notes[0]):
            print("%d sent%s" % (n, "; " + "; ".join(notes) if notes else ""))
    elif cmd == "show":
        show(c, [x for x in a[1:] if x in STEPS + NOTICES + RETURNS] or list(STEPS))
    elif cmd == "approve" and len(a) == 4 and a[1] in STEPS + NOTICES + RETURNS:
        n = c.execute("update email_copy set approved_at=now(), approved_by=%s where step=%s and version=%s and approved_at is null returning 1", (a[3], a[1], int(a[2]))).fetchall()
        c.commit(); print("approved" if n else "no such unapproved version")
    elif cmd == "set" and len(a) > 1:
        allowed = {r[0] for r in c.execute("select column_name from information_schema.columns where table_name='signup_settings'").fetchall()} - set(SWITCHES) - {"id"}
        for kv in a[1:]:
            k, _, v = kv.partition("=")
            if k not in allowed:
                sys.exit("not a setting: %s (a switch is changed with `switch`)" % k)
            if k == "test_addresses":
                c.execute("update signup_settings set test_addresses = %s", ([x.strip().lower() for x in v.split(",") if x.strip()],))
            else:
                c.execute("update signup_settings set %s = %%s" % k, (v or None,))
        c.commit(); print("saved")
    elif cmd == "switch" and len(a) == 3 and a[1] in SWITCHES and a[2] in ("on", "off"):
        c.execute("update signup_settings set %s = %%s" % a[1], (a[2] == "on",)); c.commit()
        print("%s is now %s" % (a[1], a[2].upper() if a[2] == "on" else "off"))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
