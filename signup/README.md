# Sign-up: early access, the sign-up page and the free check

A build brief, written 30 December 2026 from Adrian's decisions in the marketing session. It sits beside
`billing/README.md` and depends on it for limits and for the subscribe step. Nothing here is built.

Three pieces, in the order they go live:

1. **Early access, improved.** The form on verocontext.com takes an acceptance of terms and starts a short email
   sequence that explains what we do.
2. **A public sign-up page.** It offers two ways in: the free check, and the full paid plan. Built and tested, not
   wired up. No link leads to it and its submit routes are switched off.
3. **The free check.** What a company gets when sign-up opens: one capped run over its own website, the first three
   results of each kind shown, the rest hidden behind a subscribe button.

## What is decided

| Subject | Decision |
|---|---|
| What a person gives | Name, company name, company website, work email. No mobile number in this build |
| Text messages | Not in this build. May be added later to help conversion |
| Terms | The person accepts the terms and the privacy policy to sign up. Marketing email is invited with its own unticked box, never a condition |
| What the free check reads | The company's public website only. No YouTube, no Drive or other storage, no uploads |
| What it never runs | AI answer tracking, and every step that writes content (context layer, page drafts, plans) |
| What it shows | Counts of everything found. The first three results of each kind in full. The rest hidden, with a "Subscribe now to see more" button |
| Forum searches | Capped |
| Notices | By email. An indicator in the app says we are working and to come back later |
| Public sign-up | Off until Adrian's go. The page is built first and left unwired |
| Two ways in | The sign-up page offers the free check and the full paid plan side by side |
| Email and website domains | Must match for a free check. Irrelevant for a paid sign-up, where the customer covers the cost |
| Early access | Stays open. It gains terms acceptance and a sequence of two or three emails |

## The gate

Everything in this brief is public-facing or sends email to real people. Build it, test it on test accounts and
preview it. **Do not deploy a change to verocontext.com, switch on a sending step, or open sign-up without Adrian's
go for that step.** Each has its own switch, and each switch ships off.

Two things must exist before any of it goes live, and neither is ready:

- **Published terms and privacy policy.** The draft is at https://claude.ai/artifact/MjFGBhtk38hMA9VoRxPto6 and
  waits on a solicitor. A person cannot accept terms that are not published.
- **A contact address** that is read, for replies and for unsubscribe problems.

## 1. Early access

### As it is

`site/worker.js` takes a POST to `/early-access`, checks the address, and stores the address and the time in the
Cloudflare key-value list `LIST`. A hidden field catches bots. Nothing is sent to the person and nothing else happens.

### What to build

**One record of people who gave us their details.** Early access and the sign-up page both need it, and the job
runner on the server must be able to read it, which it cannot do with the key-value list today. Put it in the
database as a table no browser can read, written only by a worker route holding the secret key, in the way
`/api/invite` does. Each row holds: email, name and company where given, where it came from (early access or
sign-up), the time, the version of the terms and of the consent wording shown, which boxes were ticked, whether the
address is confirmed, and whether it is unsubscribed. Bring the existing addresses across marked as
`before_terms`. They accepted nothing and are sent nothing unless Adrian decides otherwise (see decisions).

**The form.** Email, and beneath it:

- A required box: the person accepts the terms and privacy policy, each linked.
- A plain line saying what they will receive: a few emails about how VeroContext works and news of when it opens,
  with an unsubscribe link in each.

Submitting records the acceptance with its wording version. Keep the hidden bot field. Add a limit on submissions
from one address and one network address.

**Confirming the address.** The first email carries a confirm link. Only confirmed addresses get the later emails.
This stops one person signing up another, and protects the sending domain.

**The sequence.** Three emails, sent by the job runner through the existing mail service (`tools/mail.py`,
SendGrid, already in `balances.SERVICES`):

| When | Purpose | What it may say |
|---|---|---|
| At once | Confirm the address | What VeroContext is in three lines, what happens next, the confirm link |
| Day 3, if confirmed | The problem | AI assistants answer buyers from what is published about a company. A company's own documents often disagree with each other and with other sites. One worked example from the demo company (`fixture/demo`, Merrowbrook Water), labelled as an invented example |
| Day 7, if confirmed | The product and the offer | What the product does, the price of the first plan, and the free check. Before sign-up opens it says we will write when it does. After, it links to the sign-up page |

Rules for the copy:

- Written through the usual route: DeepSeek behind the fact gate, to `site/STYLE.md` and Skill 11. The table above
  is the brief for each email, not its text.
- No invented figure, no named real customer, no promise of a ranking, a citation, traffic or revenue.
- Every email carries an unsubscribe link that works in one click, the standard unsubscribe header, and a footer
  with the company name, number and registered office (Galena Hall Consulting Ltd, NI637079, c/o Hill Vellacott,
  Chamber of Commerce House, 22 Great Victoria Street, Belfast BT2 7BA).
- An unsubscribed or bounced address is never sent to again, by any step.
- Each email is shown to Adrian and approved before the sequence is switched on. A later change to an email needs
  the same approval.

**Switches.** `early_access_sequence` (off): while off, the form records people and sends nothing. The System page
shows the count of people by state: recorded, confirmed, each email sent, unsubscribed, bounced.

## 2. The sign-up page

A page at a public address, for example `verocontext.com/start`. Built in the homepage's style.

- **Two choices, side by side:** "Try it free" and "Subscribe". Each says plainly what the person gets: the free
  check as section 3 describes it, and the first plan as `billing/README.md` describes it, with its price. One
  form serves both, and the choice decides what happens on submitting.
- **Fields:** name, company name, company website, email.
- **Boxes:** required acceptance of the terms and privacy policy; an unticked, optional box for product news by
  email. No box is pre-ticked.
- **Checks for both, in the browser and again on the server:** the website answers; the hidden bot field is empty.
- **One check for the free choice only:** the email's domain matches the website's domain. A person who fails it
  is told why and offered the paid choice or a note to us.
- **No domain check for the paid choice.** An agency, a consultant or a person with a personal address can
  subscribe for any company. They are paying, so the misuse the check guards against does not arise.
- **Not wired up:** no link from the homepage or anywhere else, marked not to be indexed, and both submit routes
  refuse while their switches are off: `signup_open` for the free check and `signup_paid_open` for the paid plan.
  The two can be opened separately. With both off the page tells a visitor that sign-up is not open yet and
  offers early access.
- **Testing while closed:** the operator can open sign-up for named test addresses only, so the whole path can be
  run end to end on `vc-test` and the fixture trades without opening it to anyone else.

**The free choice.** A submission makes the record in section 1, sends a sign-in link, and after the person signs
in creates the company and starts the free check.

**The paid choice.** A submission makes the record in section 1 and goes straight to Stripe Checkout for the first
plan (`billing/README.md` section 3), carrying the record's id. Nothing is created and nothing is spent until
Stripe says the payment succeeded. Then the company is created, the person is made its admin and sent a sign-in
link, and the full set-up runs under the paid plan's limits. A person who leaves Checkout without paying stays as
a record only, and may be offered the free check if their email matches the website.

This changes one assumption in the billing brief, which has a company existing before it subscribes. Here the
payment comes first and the company is made from it. The webhook step must handle a completed Checkout that names
a sign-up record and no company yet, once and only once.

## 3. The free check

### What the person sees

1. They sign in from the emailed link and land on a page saying we are reading their website, with each stage
   listed and marked as waiting, working or done. It says to come back later and that we will email.
2. An email when the first results are ready, and one when everything is done. Two emails, not one per stage.
   The stages update live in the app for anyone watching.
3. Results, each with its true count and the best three shown in full:
   - facts found, split into checked against their source and not yet checked
   - outside sources found
   - contradictions inside their own material
   - contradictions between their material and other sites
   - forum conversations in their field
   - pain points
4. Below the three, the remaining rows are blurred with a "Subscribe now to see more" button over them. Sections
   for AI answer tracking and for written content show what a subscriber gets, with the same button.
5. The button goes to the subscription page, which is the Checkout step in `billing/README.md` section 3.

### Rules for the build

- **Hidden rows never reach the browser.** The server sends the count and three rows. The blur is drawn over
  placeholder rows. Nothing a subscriber pays for may be readable in the page source or a network response.
- **The best three, not the first three.** Order contradictions by how much they matter (a price, a dimension or a
  safety figure before a wording difference), forum conversations by relevance. If a kind has three or fewer rows,
  show them all and say so.
- **"Verified" keeps its meaning.** In the app a fact is confirmed by a person at the company. In a free check
  nobody has confirmed anything. Use "checked against its source" and "not yet checked", and do not show a
  confirmed count.
- **No person accepts the set-up proposals.** `onboard.profile`, `onboard.pain_points`, `onboard.searches` and
  `onboard.places` produce proposals that a person accepts today. A free check has to run through without that.
  Use the proposals as they stand, marked as not reviewed, and let the person review them after subscribing.
- **Any trade.** Nothing may assume a trade. Test on the hand-dryer and consultancy fixtures.
- **It is a set of limits, not a new kind of account.** Use the entitlements record from `billing/README.md`
  section 6, with a plan called `free_check`, billed to nobody.

### Limits of a free check

Numbers in square brackets are proposals. Build them as settings.

| Limit | Value |
|---|---|
| Pages read from the website | [50] |
| Uploads, YouTube, connected storage | None |
| AI answer tracking | None |
| Content writing steps | None |
| Forum search | One pass, capped at [10] searches, no weekly repeat |
| Rows shown of each kind | 3 |
| Refresh | None. It runs once |
| Direct cost | Stops at [$10] |
| Checks per company website | One |
| Checks started per day, all companies | [10] |
| Kept for | [60] days after the check if the company does not subscribe, then deleted |

**The cost stop is a real stop here.** A paying company is never stopped by its cost ceiling. A free check is: at
the limit it finishes the stage in hand, shows what it has, and tells the operator. The existing daily cap still
applies on top.

**Guarding against misuse.** The email must be confirmed, by the sign-in link, before anything is spent. The
email's domain must match the website's, so nobody runs a check on a competitor at our cost. The operator can allow
an exception by hand. One check per website. The daily limit queues the rest and tells the person when theirs will
start.

### When they subscribe

The free check becomes the account. Nothing is read twice. The limits change to the paid plan's, the hidden rows
appear, and the stages that were held back (answer tracking, content, the full forum tracker, the rest of the
website) are queued. The set-up proposals are offered for review.

### For the operator

- The System page lists free checks: company, state, cost so far against the stop, and whether the person has
  come back to look.
- The operator is told when a check completes, with the counts, so Adrian can follow up in person.
- A Help entry in `HELP` for every new page, as the standing rule requires.

## Cost

Not measured. The estimate is 5 to 10 US dollars a check, with low confidence.

- Lisclare's spend log holds 41.56 dollars. Answer tracking is about 24 of it. Content, planning and judging are
  about 9.50. Neither runs in a free check. What is left is about 8: forum tracker 5.60, fact steps 1.80, set-up
  0.50.
- The first full reading of Lisclare's website is not in that log, which begins on 27 December. It is the largest
  stage of a free check and its cost is unknown.

**Measure before opening.** Run one capped free check on a test company, record the cost by stage, and report it
against the 10 dollar stop. Set the page and search limits from that.

## Consent and the law, as it stands

From memory, for the solicitor to confirm. Text messages are left out of this build, so their rules are not covered.

- An email that tells a person their results are ready is a service message and needs no marketing consent.
- Marketing email in the UK and EU: an unticked box, ticked by the person, is the safe form in every country.
  The early-access form is different in kind: the emails are what the person asks for by submitting, and the form
  says so beside the button.
- United States: marketing email needs a working unsubscribe and a postal address.
- California: its privacy law probably does not reach a company of our size. A notice at collection costs nothing
  and the privacy policy can carry it.
- Keep, for each person, the wording they saw, its version, the time and what they ticked.

## What the terms draft needs

For the marketing session to add to the draft, then the solicitor:

- A clause for the free check: what it reads, that it runs once, what is shown, how long it is kept, and that we
  may end it.
- The email sequence and product news in the privacy policy's table of what we hold and why.
- A retention period for people on the early-access list who never sign up.

## Tests

In the self-test group, on test accounts only:

- A submission without the acceptance box is refused. One with it records the wording version.
- An unconfirmed address gets the first email only. An unsubscribed address gets nothing, from any step.
- With `early_access_sequence` off, nothing is sent. With `signup_open` off, the submit route refuses.
- An email whose domain differs from the website's is refused for the free check and accepted for the paid plan.
- A paid sign-up creates no company and spends nothing before the payment succeeds, and creates exactly one
  company when the same payment event arrives twice.
- An abandoned Checkout leaves a record and no company.
- A second check for the same website is refused.
- A free check starts no answer tracking job and no content job, and reads no more than the page limit.
- A free check that reaches its cost stop stops, and a paying company at its ceiling does not.
- A response for a free check contains three rows of each kind and no more, whatever the count.
- After subscribing, the hidden rows appear and no page is read a second time.

## For Adrian to decide

1. The numbers in square brackets: 50 pages, 10 forum searches, the 10 dollar stop, 10 checks a day, 60 days kept.
2. Whether people already on the early-access list get the sequence. They accepted no terms. The cautious course
   is one email asking them to confirm, and nothing more if they do not.
3. The address replies go to.
4. Go for each step, separately: the new early-access form on the live site, the sequence, opening the free
   check, and opening paid sign-up.

## Building order

1. The record of people, the early-access form with acceptance, and the sequence with sending switched off. The
   three emails drafted and shown to Adrian.
2. The sign-up page with both choices, unwired, open to named test addresses only. The paid choice can be shown
   but needs step 3 of the billing brief (Checkout and the webhook, in the sandbox) before it can be run.
3. The `free_check` limits in the job runner, run on a test company and measured against the 10 dollar stop.
4. The results pages with three rows and the hidden rest, and the subscribe button. This step needs the
   subscription page from `billing/README.md`.

## Three additions (31 December 2026): a first finding, visible failure, the return link

All three are built and all three are off: `signup_open`, `signup_paid_open`, `free_emails` and
`checkout_return_emails` are false, no email wording is approved, and no Turnstile key is set, so no quick read can
start from the form.

### 1. A first finding inside a minute

- **What it is.** `tools/quick.py` reads the home page and the pages it links to most plainly (up to
  `quick_pages`, 8) and shows up to three things the site states, each with the page it came from, and the first
  place two of those pages disagree, if there is one.
- **What makes a finding true.** A fact is a sentence copied from the page. It is kept only if those words are on
  that page, and only if a second, separate look agrees it is a real statement. A contradiction is kept only if both
  sentences are on two different pages and the second look agrees they are about the same thing and disagree. With
  none, the page says none was found in the pages read and what the full check adds. With nothing worth showing, it
  says so. Wording is "checked against its source", never "verified".
- **Which facts.** A product or service with a figure first. The company's age, address or history only if nothing
  else was found.
- **When it starts.** On the press of the button. The route (`app/signup.js`) calls `quick_begin` itself, and a
  reader of its own (`quick.py loop`, started by cron each minute, looking once a second) takes it. It is not a job
  and does not wait for the job worker. This was chosen over running the read inside the route because the route
  holds no model key, and a new secret in the worker is a credential change.
- **Option (a), with a switch.** The findings show at once in the browser that pressed the button, on a page that
  asks with that one read's id and key. `quick_show_at_once = false` is option (b): nothing shows before the link.
- **Guards, all held before anything is read or spent:** the hidden field, a Turnstile result verified on the
  server, the domain match, the form's own tries a day, one quick read a website, `quick_per_network_day` (3) from
  one visitor address, `quick_day` (40) across everyone, `quick_pages` (8) and `quick_cost_usd` ($0.25) a read. The
  operator is told once when the day's ceiling is reached.
- **A refusal never refuses the sign-up.** The link is still sent and the person is told results follow by email.
- **A quick read never uses up a website's one full check**, and its cost counts toward the check's cost stop.
- **Accepted and recorded (Adrian, 31 December 2026):** someone can run a quick read on a site that is not theirs
  and see up to three public facts. Nothing private, nothing from the full check, and no sign-in is given. The
  domain match at this point is on a typed address, not a proved one.
- **robots.txt and identity.** The quick read obeys robots.txt and reads under the same name as the full check
  (`scan.UA`). That name ends "site scan run for the site owner", which is not yet proved at the moment of a quick
  read.
- **Timing.** `free_quick.seconds` is the button to the finding being saved; `seen_seconds` is the button to the
  page's first fetch of it. `free_check.first_finding_seconds` carries it. The System page shows median and worst.
  Measured on 31 December: median 4.3 to 5.4 seconds on the three test companies, 11.3 on lisclare.com, worst 11.8.
- **The acceptance line.** `consent_wording.read_line`, shown under the tick box, says pressing the button starts a
  read of the website named. Drafted by DeepSeek as version `su-2`, not current. Making it current is Adrian's.

### 2. A visible failure, and a notice to the operator

- `stage_time` gives each stage an expected and a longest time. `free_check_stages` works out, at the moment the
  page asks, whether a stage is slow or stopped, so the page is right even when nothing of ours is running.
- `tools/stalls.py run` (cron, each minute, independent of the job worker) covers: a running job with no heartbeat,
  a due job nothing picked up, and a stage whose job was never queued. Also running past the longest time, and
  failed.
- A stalled free-check stage is tried once more. If it stalls again it is marked failed, the later stages run, and
  the page says which part is missing and that we have been told. What was found before is always shown.
- A job that nothing picked up is reported, not failed. A job still alive is never stopped.
- **Paying companies** (`setup_watched`: signed up and paid in the last `setup_watch_days`, 7): nothing is ever
  stopped or failed. A dead job goes back in the queue and the operator is told at once, marked PAYING CUSTOMER.
  The company's Home page says which part is late.
- The operator is told once for each check or set-up. The System page lists them in red with a retry button.
- The person is emailed once if results will be late or partial (`results_late`, a service email, drafted, not
  approved; needs `free_emails`), and once when ready (`results_done`, as before).
- Not covered: the quick read's own failures raise no notice (it is retried once and then marked failed), and
  nothing watches the watcher.

### 3. The return link after an abandoned Checkout

- `return_due` decides who is owed an email: reached Checkout, not paid, accepted the terms, not unsubscribed, not
  bounced, has not come back. Two at most: `return_first_minutes` (60) and `return_second_hours` (24).
- `return_news_only` is **true**: only people who ticked product news are written to. Whether these are marketing
  email in the UK and EU is the solicitor's question; the setting is there for the answer.
- The link's secret is made at sending and only its hash is kept. It belongs to one person, works once, and lasts
  `return_link_days` (7). Opening it shows a button and uses nothing; pressing the button uses it. That is one more
  press than "one click", because programs that scan email open links and would otherwise spend it.
- A free-check person is signed in and lands on their results; nothing is run again. A person with no company gets
  a fresh Checkout on the same sign-up record (never the old session), and the free check too if their email
  matches the website. A used or expired link asks them to sign in by email.
- Every email has one-click unsubscribe and the company footer. Four emails drafted by DeepSeek, none approved.
- "Left" is read from the clock. Stripe does not tell us the moment a person closes its page.

### What Adrian must do before any of it opens

1. Create a Turnstile widget in Cloudflare (hostnames verocontext.com and app.verocontext.com), put its secret in
   the key file as `"turnstile": {"secret": "..."}`, and give the site key for `signup_settings.turnstile_sitekey`.
2. Approve or change the acceptance line `su-2`, and the five emails.
3. Publish the free-check clause in the terms before `signup_open`.

### Tests

`tools/test_quick.py` (72), `tools/test_stalls.py` (36, kills a worker mid-stage), `tools/test_quick_pages.py`
(33, in a browser on the deployed app), `app/test_quick_routes.mjs` (28, run by test_quick).
