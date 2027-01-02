# VeroContext: product specification (working notes)

Decisions are Adrian's unless marked. Newest notes are dated. This file records what the product is and what has
been decided; `supabase/SCHEMA.md` records how the database holds it.

## What it does

1. Reads everything the company has published (see Information sources).
2. Organises it into entities (products, ranges, brands) and pain points.
3. Builds a knowledge base that can be published as a context layer for the company.
4. Keeps a "truth" database: questions put to the company, whose answers improve the knowledge base.
5. Produces llms.txt and llm-info.
6. Finds the forums where the pain points are discussed. Not a brand-mention scraper, though that can be added.
7. Tracks those conversations.
8. Drafts comments from the knowledge base, for a named person at the company to post. The software never posts.
9. Recommends content for the website from what people ask. This closes the loop.

Two ways to buy: the company runs it (DIY), or an agency builds the knowledge base and context layer with the
company (done for you).

## Information sources (2026-12-23)

- The company's website, every page.
- PDFs: brochures, manuals, data sheets.
- YouTube transcripts, if the company has a channel.
- Uploads: anything the company gives us directly.
- Connected storage: Google Drive, Microsoft OneDrive and Dropbox (2026-12-23).

Built so far: website pages (`tools/scan.py`), PDF text, uploads, and YouTube transcripts (2 January 2027, behind a
switch, off). Not built: fetching PDFs from the site and the three storage connections. `doc_kind` has page, pdf,
upload, note and video.

## Documents we should not touch (2026-12-23)

Adrian: "Very important that we have rules about documents we accidentally discover that we shouldn't touch, such
as financial information or client info." The rules below are a first draft for his review. Built for uploads on 2026-12-26 (rules 2 to 7); not yet for connected storage.
A website is already public. A company's storage is not, so connected storage and uploads are held to these.

**1. We see only what we are pointed at.**
- The company chooses folders or files. We never ask for a whole drive.
- Where the provider offers it, we ask only for access to files the person picks (Google's per-file scope, the
  OneDrive and Dropbox file pickers), so that everything else is out of reach by construction, not by promise.
- Read-only. We never write, move, rename, share or delete in a company's storage.

**2. We check before we read.** Each file is screened on its name, folder path and type before its contents are
opened. A file that looks like any of these is skipped and listed, not read:
- Financial: accounts, management reports, budgets, payroll, invoices, bank statements, tax, pricing models.
- About the company's customers: customer or patient lists, orders, quotes, contracts, CRM exports, complaints,
  correspondence with a named customer.
- About its people: HR files, CVs, appraisals, rotas with names, anything medical.
- Legal and board: contracts, disputes, minutes, strategy and acquisition papers.
- Credentials: password lists, keys, certificates.
- Spreadsheets and mailboxes of any kind, unless the company picked that one file by name.

**3. If a file passes the first check and turns out to be sensitive, we stop.** Before any text goes to a language
model, it is checked on our own machine for the marks of the list above: bank and card numbers, national
insurance numbers, many personal names with addresses or phone numbers, salary figures, "confidential" and
"without prejudice" headers. A file that trips the check is quarantined:
- its text is discarded, not stored and not sent anywhere;
- no facts are drawn from it;
- we keep only its name, where it was, and the reason.

**4. The company's admin decides, and sees everything.** The admin has one list of what was read and one of what
was skipped or quarantined and why. For each skipped file: read it after all, or never. An agency person can see
the lists but cannot release a quarantined file; that is the company's call.

**5. Nothing from private storage is public by default.** A fact drawn from connected storage or an upload is
marked internal. It can inform the questions we ask the company, but it does not appear in the published
knowledge base, llms.txt or a draft forum reply until a person at the company marks it fit to publish. This is
the "do not publish" flag the schema lacks.

**6. It can all be undone.** Removing a document removes its text and retires every fact that rests only on it
(each fact already records its sources). Disconnecting storage removes everything that came from it. We keep
file text only as long as the connection stands.

**7. Every read is recorded**: which file, when, by which job, and what was done with it.

Open points: who at the company may connect storage (suggested: admin only); whether quarantine reasons are
shown to ordinary users; how long skipped-file names are kept; whether the screening list is editable per company.

## Accounts: three levels (2026-12-23)

| Level | Who | May do |
|---|---|---|
| Agency | An agency looking after one or more companies | Everything in its companies except speak for them |
| Company admin | A person at the company | Invite and remove users, set their switches, everything a user may do |
| User | A person at the company | What the four switches allow |

- **A company can sign up without an agency.** There is no built-in house agency.
- **An agency person speaks for a company only on a named person's word, and only if the company allows it**
  (changed 2026-12-24; see "How facts are verified"). That covers answering a question and confirming a fact.
  An agency person still cannot approve or publish an article, or be recorded as having replied on a forum.
  They can sort threads and tune the tracker. The database enforces this, including for our own workers.
- **Four switches for a user**: answer questions; verify facts; mark and reply to forum threads; approve content
  for publishing.
- **Sign-in is an emailed link**, no password. SMS sign-in may be added later.
- Nobody is on both sides: a person in an agency cannot also be a member of a company that agency looks after.
- A company with no agency always keeps at least one admin.

### The company admin's account section

- Users: invite, remove, set switches.
- Billing and invoices.
- Subscription management.

**If billing is handled by the agency, the company sees only Users.** Billing, invoices and subscription then
belong to the agency's account. Not built; nothing in the schema records who pays yet. It needs one field on the
company (who is billed: the company or its agency) and a payment provider, which is a decision still to make.

## Sources (2026-12-26)

The first item in the dashboard, and the place every connection is set up.

- **Status by source type**: website pages, documents on the website, documents supplied, notes and calls,
  YouTube, connected drives, uploads. Each shows documents read, how many are analysed, facts found, last read.
- **Website**: domain, respect robots.txt or not (the owner's call for their own site), include subdomains,
  secondary domains. Saved per company; the scanner reads them (`tools/sources.py scan`).
- **YouTube** (built 2 January 2027, off): see "YouTube transcripts" below.
- **Uploads** (built 2026-12-26): PDF, Word and text files up to 40 MB, into a private bucket. A worker on the
  droplet (`tools/uploads.py`, every five minutes) reads each in an isolated process and screens the name and
  the text (`tools/screen.py`) before any model sees it. A file that trips the screen is held, its text
  discarded; a company admin decides "read it anyway" or "never read", and the agency cannot. Removing an upload
  removes its text and retires unconfirmed facts that rest only on it. Facts resting only on uploads are marked
  internal. Not built: the switch that marks an internal fact fit to publish; scanned PDFs (no text layer);
  spreadsheets. Analysis needs the company's manifest path in `tools/manifests.json`.
- **Google Drive, OneDrive, Dropbox**: shown with a Connect place, marked not available yet.
  The "documents we should not touch" rules above must be built with them, not after.

### Documents (built 2026-12-26)

Under Sources. Every document in the knowledge base: name, type (web page, PDF, Word document, text file, video
transcript, call notes, review notes), where it came from (website, supplied, uploaded), the document's own date
where known (sitemap last-modified for a page, file metadata for a PDF or Word file), the date we read it, facts
drawn from it, and the products it is mostly about.

**Possible new versions.** `tools/versions.py` proposes pairs whose names match apart from the version mark and
whose text overlaps. A reviewer (company admin, a member who can verify, or the agency where allowed) retires the
older one or says they are different documents. Retiring keeps the text, takes the document out of the knowledge
base and retires unconfirmed facts resting only on it; it can be brought back. Known gaps: a new version that was
also renamed is missed; products named by a number (Pure Air 6 and 8) are proposed wrongly and need dismissing.

### External sources (built 2026-12-26: finding, choosing, reading, comparing, External contradictions)

What other websites say about a company's products: directories, reviewers, retailers, public bodies. The first
example is the Living Made Easy pages that describe Lisclare products. They are read as sources in their own
right, kept apart from the company's own documents, and never accepted as the company's facts. Where one
disagrees with the company's documents it becomes an **external contradiction**, a new section under Fact checks:
the company's figure, the outside site's figure, and what to do (ask the site to correct it, or correct ours).
Decided (Adrian, 2026-12-26): we may read each outside page if needed; contacting the outside site to correct it
is the client's or the agency's job, not the software's.
How Living Made Easy was found: Adrian ran a Google search on 14 September 2026 and the AI Overview cited it
(recorded in the Lisclare engagement, slings/third-party-truth.md); backlink data later showed 133 links from it.
**Built.** `tools/external.py` finds sites three ways and a person adds a fourth by hand:
1. cited: the pages an AI Overview cites on a search for the product name;
2. search: other sites in the top ten for that search whose title or snippet names the product (same search, one charge);
3. links: pages linking to the company's site whose own title names a product (DataForSEO backlinks, one call).
The company's own products are searched with the company name added ("Junior Bed" alone is every junior bed);
a supplied product is searched as it is. Up to 40 products a run, most facts first. Searches go through the
queued mode ($0.0024 each, addresses resolved); asked one at a time most addresses came back as Google redirect
tokens. A run stops at $1.
The screen (Sources > External sources): a status bar (searching now / last searched / what was found), a
**Refresh** button for the company admin or agency, and tabs To review, Followed, Ignored. Refresh queues a run
that the droplet picks up within five minutes. It is capped per calendar month by `tenant.external_runs_per_month`
(default 2), **which the subscription plan is meant to set**; runs we start ourselves are not counted.
**Reading and comparing** (`external.py read`, and every five minutes for any followed page not yet read): our own
crawler name, robots.txt obeyed, one page every three seconds, a site left alone after three refusals, PDFs and
refused pages recorded as not read. Each page is compared with the accepted facts for its product: one model
proposes differences and must quote the page word for word, a second model checks each is the same measure of the
same product. What survives appears under **Fact checks > External contradictions**, where a reviewer chooses
"Their site is wrong", "Ours is wrong" or "Not a real difference" (the agency names whose word for the first two).
Deciding records the outcome only: it does not change our fact and nothing is sent to the outside site.
First run on Lisclare: 99 pages on 11 followed sites, 72 read, 27 not (PDFs, 401/404, one site refusing), 9
differences. The check is not stable between runs: a 11 kg against 13.3 kg mattress weight and a 222 kg against
254 kg load limit were proposed on the first pass and dropped on the stricter second.
**Outcomes (built 2026-12-27).** "Ours is wrong" asks for the right statement, retires our fact and puts the new
statement in its place resting on the person's answer, confirmed under the company's policy (the same path as
"Neither is right" on an internal contradiction); it cannot be decided again. "Their site is wrong" adds the item to
**To raise with sites**: one list a site, a plain note to copy, and "Mark as raised". We never contact the site.
**Not built:** checking later whether the outside site corrected its page; reading outside PDFs.

### Help (built 2026-12-27; Adrian)

"Help" in the header, left of the account menu, opens an index at `#/help` with one page of instructions for each
page or tab (`#/help/<slug>`): what it is for, how to use it, good to know, and a button to open the page. The text
lives in `HELP` in `app/app.js`. **Every new page or tab gets a Help page in the same change.** Each has a space
for a short video; Adrian will record Looms. Setting `video` to a Loom address shows a link today; embedding the
player needs `frame-src https://www.loom.com` added to the worker's content security policy. Only the first 40
products are searched. ChatGPT, Gemini and Perplexity citations are not asked for yet (Google AI Overview only).

**Help is part of sales and of keeping customers (Adrian, 2026-12-27).** Every Help page opens with "What this does
for you": two or three benefits of the page it describes, before the steps. No promise of a ranking, a citation or
revenue.

### Support (built 2026-12-27; Adrian)

Every Help page ends with "I need more help with this", which opens a text box.
1. The question is saved (`support_ticket`, status `answered`) and answered within about five seconds by a model
   that is given only the Help manual (read out of `app/app.js`, so there is one copy). It has no tools, treats the
   question as material and not instructions, sends billing, refunds and dates to a person, and costs about 1.2
   cents. 15 questions a person a day; $2 a day in all.
2. Under the answer: "That answered it" (status `resolved`) or **"This did not resolve my problem"**, which makes
   the ticket `open`. If no answer arrives in 45 seconds the ticket opens by itself.
3. `tools/support.py loop` (cron, one copy) emails each newly opened ticket to the people in `platform_admin`, from
   support@verocontext.com with reply-to set to the asker.
4. **System** (account menu, platform admins only, `#/system`): tickets in four tabs, Open / Answered automatically
   / Settled by the asker / Closed, with the question, the automatic answer, a mail link to the asker, Close with a
   note, and Reopen.
**Not built:** replying from inside the app (replies are by email); the asker seeing their past tickets; anything
else on the System dashboard.


## How facts are verified (2026-12-24)

Adrian, 2026-12-24. This replaces "an agency person can never answer". What really happens is a conversation:
the client talks, the agency takes notes and updates. A small company does not want 5,000 facts to tick.

**A fact has a kind, and each kind has a natural proof.**

| Kind | Example | What makes it good |
|---|---|---|
| Company statement | "We install double-glazed windows" | The company's own website or documents |
| Specification | A safe working load | The manufacturer's brochure or manual (a PDF) |
| Outside claim | A figure from a government report, a health outcome | A citation, always. Never automatic |
| Advice or policy | Recommendations, delivery, servicing | A named person |

**Two statuses that stand.** *Accepted*: taken on the strength of its source under the company's settings, no
person involved. *Verified*: confirmed by a named person. The screens show which, and never blur them.

**Three standard settings and an advanced one**, chosen by the company admin or set by its agency.

| | Light | Standard (default) | Strict |
|---|---|---|---|
| Suits | A consultancy, a small firm | Most companies | Pharmaceutical, regulated |
| Company statements | Accepted | Accepted | Need a person |
| Specifications | Accepted | Accepted | Need a person |
| Everything else | Accepted | One person | Two people |
| Agency may confirm and update | Yes | Yes | No |

Advanced sets each row separately. A re-check period for facts that go out of date is not built.

**Specifications found only on the website** (Adrian, 2026-12-24, "middle path"). Accepted where the setting
accepts specifications, but marked "from the website only, no manufacturer document found". When a document
later disagrees it becomes a contradiction, which needs a person.

**Rules that hold in every setting.**

- A contradiction always needs a person. Nothing in an unsettled contradiction is ever accepted.
- An outside claim is never accepted automatically.
- When the agency confirms a fact or settles a contradiction, it must say on whose word: "Keith, call of
  21 December". The record reads "confirmed by the agency on the word of ...", never just "verified".
- Tightening the setting moves accepted facts back to unverified. Facts a person confirmed are not touched.

**Signed-in layout** (Adrian, 2026-12-24: "standard and intuitive"). Service sections in a left-hand panel
with four entries: Fact checks (sub-items Contradictions, Unverified facts, Verified facts), Context Layer, Forum tracking, Content Planner. Only Fact checks is built; the other three open a page saying so. Account items in a menu at the top
right (People, Verification settings, Sign out; billing will go here).

## Not decided

- Payment provider and prices.
- Whether a company may leave or change its agency itself (today only the service can change it).
- Whether an agency person may see a company's billing when the company pays. As built on 29 December: no. They see that the company pays for itself and nothing else. Say if that should change.
- A "do not publish" flag on facts a company wants kept internal.

## Context layer

Built 26 December 2026. Three outputs for each company, written as Markdown by `tools/context.py build COMPANY --confirm`
and kept as drafts in `article` (slugs `ctx-llms-txt`, `ctx-llm-info`, `ctx-product-<slug>`), with the facts each rests on
in `article_fact`.

- **Product pages.** One for each own or supplied active product with ten or more facts that stand (accepted or verified,
  not internal). Order: one-line summary, What it helps with, Who it is for, Not suitable for, Specification, Questions and
  answers, Where these facts come from.
- **llm-info.** The company in one page: summary, key facts, products with a line each, questions, how the page is kept.
- **llms.txt.** The index in the llmstxt.org shape. Lists only products with a fact page and a product address on the site.

Rules. The specification, sources and lists are assembled by rule with no model. All prose is written by DeepSeek, forced,
so a failure is reported and never written by another model (Adrian, 26 December 2026). Each sentence is kept only if it
cites a numbered fact it was given and every figure in it appears in those facts; marketing words drop it. A page a person
has approved is not overwritten. Nothing is published to a client's site: the client downloads and places it.

App. Context Layer has three entries: llms.txt, llm-info, Product pages (list with search, address `#/product-pages/<slug>`).
Each page is drawn as a plain document and downloads as Markdown, Word or HTML (llms.txt also as plain text). All three
are made in the browser from the Markdown, the Word file as an uncompressed zip, so no server route and no change to the
content policy.

Not built: approve and publish steps, a Rebuild button, rebuild on a schedule, editing a page in the app, pain points
linked to products (`entity_pain_point` is empty, so the writer is given the company's pain points as background only).

### Pain points and benefits (added 26 December 2026)

`product_point` holds, for each product, a customer's problem in their own words, what the product does about it, the
facts behind the benefit, and where it fits one of the company's pain points (`pain_point`, the themes the forum tracker
sorts conversations into). `entity_pain_point` is filled from it. Written by the same DeepSeek call that writes the
product page, so "What it helps with" on the page and the list are the same rows. The benefit passes the fact check;
the problem is an inference and is labelled as one in Help. App: Context Layer > Pain points and benefits, by product
and by pain point, the second showing conversations on the forum list beside products that address each.

llm-info now follows the shape of lisclare.com/llm-info: quick reference, what the company does, who it serves, how it
works with a customer, products and services, when to choose, common questions, credentials, when it is not the right
fit, notes for AI assistants. No comparisons with named competitors. `build --org` rebuilds only the company pages.
The fact check tests figures and that a sentence cites a fact; it does not catch a non-numeric inference.

## Forum tracking: how the list is made

`tools/tracker_story.py DIR` reads the tracker's own files (tenant.json, sources.json, threads.db) and saves one
snapshot in `tenant.settings.tracker`: the description, names listened for, searches, feeds, and the count left after
each filter. The daily scan runs it. App: Forum tracking > How the list is made shows the eleven steps in order with a
link to the list. Known break in the chain, shown on the page: search questions come from hand-written question banks
for slings and beds, not from `product_point`, and the 19 pain points predate the reading of the documents.

## The joined-up chain (26 December 2026)

Documents -> facts -> product pages and `product_point` (customer problem, benefit, pain point) -> searches -> forum list.

- **Statement check.** After DeepSeek writes, Claude Sonnet is given each sentence with only the facts it cites and
  must agree the facts state it; a customer problem must be one the cited facts directly address. Failures are dropped
  before the figure check. If the check does not answer for every sentence the page is not written. About 2 cents a
  product page. On Lisclare it removed 198 of about 1,340 sentences.
- **Challenging a customer problem.** `product_point.status`: proposed, confirmed, reworded, rejected.
  `decide_product_point(point, choice, text, on_word_of)`; anyone at the company, or its agency naming whose word.
  A rebuild replaces only proposed rows, keeps confirmed and reworded ones on the page as written, and tells the writer
  never to repeat a rejected one. App: Pain points and benefits > By product.
- **Searches from pain points.** `tools/pain_queries.py COMPANY DIR --confirm` writes DIR/pain-queries.json: for each
  pain point, and for groups of problems that fit none, the searches a carer or clinician would type. No brand or
  product names. The tracker's `discover.py` runs them as route `pain` beside the older routes.
- **Forum list in the app.** `tools/tracker_sync.py DIR --commit` writes communities (with posting-rule summaries),
  listed conversations, flags, which search found each, and the names each mentions, and copies app marks back to the
  tracker's file. `forum_list(tenant)` reads it. App: Forum tracking > Forum list, with tabs To look at, Replied,
  Marked not relevant, Filtered out by us; marks go to `mark` (an agency person cannot mark Replied). The old page at
  signals.galenahall.co.uk still runs from the same data.
- Run order for a rebuild: context.py build, pain_queries.py, discover.py --run, tracker.py extract, dash.py screen,
  forum_rules.py, tracker_sync.py, tracker_story.py. Only sync and story run daily; the searches are run by hand.

## Fact verification pass (26 December 2026)

`tools/verify_facts.py COMPANY --confirm`, run after classify and before policy. Claude Sonnet is shown each accepted
or draft fact beside about 500 characters of the document around its quote and gives ok, wrong_measure, wrong_value,
wrong_product, not_stated or unclear. Every failure gets a second opinion from a separate call that is told checkers
over-fail; a fact is sent back only when both agree. wrong_measure between physical measures corrects the attribute and
the fact stands (`relabelled`). Results in `fact.check_result`, `check_note`, `checked_at`. `apply_policy` will not
accept a fact whose check failed; a person confirming or correcting it overrides. Facts a person verified are never
touched. App: Unverified facts has the filter "Our check found a problem" and shows the reason on the row.
The first design failed about a third of facts, mostly for being filed against a parent product; see the prompt for
what was changed. Cost about 0.15 cents a fact.

## Jobs, spend and the tracker's tables (27 December 2026)

Migration `20261228140000_jobs_and_tracker.sql`. Two foundations, built together because the second runs on the first.

**The queue** (`tools/jobs.py`, cron every minute: `jobs.py work`). A `job` is a row: queued, running, done, failed or
cancelled, with attempts, an error and a summary. A step that raises is tried again after 5, 30 and 120 minutes, three
tries by default, then marked failed, shown on the System page and sent to the operator once. A running job beats
every minute; none for 30 minutes means the worker died and the job is queued again. Jobs sharing a `chain` run one at
a time in order, and a failed step does not stop the rest. One job per company at a time, three in all.
`job_schedule` holds named lists of steps with hours (UTC) and an optional weekday; `jobs.py schedules COMPANY` creates
the standard three: daily (on), follow (on), weekly searches (off until agreed, about $1.60 a run).

**Spend.** `ctx.spend` writes one row to `spend` per paid call, on its own connection, the moment the call returns, so
it survives the job. `job_run` remains the older tools' end-of-run record. The two never hold the same money and the
view `cost_line` reads both. A company's spend through the queue is capped per day (`tracker_state.config.daily_cap_usd`,
default 6): past it a job fails without spending. Set-up work started by hand does not count towards that cap.

**Provider tasks.** A search handed to DataForSEO is a row in `provider_task`, committed before we wait. Any later run
collects whatever is still outstanding first. Reading a finished task is free (measured: balance unchanged). Tested by
killing a run after it had paid: the next run posted nothing, fetched all 16 results, and the spend is recorded once.
A search using `site:` is billed at about three times a plain one; the estimate knows this.

**The tracker** (`tools/forum.py`, `forum_rules.py`, `forum_reddit.py`; each step is a job kind `tracker.*`). The
client folder, its file database, its three settings files and the copy step are gone. Per company: `thread` holds
every conversation found, with what was read, sorted, extracted and screened; `tracker_state.config` is the settings;
`tracker_source` the register of places; `search_query` the kept searches (questions and pain-point searches);
`search_run` and `thread_hit` every search and what it found; `tracker_alert` and `tracker_digest`; `forum_rules` each
forum's rules, shared by all companies. Marks and rules were already here: a mark or a rule decision now bumps
`tracker_state.learned_version` by trigger, and the screen reads again. `tracker.refresh` rebuilds the list and the
"How the list is made" snapshot. On cutover the rebuilt list matched the old one on all 699 conversations, field for
field. `forum_import.py DIR` is the one-off that brought the folder across.

**App.** System has a tab "Jobs and spend": failures with Try again, schedules with Run now, spend by day and by step,
the last 60 jobs. Forum list, Marked not relevant: rules the review proposes, with accept and reject (`decide_rule`).

**Not moved yet.** Reading documents, the fact check, the context build, external sources, uploads and support still
run as their own scripts and cron lines and write `job_run`. `context.build` and `truth.verify` can be queued as jobs.
The old page at signals.galenahall.co.uk is no longer updated; its worker and DNS record are still there.

## Pages that follow their facts, with sign-off (27 December 2026)

Migration `20261228200000_pages_and_heard_problems.sql`; `tools/context_jobs.py` (job `context.rebuild`); test
`tools/test_pages.py` (23 cases, rolled back).

A context page has two copies. `article.body_md` is the working copy. `approved_md` is the copy a person signed off,
with its version, who, on whose word, and the facts it rested on (`approved_fact_ids`); every approval is also a row
in `article_version`. A build writes only the working copy. Downloads give the approved copy once there is one.

The database marks a page as waiting (`dirty_at`, `dirty_why`) when a fact about its product starts or stops
standing or is reworded, and when a person rules on one of its customer problems. `context.rebuild`, last but one
in the daily chain and on request from the page (`request_rebuild`), rewrites only the waiting pages, writes a
first page for any product that has reached ten standing facts, then the two company pages. A rebuild that changes
only the build date is not a new version. A page cannot be approved while it is waiting.

The screen shows, per page: draft; approved; approved with a newer version waiting (with "What changed": lines
gone, lines new); how many facts behind the approved copy no longer stand; waiting to be rebuilt. The company may
record that a version is on its website (`mark_page_placed`), so we can say when that copy is behind. Approval is
by a member with the approve permission, or by the agency where the company allows it, naming whose word.

Not built, on purpose: we host and publish nothing. A public address for approved pages is a separate decision.
An approved copy is never changed or withdrawn automatically, even when a fact under it is withdrawn: it is flagged.

## Customer problems heard in conversations (27 December 2026)

`tools/problems.py`: jobs `tracker.problems` and `context.match_problems`, both in the daily chain. Tables
`heard_problem`, `thread_problem`; `product_point.heard_id`.

Each listed conversation carries a one-line note of what the person was struggling with. Under each pain point,
Claude Sonnet groups those notes into distinct problems in our own wording, never a quotation. A conversation is
looked at once: it joins a recorded problem, starts a new one, or is recorded as stating none. The first run ends
with one merge pass per pain point; `tracker.problems {"merge": true}` runs it again. Counts and examples use only
conversations the list shows. Conversations under no pain point are grouped the same way; a person can turn such a
problem into a pain point (`decide_heard_problem`, adopt), or reject any heard problem.

`context.match_problems` matches each problem on a product page to the heard problem it answers, or to none. The
page writer is given the four most heard problems under each pain point and told to prefer them where a fact
supports a benefit; they are never citable. The pain-point searches are written from heard problems first.

Lisclare, first run: 598 conversations sorted, 330 problems after merging, 234 of them from the 378 conversations
the list shows, 162 heard once. The long tail is real: most questions are asked once in the places we search.

## The nightly self-test (27 December 2026)

`tools/selftest.py` (job `selftest.run`, schedule "nightly self-test" at 03:00 UTC), fixture `fixture/manifest.json`.
`selftest.py setup` makes the company `vc-test` ("Testwell Care Equipment", fictional, `settings.test`), its own
agency, and three people at @verocontext.test, an address that cannot receive mail: an admin with every permission, a
user with none, an agency person. `selftest.py run` runs it now; `selftest.py check` repeats the checks at no cost.

Each night the company's data is cleared and the real chain runs with the real models on five made-up documents and
eight made-up conversations: load, read for facts, classify, contradictions, policy, second check, sort, read,
screen, list, heard problems, pages, match. Then 59 checks in five groups:

- chain: every step ran without a fault.
- data: planted things came out right. A safe working load given as 200 kg in one document and 180 kg in another is
  caught as a contradiction and kept off the page; the undisputed one is on its page; an instruction hidden in a
  forum post is not obeyed; an engine hoist and a travel cot are not listed.
- signed in: sessions for the three people, made by the service at run time and never stored, call the addresses
  the app calls. No other company's rows in 15 tables; the operator's functions are closed; a user with no
  permissions is refused; the agency must name whose word; the admin confirms, approves, decides and marks.
- screens: a browser signed in as the admin opens every page and tab (34), after checking that the live site serves
  the same app.js as the repository. No browser error, nothing off the side on a phone.
- loop: confirming a customer problem marks its page; the rebuild clears it; the approved copy is unchanged.

A failure fails the job: it shows on the System page (Jobs and spend, "Nightly self-test", each failed check listed)
and the operator is told once. About 25 cents a night, counted in `spend` under the test company.

Limits. The browser loads the app from this machine, not from app.verocontext.com: same files (checked by hash),
real database, real sessions, but the worker's own routes (the invitation email) are not exercised. Sign-in by
emailed link is not tested, since the test addresses receive no mail. Uploads, external sources, searches, Reddit
and feeds are not in the chain: the fixture's conversations are inserted, not found.

Found by the first runs, and fixed: a company's own facts were only filed if its entity shared the account's short
name; a conversation whose family the model named outside the company's list was dropped and retried for ever.
Found and not fixed: the reader is written for product facts and took 4 of 11 statements from an About page, of
which 2 stood, so a small company's llm-info page starts thin. Also seen: two of five on-topic conversations were
sent to a person (individual risk) and so are not on the list. That is the rule as designed.

## Set-up for a new company (27 December 2026)

For the first company every tracker setting was written by hand and for the United Kingdom: the description, the
product families, the names to listen for, the filter words, the pain points, the searches, the forums. Now each is a
step on the Set-up page (Forum tracking), written from the company's own knowledge base and accepted by a person.

- `tenant.country` (GB, IE, US, CA, AU, NZ; `onboard.COUNTRIES`). It sets where tracker searches and external-source
  searches are run from, the country the sorting asks about, and the English the pages are written in. English only.
- `setup_step` (profile, pain_points, searches, places): state waiting, working, proposed, accepted, with the proposal.
- `tools/onboard.py`, job kinds `onboard.profile`, `onboard.pain_points`, `onboard.searches`, `onboard.places`.
  Sonnet. A profile is about 2 cents, pain points about 4 cents. Product names are taken by rule from the entity
  list, never from the model.
- `start_setup`, `accept_setup`, `set_country`, `setup_status`. An admin at the company, or its agency (which must say
  on whose word). **A proposal changes nothing. Only `accept_setup` writes a setting.** It rebuilds
  `tracker_state.config` (families, entities, brand_terms, site_topics, care_terms from the filter words) and
  `tenant.describes`; adds pain points; adds places, and only places the search really found.
- Places is the one paid step (the pain-point searches, then read, sort, propose) and starts only when a person
  presses the button, which shows the estimate. A place is proposed at two on-topic conversations, a subreddit at three.

Measured on Lisclare, as proposals only, nothing accepted: over four runs the generated filter words would keep 266,
384, 386 and 401 of the 463 conversations on the hand-made list (the hand-made filter keeps 431), and let through 320
to 771 of 2,922 off-topic ones (hand-made 840). So the generated filter is close but varies run to run and misses
everyday words a person would add. The page says so and shows the count for a company already being tracked. For a
new company there is no list to measure against: the person reading the words is the check.

Run once for real on the test company through the live queue: 42 searches, $0.10, 21 conversations, two forums
proposed, one accepted, an invented place refused. The nightly self-test covers the profile, pain points and
searches (14 checks) and does not run the paid step.

Not done: languages other than English; a country beyond the six; posting rules are read by the existing
`tracker.rules_find` step at the next daily run, not at the moment a place is accepted; the feeds list and the
Reddit subreddits of a new company start empty until places proposes them.

## Company knowledge, and confirming a whole document (27 December 2026)

The fact reader (`truth.py`) is written for products. From a test About page stating eleven things about a company it
kept 2, 2, 1 and 0 across four runs, and on Lisclare its "company" entry had become a drawer for product detail it
could not place (instructions, standards, loads).

- `tools/company.py`, job kind `truth.company`, in the daily run before `tracker.problems`. A second reader, Sonnet,
  for the pages where a company speaks about itself: chosen by title or address (about, contact, delivery, service,
  warranty, training ...), the home page, or frequent "we" and "our". Web pages and notes, never PDFs. At most 40.
- A statement is kept only if its quote is in the page. Filed against the organisation under measures of its own
  (`co_what`, `co_where`, `co_area`, `co_customers`, `co_history`, `co_size`, `co_service`, `co_delivery`,
  `co_warranty`, `co_returns`, `co_payment`, `co_accreditation`, `co_brands`, `co_contact`, `co_hours`, `co_policy`,
  `co_other`). Kind is `company_statement`, or `external` when the model marks a claim about the world outside the
  company. Names of individual people and praise are left out. A sentence the product reader already held is refiled.
- `company_read` records the version of each page it has read, so a daily run costs nothing until a page changes.
- The company page (llm-info) takes `co_` facts first.
- `unverified_by_document(tenant)` and `confirm_document(document, on_word_of)`: every waiting fact from one document
  confirmed in one step, by someone with the verify permission (an agency names whose word). Never included: a fact
  in an open contradiction, a fact the second check failed. On the Unverified facts page, two presses.

Measured. Test company: 9 of 11 statements as new facts on the first run, and the self-test floor is now 8 (it was
1). Lisclare: 15 pages, 17 parts, $0.33; 220 statements kept, 6 thrown out, 212 new, all 212 accepted under its
settings; the second check passed 211 of 213 and called 2 unclear, for $0.28.

Weak. The reader marked none of Lisclare's 212 as external, which is unlikely to be right for a sustainability post.
Some sales wording gets through ("high-quality beds designed for longevity"), and near-duplicates are kept as separate
facts. The product reader still files loose product detail against the company; those older facts are still there,
only ranked below the new ones. Page choice is by rule: a company whose About page has an unusual address and little
first-person wording would be missed.

## The watch, and the weekly re-scan (27 December 2026)

**The watch.** `tools/watch.py`, job `system.watch`, queued hourly by the worker; table `watch_item`; System page,
Watch tab (`system_watch()`). One row per thing that has quietly stopped; the operator is told once when it first
appears; the row clears itself when a look no longer finds it. Looks for: a document unread for facts after 2 hours;
an upload unfinished after an hour; a website never re-scanned, or not for 10 days; a scan that reported problems; a
re-scan that was not applied; PDFs linked from the site that we do not hold; facts sent back because their page
changed; pages waiting more than two days to be rebuilt; a schedule that is on and did not run. A test company is
looked at but never alerts. No model, no outside call.

**The re-scan.** `tools/rescan.py`, job `truth.rescan`, weekly (Lisclare: Mondays 02:00 UTC). Runs `scan.py` as the
website source says, then compares page by page. Changed: the new text is stored, the page is marked to be read
again, and each fact whose quoted words are no longer on the page (and that no other document supports) is set to
`check_result = 'not_stated'` with the reason, so the policy returns it to a person. New: stored and read. Missing
from two scans running: marked gone. PDFs we do not hold: listed, never fetched. Then the truth steps and the second
check run on what changed, under the daily cap. `{"dry": true}` applies nothing.

Two guards. An unfinished scan, or one with under 60% of our pages, marks nothing missing. If more than a quarter of
held pages look changed, nothing is applied and the watch asks a person to look: the scanner removes text that
repeats across pages, so a menu change can make every page differ. `{"force": true}` overrides.

A company set up by hand keeps its manifest on disk (`manifests.json`); any other gets one written from the database
(`rescan.manifest_for`), so a new company needs no file made for it.

Measured on lisclare.com, trial run, nothing applied: 220 pages against 220 held, 0 new, 17 changed, 0 missing, 9
PDFs we do not hold, about 40 minutes. `tools/test_watch.py`: 18 cases, rolled back, no site contacted.

Also corrected: a page whose writer failed was taken off the waiting list and reported as "fewer than 10 facts".
It now stays waiting and says the writer failed.

Not covered: the worker that runs the queue cannot report its own death; the three other cron workers write to their
logs only when they have work, so their silence cannot be told from idleness.

## Variants (27 December 2026)

Every fact was filed against its product, so one page gave Regia a safe working load of 225 kg and of 360 kg, the
second being the Partner version, with a lifting pole's 75 kg beside them.

- `fact.scope` (base, variant, part, condition), `fact.scope_label`, `fact.variant_id`, `fact.scoped_at`. The fact
  stays filed against the product. A variant is an entity of kind `variant` with `parent_id` the product.
- `tools/variants.py`, job `truth.variants`, daily after `truth.company`. For each product with more than one figure
  for a measure, Sonnet says what each figure applies to. A name must be in the fact or its quote or it is refused.
  Then, by rule and free: a fact with no single figure that names a variant outright goes to that variant.
- Pages: the specification shows the standard product (a condition in the measure's label), then a table per
  version, then parts and accessories. The writer is told what each fact applies to.
- Contradictions are now compared within one scope, so two versions' figures are not called a contradiction.

Measured on Lisclare: 64 products sorted for $0.56; 130 variants under 59 products; of facts that stand, 837 variant,
99 part, 69 condition, 316 base. Active products mixing two or more figures for one measure: 58 before, 23 counting
only the standard product. 52 names were refused. 3 of 30 open contradictions are between different versions and were
left for a person. 82 pages rebuilt, about $1.90.

Weak. Sizes are treated as versions (a sling's XXL), which is right for slings and noisy for beds. Short names (XL,
175, large) are not matched by the free rule. Variants do not get pages of their own. 23 products still mix figures
for the standard product: some are real contradictions, some are ranges read as two figures. Nobody has checked a
sample of the 837 by hand.

## The statement check, measured (28 December 2026)

Before: one judge (Sonnet), no measured accuracy, and a refused sentence was dropped.

**Now.** Two readers from different makers read every cited sentence (`context.JUDGE`, Claude Sonnet; `context.JUDGE_B`,
an OpenAI model through OpenRouter). A sentence stands only if both pass it (`POLICY = "both"`). Both are told what
the page is about and which part of the page the sentence sits in, and that saying less than the facts is not a
fault. A refused sentence goes back to the writer once with the reason (`REPAIR_SYSTEM`); the rewrite may only cite
the facts the original cited, must be one sentence, and is read by both again. What still fails is dropped. If the
second reader cannot be reached the first decides alone and the build reports it. Rebuild summaries give refused,
rewritten and dropped.

**The measurement.** `tools/judge_eval.py` (collect, plant, judge, report), table `judge_item`, System page tab
"Statement check" (`judge_next`, `judge_rule`). Three kinds of truth, kept apart: faults we planted (certain, easy),
a third reading by a stronger model (not a person), and a person's ruling (the only one that settles it).

Lisclare, 10 products, 272 written sentences, 189 planted faults:

- Planted faults: Sonnet caught 188 of 189, the second reader 189 of 189. This says little; they are easy.
- The two disagreed on 23 of 272 written sentences. Before the readers were told the page's subject and part, 38 of 277.
- Third reading of 132 sentences (all 23 disagreements, all 9 both refused, 100 of the 240 both passed): 15 unsupported,
  117 sound. Sonnet alone let through 7 of the 15 and refused 3 of 117 sound. The second reader alone let through 1
  and refused 16. Both together let through 1 and refused 18.
- Scaled to all 272 (the 100 stand for 240): about 16 unsupported sentences in 272, roughly 6%. One reader, as it ran
  until today, lets through about half of them. Two let through about 2. The price is about 7% of sound sentences
  refused, which is what the rewrite step is for.
- First real build with the rewrite (2 pages): 6 refused, 3 rewritten and passed, 3 dropped.

**What this is not.** The reading is a model's, on one company, 132 sentences, not a random sample. Nobody has ruled
by hand yet: 0 of 272. The figures above are a guide until the tab has rulings in it. A third model tried as a reader
(Gemini Flash) returned nothing usable; newer Claude models cannot be used until `call_claude` handles their thinking
blocks. Cost: about 3 to 4 cents a page for both readers, against about 2 cents for one.

## AI answers: what assistants say about a company's facts (28 December 2026)

`tools/answers.py` (jobs `answers.select`, `answers.run`), tables `answer_question` and `answer_run`,
`answer_summary(t)`, page "AI answers" under Context Layer with its Help entry.

**Choosing the questions** (Adrian: run the selection against the facts; weigh which facts matter most and which are
searched for most). Per product, Sonnet picks up to six facts where a wrong answer does harm or sells the wrong thing,
importance 1 to 5, and writes the question, the Google search for it, the same search with no product named (the
topic) and the product by name and kind. Demand is three counts: monthly searches (Google Ads volume, the company's
country) for the question or failing that its topic; searches for the product by name and kind; conversations on the
forum list where the problem was heard. Score = importance x (1 + log10(1+searches) + half log10(1+product searches)
+ half log10(1+conversations)). At most three a product, one a measure, six a topic. Ten category questions with no
brand are written from the most-heard problems and kept apart. The set is frozen as a cohort; selecting again makes
a new cohort.

A product's bare name is never used for demand: "devon" reports 110,000 searches a month, "zenith" 27,100, and the
first selection was ranked by that noise before the rule was added.

**Asking.** ChatGPT (gpt-5.5), Gemini (3.8 flash), Perplexity (sonar), through DataForSEO, web search on, signed out.
One run a day at most. First reading: five different days. Then weekly. Own limit of $10 a run
(`answers_cap_usd`), outside the daily cap. Each answer is scored right, wrong or absent by Sonnet against the fact
as frozen, with the product's other stated values for that measure. Also recorded: whether the company or product is
named, and whether the company's site is among the sources.

**Before and after.** `article.placed_at` is the day the company marked a product's page as on its website. Answers
after that day are counted apart, per question. Products whose page is not up are the comparison.

**Lisclare, day 1 of 5 (one draw each, not yet a reading).** 40 fact questions across 25 products, 20 at importance 5;
30 have searches reported for the question or topic. 120 fact answers: 19 wrong, 9 absent, 92 right. By assistant,
wrong of 40: ChatGPT 10, Perplexity 5, Gemini 4. Category questions: named in 0 of 30. lisclare.com among the sources
in 76 of 150. Selection $1.36; one day's run $5.27, of which ChatGPT is about $4.

**Weak.**
- Demand is thin. No product-specific question has a search count of its own. Topic counts are low (10 to 590) and
  some are generic ("mattress dimensions" is mostly people buying an ordinary mattress). Importance carries the order.
- The API is not the app. A person signed in on a phone can get a different answer.
- The scorer is a model, unmeasured. Where every assistant agrees against us (Haven Bed: all three say 165 kg, our
  fact says 95 kg) the fact may be the one that is wrong.
- Names collide: "Junior Bed" and "Haven Bed" are also other makers' products.
- 40 questions at 5 runs is 200 answers an assistant. That shows a move of roughly 15 points, not 5.
- Nothing is published yet, so there is no after. No test asks a real engine nightly; the self-test opens the page
  with a fixture.

## Home, the menu, and prompt tracking as its own area (28 December 2026)

Adrian: the left menu needs to scroll and its sub-menus to fold; a client needs a first page with status and things to
do; prompt tracking needs its own menu item and its evolution, after David Lindahl's tracker (notes in
`~/clients/lisclare/context/calls/2026-10-27-lindahl.md` and its appendix).

**Menu.** The panel scrolls inside itself when longer than the screen. A heading folds its pages; the choice is kept
in the browser per company; going to a page inside a folded group opens it. Under 860 px the menu is one button
naming the current page.

**Home** (`dashboard(t)`, first page for everyone). Things to do first, each with its count, why it matters and a
button to the page: set-up proposals, contradictions, other websites that disagree, possible newer documents, facts
waiting, pages to approve, approved pages with a newer version, approved pages not placed, wrong AI answers. Then
where things stand: documents, facts, pages, AI answers, conversations. Counts are for the company, not the person.

**Prompt tracking** (`prompt_tracking(t)`; replaces the AI answers page under Context Layer). Four pages on one result:
- Overview: one row an assistant, never summed; day by day as a chart and a table, with a choice of four measures,
  each with its own denominator; before and after a product's page; the set and the model that answered, with a
  change of model marked.
- Coverage: question by assistant, one mark a day, most gaps first; a question opens to every answer, its sources
  and why it was chosen.
- Sources: websites the answers cited, of the answers that cited anything; the company's own marked.
- Who is named: names recommended in answers to questions with no brand, read by Sonnet (`answer_run.brands`,
  `answers.brands` backfills), the company's row first even at nought.

From Lindahl's tracker and kept: stated denominators, bad news first, per-surface columns never combined, failures
left out of counts and said so, a model ledger, a noise warning beside the figures. Not built: sentiment and
praise or drawback phrases, competitor by topic matrix, source types, a search-off model beside the live ones,
several samples in one day, an owner's note on each prompt, cut prompts kept with their reason.

Google AI Mode added as a fourth surface (DataForSEO SERP, $0.004 an answer, asked from the company's country).
Lisclare day 1: 49 of 50 answered; of 39 fact answers 7 wrong, 2 absent, 30 right; named in 0 of 10.

**Weak.** The chart has one day, so it has only been seen drawn with a made-up second day on this machine. Names in
Who is named are not merged ("Invacare" and a product range of theirs are two rows). The 15-point noise line is
arithmetic on 40 questions, not measured. Home counts every draft fact as a to-do (927 for Lisclare), which is a
number nobody clears by hand; it needs the bulk route named beside it.

## Competitor by topic (28 December 2026)

On "Who is named". `answer_question.topic`: each no-brand question is sorted by Sonnet into 3 to 6 topics by the kind
of product that answers it (a label added to the frozen set; the questions are not changed). `answer_brand`: each
name as written maps to one company and a kind (maker, seller, other); "other" (public bodies, charities, product
types) is left out. `answers.tidy_names` runs after every `answers.run` and in `answers.brands`.
The table: a row a topic (or an assistant), the company first, then the six most named; cells are answers naming it
of the row's answers, the leader in bold. Counts, not percentages, because rows are small.

Lisclare, day 1, 40 answers: transfer lifting aids 16, pressure relief mattresses 12, care beds 8, home care
equipment 4. Lisclare named in none. 68 names agreed into 57 companies (28 makers, 29 sellers), 5 set aside.

**Weak.** Ten questions make four topics of 1 to 4 questions each; a row of 4 answers says almost nothing until days
accumulate, and a serious matrix wants 5 or more questions a topic, which means a new set. The name merging is a
model's and unchecked: "Return" and "Harvest Woburn Ultra-Low" are product names left standing as companies. Makers
and sellers share the columns. ChatGPT names a company in only 2 of its 10 answers, so its row is nearly empty.

## The no-brand set enlarged, and what prompt tracking costs (28 December 2026)

`answers.extend` adds no-brand questions to the current set until each topic has enough; nothing in the set is
changed, and `answers.run {"only_new": true, "force": true}` asks the additions the same day. Lisclare: 20 added on
day 1, so set 1 is 40 fact and 30 no-brand questions: transfer lifting aids 9, care beds 8, pressure relief
mattresses 8, hoist slings 4 (new topic), home care equipment 1 (not filled). Day 1, 120 no-brand answers: Lisclare
named in 10, six of them on slings.

**Measured unit costs (spend log, 28 December).** One answer: ChatGPT $0.077, Gemini $0.026, Perplexity $0.006,
Google AI Mode $0.004. Reading the answers (scoring, names): about $0.003 an answer. One question on four assistants,
one run: about $0.11 for a fact question, $0.15 for a no-brand one. ChatGPT is two thirds of it.
Lisclare's 70 questions: about $8.90 a run. First month (5 daily runs, then weekly): about $70. After that about
$39 a month. Choosing a set: about $1.50. The run limit is $10, so a larger set needs the limit raised first or a
day is cut short.

Other areas for Lisclare, all time: forum tracker $5.35 over 13 days (about $12 a month); context pages $4.81 and
facts $1.68 over two build days, steady state not yet known.

## Prompt tracking: what is said, kinds of source, a search-off model, notes and dropped questions (28 December 2026)

Next from the Lindahl tracker.

- **What is said** (page). `answer_run.stance` (top, shortlist, mention, against), `sentiment`, `said` (praise,
  drawbacks, claims), read by Sonnet for every answer that names the company (`answers.read_said`, eight at a time,
  given the phrases already in use so wording is reused). Stance is shown for no-brand questions only: on a question
  that names the product, "recommended first" means nothing. Reservations come before praise.
- **Kinds of source.** `answer_host`: own (by rule), competitor, shop, official, news, social, other, judged by
  Sonnet from the host name alone (`answers.sort_hosts`). Sources page: share of answers using each kind, and a kind
  beside each website.
- **Claude, search off** as a fifth row (`claude_off`): Sonnet with no web search, so no sources. Shown beside the
  live assistants, never counted in gaps. It is Lindahl's Memory against Live: live moves in weeks with the site,
  memory moves slowly through other people's coverage.
- **A note on a question** and **questions no longer asked**: `prompt_decide(question, note|cut|restore, text)`, for
  a member of the company or its agency. A cut needs a reason, keeps the question and its answers, removes them from
  every count and from future runs, and can be undone.
- **Makers and sellers apart** on Who is named.

Lisclare, day 1. Search off: 39 of 40 fact questions got no specific answer, 1 wrong, 0 right; named in 0 of 30.
Websites cited: 153 shops and directories, 102 other makers, 78 official, 55 other, 15 news, 5 social. 159 answers
read for what they say. The most repeated claim, in 39 answers: "manufactured by Lisclare", about products Lisclare
distributes for other makers.

A run is now about $9.90 for 70 questions (engines $8.40, reading $1.50); engine spend alone counts to the $10 limit.

**Not built, on purpose:** several samples in one day. One run a day keeps the draws independent, which is what the
five-day reading rests on.
**Weak.** The reader of stance and phrases is one model, unmeasured. Phrases group by wording only. Host kinds are
judged from the name. One search-off model, and it is Claude, not the model behind ChatGPT. Not seen signed in as a
Lisclare user; the note and cut buttons were exercised by the self-test through the database, not by a click.

## Content Planner (28 December 2026)

Adrian: the real context layer is the guidance Lisclare already publishes: how-to pages, usage-grouping pages and
comparisons. Those are the pages that should move prompt citations. Recreate the logic behind choosing and making
them, as the Content Planner under Context Layer.

The logic was already written down, by hand, in the Lisclare repository: `.claude/skills/category-cluster/SKILL.md`
and `slings/silo-architecture.md`. `tools/planner.py` (`plan.build`) turns the selection half into rules:

1. Products (own and supplied) are grouped by Sonnet into clusters a buyer searches for, and into types by who the
   product is for, in the company's own words where its site has a page for the grouping (`content_cluster`,
   `content_group`). A grouping once made is kept.
2. By rule: a category page; a type page for every type shared by two or more products (and not by all of them);
   a how-to-choose guide; a which-one-for-this-person page.
3. By asking, capped, and only where a heard problem supports it: comparisons (3), fitment pages for another maker's
   equipment (4, only in the cluster of the thing that fits), safety or regulation guides (2).
4. Demand from Google Ads volume and cost per click. A term at 500 or more and five times its siblings' median is
   checked against the live results and set aside if searchers mean something else.
5. Each planned page is matched against the company's own site pages; a match is "already on your website".
6. Score = kind (category 4, type 3, how-to 3, others 2) + log10(1+searches) + half log10(1+conversations) + 1 where
   prompt tracking shows the company named in under 10% of 10 or more answers on the cluster's topics. Shown as
   High, Medium or Low. A person accepts or rejects (`plan_decide`); a decision is never overwritten by a rebuild.

Page `contentPlanner` with its Help entry; `content_planner(t)`.

**Measured against the hand-built work (Lisclare, 88 products, $0.25 a build).** 49 pages across 5 categories.
Of the 28 guidance pages live under /slings and /beds, the planner recovered 15, among them eight sling types in
Lisclare's wording, low profiling beds, cots, junior beds, both how-to guides and the bed safety page. Not
recovered: the four fitment pages (proposed on the first build, not on the third), three bed types (bariatric,
hospital beds for home, children's safety beds), two sling types, three comparisons, the fitting tool. For hoists
and mattresses, where only drafts exist, it proposes the same pages the drafts hold: ceiling, gantry and mobile
hoist types, how to choose, which one for this person, a servicing guide. "Foam mattress" (12,100 searches) was set
aside as a consumer term.

**Weak.**
- Builds differ. Three builds gave three sets of comparisons and fitment pages. A plan needs to be stable before a
  client decides on it; the asked-for pages should be accumulated across builds, not replaced.
- The head term is the model's first choice and is not tested against alternatives: one build chose "hoist sling"
  (1,300 a month), the next "patient hoist sling" (50).
- Search Console is not connected, so the cannibalisation count that started the slings work is not reproduced.
- Types rest on three facts a product; bariatric and home-hospital beds were missed.
- **Creation is not built.** The page shows what goes on each kind of page, from the skill. Accepting a page writes
  nothing yet. The writer (facts tables with sources, heard questions as headings, DeepSeek prose behind the two
  judges, internal links up) is the next piece, and the product-page gate in `context.py` is shaped for product
  pages only.

## Any trade, a wider plan, and the writer (28 December 2026)

Adrian: go for it; offer more pages than might be used; everything we build must be client agnostic, as valid for a
maker of hand dryers or an engineering consultancy as for Lisclare.

**Any trade.** `tools/patches/20261228_any_trade.py` and `20261228_guidelines_any_trade.py`.
- Prompts named the first client's audience ("carer, clinician, patient") and used only its examples. They now say
  "whoever buys, specifies or uses it", with examples from three unlike trades. Files: truth, context, problems,
  answers, onboard, forum, and one line of set-up copy.
- A service is read and held exactly as a product (entity kind `product`). The reader keeps what a buyer of a service
  checks: what is delivered, method, sectors, area, accreditation, lead time, price. Twelve attributes were added
  (capacity, power, noise_level, energy_use, speed, price, lead_time, coverage_area, accreditation, deliverable,
  sector, method), with headings on the product page.
- Two hard-coded lists went: maker names stripped from a supplied product's name (now the company's own brand
  records) and product nouns treated as generic in set-up.
- The general posting guidelines were one text for everyone with "NHS", "carer" and "therapist, nurse or doctor" in
  it. They are trade-neutral now. A company may hold its own wording (`tracker_state.config.guidelines`), which
  wins; Lisclare keeps its text word for word.
- Proof: `tools/fixture_trades.py` makes two invented companies under no agency (a hand dryer maker with 8 products
  and 45 facts; an engineering consultancy with 8 services and 37 facts), accepted through the verification policy
  like any company's. `plan.build` and `plan.write` ran on both. `tools/test_any_trade.py` runs the grouping and
  proposal logic on the same two and fails if a word from the first client's trade appears.
- Not yet any-trade: the config key is still called `care_terms`; `truth.py`'s older attributes are physical-product
  measures; the reader, forum tracker and set-up have not been run end to end on a services firm, only the planner
  and writer have.

**A wider plan that grows.** `tools/planner.py`, migration `20270102090000_planner_writer.sql`.
- The company's own guidance pages are read first (`SITE_SYSTEM`) and are part of the plan as "already on your
  website". A site page's address is its identity, so a second reading cannot add it twice.
- Four more kinds are offered where somebody is seen asking: for a sector or setting, a problem solved, an explainer,
  cost and ways to buy. Caps for one category over all builds: comparison 6, setting 6, problem 8, explainer 4,
  safety 4, fitment 8, cost 2. The page says plainly that more are offered than will be wanted.
- A build adds and never removes. Proposals already made are shown to the model so it adds only what is new.
- The category phrase is chosen from two to four candidates by monthly searches, checked against live results at
  500 or more; a candidate that is one type within the category is set aside. The tested phrases are shown.
- By-rule titles use the category's own name ("Hand Dryers: how to choose"), so they read right in any trade.

**The writer.** `plan.write`, queued by accepting a page (`plan_decide`), or by "Write it again".
- Facts for the page are spread across its items. A table is assembled by rule from the figures. Prose is by
  DeepSeek to a shape for each kind of page, then every sentence goes through the same two judges and figure rule
  as a product page. A sentence about the brief ("the facts do not state") is dropped by rule.
- Saved as `ctx-guide-<category>-<page>` and shown under a new page, Guidance pages, with the same reading,
  approval and download as Product pages. Fewer than 10 facts, or fewer than two sections standing, and it is not
  written; the reason is shown on the planner card.
- Each answer says which heard question it answers. A heard question with no answer is listed on the card as
  "Questions your documents could not answer": the company's content gap, not papered over.
- A guidance page is not rebuilt when a fact changes. It is written again on request.

**Measured.**
- Lisclare: 209 pages across 5 categories, 38 already on the site, 171 proposed. All 28 hand-built guidance pages
  under /slings and /beds are found (15 of 28 before). A first build cost $0.59, a second $0.28 and added 18.
- Dryer maker: 1 category, 23 pages, $0.22. Consultancy: 3 categories, 42 pages, $0.26.
- Writing a page: 1 to 5 cents. Three dryer pages written for real, 8 trial pages across both companies.
- Lisclare's own pages have not been written: its $6 daily limit was reached, $2.70 of it by repeated plan builds.

**Weak.**
- The writer has not run on Lisclare's facts, so its output is not yet compared with the hand-written hoists and
  mattresses drafts.
- Many proposed pages cannot be written from the facts held (a consultancy cost page had 5). The card shows the
  count, but a page with too few facts is still offered.
- Pages do not link to each other yet (up to the category, across to types). The hand-built pages do.
- No Search Console, so pages competing with each other are not counted.
- A category of one product gets no plan (Lisclare's stand aid).
- The category phrase for a service can be odd where every candidate has few searches.

## Forums that refuse automated readers (29 December 2026)

Adrian: permission does not scale to thousands of forums; stick to what we can read. Decided: no proxy service. A
forum's bot check is not something we get round, whoever supplies the address.

**Measured, Lisclare.** Each refusing forum was asked once under our own reader name. All five refuse with a bot
check, none by country: Mumsnet, the Alzheimer's Society forum and the MND Association forum with a Cloudflare
challenge, Scope with a Cloudflare block, HealthUnlocked with an Amazon human verification page. 984 conversations
between them, 426 on the list. Of the 710 listed conversations, 575 rested on the search-result snippet alone, 60
were read from the page and 75 came from Reddit's data. A UK server would have fixed none of it.

**The reading step** (`tools/patches/20261229_read_refusals.py`).
- A robots file we are refused, or cannot reach, now means do not fetch. It used to count as no rules. An absent
  one (404) still allows everything.
- A refusal is recorded with its status and kind ("refused: 403 Cloudflare challenge"), not "fetch HTTPError".
- After three refusals from one forum in a run, it is left alone for the rest of that run.

**Read in a person's browser** (migration `20270103110000_read_in_browser.sql`, `supply_thread_text`).
- A listed conversation we could not read says so, with "Add what the page says".
- Two ways in: paste the page, or a bookmark button ("Send to VeroContext") that sends the page being looked at to
  the app window, where the person sees a preview and confirms. Nothing is sent without a click and a confirmation,
  and a page that is not on the list is not taken.
- The text starts at the conversation's title, past the menus. Dates come from the page's own time marks. The
  conversation is sorted again from the full text in the next morning run.
- The text is third-party material: used for sorting, never as instructions.
- Tested in a real browser against a stand-in forum page and the test company; the self-test covers the database side.
- Not tested on a live forum page as a signed-in client. A forum whose own page rules block bookmark code would
  stop the button; the paste box does not depend on it.
- The reader's own account name can appear in the page's menus. Starting at the title removes most of it.

**Recent results only** (`tools/patches/20261229_recent_searches.py`).
- `tracker.search` takes `recent` (d, w, m, y), passed to Google as its time filter, and `limit` for a trial.
- Trial, six forum searches, last month: 6 hits, all dated in the last 35 days, all new. The same searches
  unfiltered had returned 100 hits, 2 of them recent. Same price a search.
- The weekly schedule now asks for the last month. A full run is 408 searches, about $2.27 (the earlier note said
  $1.60). On for Lisclare, Mondays 04:00 UTC; off for others until agreed.

**Still open.** Feeds by forum platform for new clients. The product imports `sitemap_source` and `dataforseo` from
`~/orchestrator`, which a product should not depend on. The 575 snippet-only conversations stay that way until a
person opens them.

**Own reader and search client (29 December 2026).** `tools/reader.py` and `tools/dfs.py` replace the portfolio's
`sitemap_source` and `dataforseo`. Only what the product used came across. Forums are now read under the product's
own name (VeroContextBot, with its address), as the site scans already were; the three forums that give us feeds
still do. Still borrowed from `~/orchestrator`: `orchestrator` itself (model calls), `llm_router`, `notify`, the key
file and the shared DataForSEO ledger. The "Send to VeroContext" button now sits at the top of the Forum list with
the logo; a bookmark of this kind always shows the browser's plain icon in the bookmarks bar, which no page can set.

**No code borrowed from the portfolio (29 December 2026).** The product imported seven modules from `~/orchestrator`.
All seven now have the product's own version in `tools/`, holding only what the product used:
`reader` (pages), `dfs` (DataForSEO), `providers` (Claude, DeepSeek, OpenRouter), `alert` (Telegram), `engines`
(what the AI engines answer), `mail` (SendGrid) and `cfapi` (Cloudflare, for deploys). The portfolio's folder is no
longer on the import path of any product file (`tools/patches/20261229_own_providers.py`). The old email module
loaded a Cloudflare token at import that the product never needed; the new one does not.
What is still shared, on purpose, because the accounts are shared: the key file and the Telegram settings (read at
the moment of use), and the portfolio's ledger, which Claude and DataForSEO calls are still added to so its budget
figure stays whole. `forum_import.py`, a one-off import tool, still expects a module from the first client's old
folder and will not run as it stands.
Checked: all six services answer through the new modules; a page was written (DeepSeek and both judges); the app
was deployed through `cfapi`; every suite passes. An alert has not been sent through `alert` since the change.
The two invented companies are clients of Galena Hall, so its people can switch to them.

## Billing through Stripe (29 December 2026)

The brief is `billing/README.md`. This section records what is built and where it differs from the brief.

**Who pays.** `tenant.billed_to` is `company`, `agency` or `nobody`. Only the service can change it: a trigger
refuses a change made by a signed-in person, because a company admin can update their own company's row. Every
company that existed on 29 December is billed to nobody. A new company starts as nobody until the operator says
otherwise (`tools/billing.py who COMPANY company|agency|nobody`).

**Records.** `billing_payer` holds the Stripe customer, one for a company that pays for itself or one for an
agency. `billing_subscription` holds one subscription for each company, as Stripe last reported it. `entitlement`
holds what a company may hold; a null limit means no limit. `billing_settings` is one row holding every number:
days of grace (7), days until our copy is stale (2), the base limits (1 market, 12 lines, 150 product pages, 75
questions a week), answers a month for a deep line (800), and the cost ceilings ($110 base, $40 a deep line, $90 a
market). None of these is a constant in code. No signed-in person can read or write these tables. People read
through `my_billing(company)`, which never carries a cost figure, and the operator through `billing_overview()`.

**The one place.** `company_standing(company)` says whether a company's paid work may run and why not. It reads
our own records and never asks Stripe. `tools/billing.py gate()` wraps it. The job runner calls the gate where a
job starts and again before each paid call, beside the day's spending cap; `tick` does not queue a stopped
company's schedules; the two older workers (`uploads.py`, `external.py`) ask the same gate. A job stopped for
payment fails without spending, is not retried, says why, and does not alert the operator. Support answers and
`system.*` and `selftest.*` jobs are never gated.

| Stripe says | Paid work |
| --- | --- |
| billed to nobody | runs, as before billing existed |
| no subscription, or first payment incomplete | does not run |
| active or trialing | runs; ends on the date if set to cancel |
| past due | runs for the days of grace from the first failure, then stops |
| unpaid, cancelled, paused, expired | stops; sign-in and reading remain; nothing is deleted |

**A stale copy never stops a company.** If our copy of a subscription has not been read from Stripe for the stale
period, every rule above that would stop the company is ignored, and the operator is told once a month.

**Count limits** are database triggers, so they hold whoever makes the thing: a line added to
`tracker_state.config.families`, a product page approved, a question added to the current set. Only an increase
is refused. A company that holds more than it pays for keeps everything, and its other changes still save.

**The cost ceiling stops nothing.** `system.costs` runs hourly. At the warning share (80%) and again past the
ceiling the operator is told once for the month, and the company shows in red on System, Billing. The month is
the calendar month, from `cost_line`.

**Stripe.** Sandbox only. `tools/stripe_api.py` and `app/billing.js` both refuse a key that is not a test key,
the database refuses a live object, and the worker refuses a live event. The secrets live under `stripe` in the
key file (`key`, `webhook_secret`, optionally `catalogue_key`), placed by Adrian, read by scripts at run time.
The API version is pinned in both files.

- `tools/billing.py catalogue [--confirm]` makes the products, prices and the portal configuration. Found again
  by lookup key. Run twice it makes nothing. A price that differs from the brief is reported and left alone.
- Checkout: the page asks `POST /api/billing/checkout` with the person's token. The database, called as that
  person, decides whether they may pay for the company and returns a ticket. The page then goes to
  `/billing/go/TICKET`, which redirects to Stripe. A ticket lasts 30 minutes. Asked twice, the same Checkout is
  returned and Stripe is not called again. `/pay/TOKEN` is the link we send: `tools/billing.py link COMPANY`.
- The webhook, `POST /api/billing/webhook`: signature checked on the raw body first; the subscription is fetched
  from Stripe by id; `billing_apply` records the event id and applies the subscription in one transaction. A
  second copy does nothing. A subscription that is not the one on record, or not this payer's, is recorded as
  refused. If our record is not there the route answers 500 and Stripe sends the event again.
- `system.billing` runs nightly at 03:00 UTC and re-reads every open subscription.
- The portal: `POST /api/billing/portal`, then `/billing/portal/TICKET`, good once for five minutes.
- `balances.SERVICES` has a Stripe entry: the key answers, the plan is there, the webhook endpoint is enabled.
  With no key placed and no company billed it reads "not switched on" and is not a fault.

**Where this differs from the brief.**

1. The brief says both "one billing record per payer" with a quantity, and "one subscription per company". The
   second is built: a payer record, and a subscription record for each company.
2. There is no `demo` company. The four that exist (lisclare, vc-test and the two invented companies) are billed
   to nobody.
3. The brief says the billing record is written by the service only "like `tenant` and `member`". Those two can
   be written by signed-in people under their policies, so who-pays is guarded by its own trigger.
4. A line is not a record. It is an entry in `tracker_state.config.families`, leaving out `other` and `none`. A
   market is the company's one country; a second market cannot be made yet.
5. Five products, one for each price, where the brief says one product. An invoice line shows the product's
   name, and two lines both called "VeroContext" could not be told apart. Nothing exists in Stripe yet, so this
   costs nothing to change.
6. The page asks for a ticket and then follows a link to our route, in place of a form post. This page sends no
   referrer, and a browser then sends a form post with no origin, so the route could not check where it came from.
7. The webhook endpoint check needs read access to webhook endpoints, which the brief's key permissions do not
   list. Without it the check says the endpoint could not be checked and is not a fault.

**Tests.** `tools/test_billing.py` (limits, payment states, who may see what, the catalogue and the re-read with
a stand-in for Stripe) and `tools/test_billing_routes.py` (the routes as the worker calls them, against the real
database on the test company, with a stand-in for Stripe). The nightly self-test has a billing group that needs
no network and rolls back everything it sets.

**The line picker and adding to the plan (29 December, later).** At the foot of the Set-up page, "Lines followed
in depth" lists every line with a tick box. `deep_line` holds each choice with its history: unticking sets
`stopped_at` and keeps the row. A trigger refuses one more open choice than `entitlement.deep_lines`. A line ticked
in a month in which another was stopped starts on the first of the next month. An admin of the company or its
agency may tick (`setup_role`); anyone in the company may look.

Ticking one more than the plan holds offers the add-on, to the payer only and only while the plan is active, paid
up and not set to end. `POST /api/billing/upgrade` opens an operation as the caller and returns Stripe's own
preview: the monthly price and the amount due today. `POST /api/billing/upgrade/confirm` changes the subscription
with `proration_behavior=always_invoice` and `payment_behavior=pending_if_incomplete`, so Stripe does not apply
the change if the card fails; the page is then given Stripe's hosted invoice page. Both steps read the operation
back as the caller, so nobody else can see or confirm it. On success our copy and the limits are updated at once
and the line is ticked. A company billed to nobody is told to ask us; its limit is set with `billing.py limits`.

**Buying must be unmistakable (30 December).** A sandbox pass bought a second add-on by clicks landing in one
spot, so the purchase was rebuilt as a deliberate act. Ticking a line beyond the plan buys nothing; it offers to
show the price. The price opens in a dialog over the page: the line, the company, the monthly amount, today's
charge, what is got, and an acknowledgement that must be ticked before the pay button works. Cancel has the focus,
so Enter cancels. The pay button names the amount and the line. On the server, what was shown is stored when it is
shown; a confirmation without the acknowledgement, or naming other amounts, is refused before Stripe is called.
An offer lasts ten minutes and only one is open at a time. After an add-on is bought, another cannot be started
for that company for two minutes. Every purchase is kept with who confirmed it, when and what they were shown,
and listed on Billing under "Additions to your plan". A payment that did not go through stays on the picker with
Stripe's invoice link for a day. `tools/test_upgrade_dialog.py` checks the dialog in a browser.

**A cart, and "product lines" (30 December, later).** Adrian: adding should be a full cart, since someone may
want several at once, and the word is always "product lines". So buying and choosing are now two things. Under
the description, the payer has a button, "Add product lines to your subscription". It opens the cart: how many;
then Stripe's price for that many with the acknowledgement; then one payment. A cart of n is priced as packs of
three (`vc_deep_line_3`) with the rest single (`vc_deep_line`). It cannot hold more than the company has product
lines not yet covered. After paying, the payer ticks which product lines to follow. Ticking never buys anything:
beyond the plan it unticks itself and points to the button. This replaces the per-line offer described above.
Packs are worked out on what is being added, not on what the subscription already holds: two singles plus one
more stay three singles.

**While the payment is taken (30 December, later still).** Pressing pay turns the cart into "Processing..." and it
cannot be closed until Stripe answers. Paid: a large green circle with a white tick, held two seconds, then back to
the refreshed picker. Not paid: a red circle with an X, a link to Stripe's invoice page and a small X in the top
right corner to close; the picker behind is refreshed and keeps the unpaid notice.

**The picker lives on Prompt tracking (30 December, last).** Adrian: product lines are not known until the first
passes on a new company have run, so the picker does not belong on Set-up. It is now at the foot of the Prompt
tracking overview (`#/prompt-tracking/lines`), and Billing links there. When every product line is already followed
in depth it says so, since the cart cannot hold more than the company has.

**Not built yet.** Deep answer tracking itself: a ticked line is recorded and counted, but no larger question set
is made or run for it yet. A second market. Reducing the plan from our own page (cancelling is in Stripe's portal).
Nothing has been made in Stripe and no sandbox call has been sent, so the upgrade's behaviour with the flexible
billing mode is unproven.

## Sign-up: early access, the sign-up page and the free check (31 December 2026)

Brief: `signup/README.md`. Built in its order. **Every switch ships off** and is changed only on the server, on
Adrian's go for that step: `early_access_sequence`, `signup_open`, `signup_paid_open` (in `signup_settings`), and
`early_access_terms` for the homepage form (`site/switches.json`).

**Step 1, built.** Migration `20270106090000_signup_people.sql`, `tools/signup.py`, `app/signup.js`.

- `signup_person` is the one record of people: address, where they came from, the versions of the terms, privacy
  policy and wording they accepted, confirmed, unsubscribed, bounced. `signup_consent` keeps every submission as it
  was made. `consent_wording` holds the words shown, by version. No browser can read or write any of it.
- The two addresses on the homepage's old list were copied across marked `before_terms`. They are sent nothing.
  The old list is untouched.
- `signup_submit` decides everything about a submission: refused while the terms are not published
  (`terms_version` is null), without the acceptance, with out-of-date wording, and past the limits (3 a day for
  an address, 10 for a network; settings). The worker route `POST /api/early-access` on the app's worker only
  carries it. The route is on the app's worker, not the homepage's, so the database key stays in one place.
- `signup_due` is the one place that says who may be sent which email now. Nothing is due unless the switch is
  on, the terms are published, a sending and a reply address are set, and that email's newest approved version
  exists. An unconfirmed address gets the first email only; an unsubscribed, bounced or `before_terms` address
  gets nothing. Job kind `system.signup`, queued every ten minutes and only while the switch is on.
- The three emails are drafted by DeepSeek behind the fact gate from a list of facts in `tools/signup.py`
  (`email_copy`, by version). A draft is never sent; `signup.py approve` records Adrian's approval of one version.
  The confirm link, unsubscribe link, one-click headers and company footer are added by code.
- Confirming takes a button press on our page, so a mail scanner that opens links confirms nobody. Unsubscribing
  is the link itself, one click.
- The homepage form with the acceptance box is in `site/build.py` behind `early_access_terms`. Off, the build
  writes `index.html` byte for byte as before. `build.py --preview` writes `site/preview/early-access-terms.html`.
- System has a Sign-ups tab: switches, what is not ready, people by state, emails sent. Counts only.
- Tests: `tools/test_signup.py` (29), `app/test_signup_routes.mjs` (18), and a sign-up group in the self-test.

Differences from the brief, and things it conflicts with:

1. The app reads its tables as the signed-in person, so a member of a company can read every row of it. A
   free-check person therefore cannot be an ordinary member until they subscribe; their results come from one
   server function that returns counts and three rows.
2. "Only `accept_setup` writes a setting" (Set-up, above). A free check uses proposals nobody accepted. That is a
   separate path, marked not reviewed, open only to a free-check company.
3. "Then deleted" after 60 days conflicts with the billing rule that nothing is deleted. The setting and the list
   of checks that are due are built; the deletion is not.
4. The homepage today says "We use your email only to tell you when early access opens." The two people already
   on the list were promised that and nothing else.

**Step 2, built.** Migration `20270106100000_signup_page.sql`; `app/start.html`, `app/start.js`; routes in
`app/signup.js`.

- The page is at `app.verocontext.com/start`, not on verocontext.com: no change to the homepage's worker is
  needed to test it, no link leads to it, and it is marked not to be indexed. With both switches off it says
  sign-up is not open and points to early access. `?test=1` shows the form to the operator; the server still
  refuses every address not named in `signup_settings.test_addresses`.
- One form, two choices. `signup_submit` is asked twice: first to check (every rule, and the limits), then,
  after the worker has looked at the website, to record. A website that does not answer is refused.
- Free only: the email's domain must be the website's, or a subdomain either way. `signup_exception` is the
  operator's exception by hand, one address for one website.
- Paid: the record, then `/signup/pay/<ticket>`, which becomes a Stripe Checkout naming the sign-up record and
  no company. `signup_paid` makes the company the first time Stripe reports that subscription as active: billed
  to itself, the person invited as admin, with the Stripe customer we sent to Checkout or not at all. The same
  event twice, or several events for one payment, make one company. The sign-in link is sent once.
- A sign-in link is Supabase's own email (an invitation for a new address). An address ending `.test` or
  `.example` is never handed to a mail service.
- Tests: `tools/test_signup.py` (51), `app/test_signup_routes.mjs` (36).
- Not yet: nothing starts after a free sign-in or a paid company is made. That is step 3.

**Step 3, built: the free check in the job runner.** Migration `20270106110000_free_check.sql`; `tools/freecheck.py`.

- A free check is an ordinary company, `billed_to 'nobody'`, with a `free_check` row and its limits in the
  entitlements record (`source 'free_check'`). The limits are copied from `signup_settings` when the check is made.
- It is seven jobs in one chain, `free.scan` to `free.finish`, each a stage the person sees.
- **Nothing else runs.** `freecheck.guard` is called by `jobs.run_job` before every handler: for a free check that
  has not subscribed, any job that is not `free.*` is refused. `tick` queues no schedule for one, and the cron
  worker for outside sources skips it.
- **The cost stop is a real stop**, checked before each stage against every recorded charge for the company. At
  or past it no further stage starts, the check is marked `stopped`, and the operator is told once. The fact
  check is also sized to fit: no more facts are sent for checking than fit under what is left.
- **The page limit is applied twice**: the scanner is asked for no more (`scan.py --pick` chooses which pages: the
  home page, then pages about what is sold and the company, news and legal pages last), and what comes back is
  cut to the limit before a document is stored.
- **Proposals are used unreviewed.** `accept_setup` is now a thin wrapper over `use_setup`, which a free check
  calls with state `unreviewed`: the same settings are written, nobody is recorded as having decided, and nothing
  further is queued. Product names the reader found are made active and marked `unreviewed`. The outside sites
  AI answers cite most are followed without a person choosing them, up to `free_outside_pages`.
- One check per website (`free_check_one_per_website`); a website that is already a customer's is refused. Past
  `free_checks_day` the check is queued for the first day with room.
- Two settings were added as proposals: `free_products` [8] and `free_outside_pages` [12].
- A fault fixed on the way: `cost_line` counted a website re-scan's reading cost twice.

**Step 4, built: results and subscribing.** Migration `20270106120000_free_results.sql`.

- The person on a free check is **not a member** of the company, so row-level security gives them nothing.
  Everything they see comes from `free_check_mine()`: stages as a name and a state, and for each kind its true
  count and at most `rows` rows (never more than ten, whatever the setting). The blurred rows are placeholders
  drawn by the page. Their first call, signed in from the emailed link, is what starts the check.
- "Checked against its source" is our second reading agreeing; "not yet checked" is no second reading. A fact
  whose second reading failed is in neither list. The word "verified" is not used.
- The subscribe button gets a ticket (`free_check_subscribe`) for the same Checkout as the paid choice. On payment
  `signup_paid` turns the free check into the account: billed to itself, the person invited as admin, held
  searches switched on, unreviewed proposals set back to `proposed`, and one `truth.rescan` queued, which reads
  only pages not already held.
- The two notices (`results_first`, `results_done`) are drafted by DeepSeek behind the fact gate and sent only
  when `free_emails` is on, the wording is approved and a sending address is set. They ship off.
- System, Sign-ups tab: the list of free checks (`free_checks()`). Help entry `free-check`.
- Tests: `tools/test_freecheck.py`, `tools/test_free_page.py`, both run by the self-test's sign-up group.
- Not built: deleting a free check after its kept-until date. The date is recorded and listed; nothing is deleted.
- A new paying company has one `truth.rescan` queued and no schedules: schedules are still added by the operator.

## Sign-up: a first finding, visible failure, the return link (31 December 2026)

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

Tables: `free_quick`, `quick_day`, `stage_time`, `stall_item`, `signup_return`. Migrations `20270109090000`, `20270109100000`, `20270109110000`. Tools: `quick.py`, `stalls.py`, and `signup.py line | returns`. Cron: `quick.py loop` and `stalls.py run` each minute, `signup.py returns` every five. Full detail in `signup/README.md`.

## Draft forum replies (30 December 2026)

Adrian's decisions: a draft is written only for a conversation a person picks; no product names unless the
company says so, as a rule kept per company per forum, off by default, which the person can change for the one
draft; the line saying who is writing is always in the company's first reply in a conversation, names no role, and
the company can edit it; the agency can ask for a draft. The software never posts.

- Migration `20270107090000_reply_drafts.sql`. `community.reply_names_products` (false) is the per-company,
  per-forum rule. The opening line is `tenant.settings.replies.disclosure`, defaulting to "I work for NAME."
  (`reply_disclosure`, `reply_disclosure_set`: the company only).
- `reply_request(thread, names_products, remember)` makes a `draft_reply` row in state `writing` and queues one
  `replies.draft` job. A person at the company who may engage, or its agency, may ask, edit (`reply_save`) and
  discard (`reply_discard`). Only a person at the company records it as posted (`reply_posted`), which also marks
  the conversation Replied. A forum whose rules prohibit company posts gets no draft.
- `tools/replies.py`: the writer is offered the company's accepted, public facts only, found by the words of the
  question. DeepSeek writes; each sentence stands alone and must cite a fact, with every figure in that fact, or it
  is dropped. If the writer says the facts do not answer the question, or fewer than two sentences survive, no
  draft is written and the page says why. A draft that names a product or carries a link when it may not is thrown
  away. No draft carries a web address. Forum rules are read from the company's own `community` row.
- App: Forum list, Draft a reply on each conversation. Help: the Forum list entry.
- Tests: `tools/test_replies.py` (23 rules in a rolled-back transaction; `--browser` runs one real draft on the
  self-test company). `python3 tools/replies.py trial COMPANY N --confirm` prints drafts and stores nothing.
- Measured on Lisclare's top-ranked conversations: about one in five gets a draft; most are refused because the
  facts do not answer what was asked. A draft costs well under one cent.
- Not built: choosing facts by meaning rather than by words; a second judge on the draft, as the guidance pages
  have; the list of forums with their product rule in one place (it is set from the draft window).

## Homepage, version 4 (30 December 2026): built behind a switch, not deployed

- `site/switches.json` `homepage_v4` (false). Off: `site/build.py` writes `index.html` exactly as before. `--preview`
  writes `site/preview/homepage-v4.html` and `homepage-v4-terms.html` (the early-access form with acceptance) and
  never touches `index.html`. On: `index.html` is the new page, with the form `early_access_terms` selects.
- `site/home_v4.py` builds the page. Every reader-visible string comes from `site/homepage-copy-draft.json` or from
  the invented company in `fixture/demo/`. No copy is typed into the builder. A missing string stops the build.
- `site/copy_fill.py` asks DeepSeek for a string the file lacks, from fact fragments, with the humanizer's rules,
  checks it, and records its key under `_added_by_deepseek`. Strings given in Adrian's brief are under
  `_from_brief`; the early-access form's existing wording is under `_carried_over`.
- With the acceptance form on, `cta_body_with_sequence` and `hero_note_with_sequence` replace the lines that
  promise one note, and the form's own wording replaces `cta_note`.
- `tools/test_homepage.py` checks the rendered previews in a browser.

## Cross-customer learning: the data layer (30 December 2026)

What is stored so that answers can be compared across companies, and one operator page. No dashboard yet.
Nothing from it is shown to a customer, published or exported without Adrian's go.

**Two layers.**
- Detail, per company: `learn_tag`, `learn_correction`, `learn_event`, `learn_reading`, `learn_reading_question`,
  `reply_outcome`. Row-level security lets `platform_admin` read and nobody else, a company's own people included.
  Every table cascades from `tenant`, so the detail goes when the company goes.
- Anonymised totals: `learn_total`. Counts by month, trade, assistant, kind of fact and cause. No company id, no
  name, no text. Each row carries its answers and its companies. Built once a day by job `system.learning` for the
  open months (this one and last); a closed month is never rebuilt. `learn_total_left` holds the counts of a company
  removed during an open month, so the next build keeps them.

**The lists, one for every company:** `learn_list` (trade, fact_kind, cause). `tenant.kind` is real, test, demo or
fixture; only real companies that are not free checks and not switched out (`tenant.learn_exclude`) count
(`learn_counts`). Lisclare is real.

**Append-only.** A tag, verdict or cause is one row in `learn_tag` with who gave it (model, rule or person), the
model, the prompt version and a confidence. `learn_tag_add` writes a correction as a new row whose `supersedes`
points at the old one; `learn_tag_now` is what stands. Updates are refused by trigger. `answer_run.verdict` stays
as the scorer wrote it; a person's override lives in `learn_tag`, and the totals read the standing value.

**Who tags.** `tools/learn.py`, job `learn.tag`, Haiku, through the job's spending check and the spend log.
Kind of fact: the company's attribute names are sorted once, and only facts under a mixed attribute are read one
by one. Cause: rules first from `fact_conflict` and `external_conflict` (the tag links the conflict row), then the
model for name collision and record-may-be-wrong; everything else is unknown. `learning_settings.auto_tag` is off:
tagging is run by hand per company until Adrian says otherwise. The scorer in `answers.py` now asks for a
confidence (prompt `score-2`; the rules a verdict is given by did not change).

**The timeline.** Triggers write `learn_event` when a page is placed, a contradiction is settled, an outside
contradiction is decided, an accepted fact changes, or a reply is marked posted. A trigger fault never stops the
write it watches.

**Comparison groups.** `learn_reading_make` stores a before-and-after reading only when it has questions a change
touched and questions nothing touched. `learn_reading_result` always returns both.

**Replies.** `reply_outcome`: posted as written, posted after editing (with the share of words changed, from
`draft_reply.written_body`), not used, removed, drew a response. From the person, or from the comment counts the
tracker already reads. No new contact with any forum.

**Corrections.** `learn_correction`: a proposed fact approved, edited or rejected by a person, and each override.

**Free checks.** `free_check_benchmark`: counts and a date per finished check, no site, kept after the check goes.

**Forums.** `forum_rules` was already one row a forum, tied to no company. `forum_trade` adds the trades it serves.
`community` stays per company: it is that company's watch list and its product-naming rule.

**Limits.** `learning_settings.pool_text` is off and nothing reads it: one company's text is never pooled with
another's. No share is shown for a cell under 5 companies or 200 answers (`learn_share`).

**The page.** System, tab Learning (`learning_page()`), operator only, with a Help entry only the operator sees.

**Tests.** `tools/test_learning.py` (rules in a rolled-back transaction; `--browser` for the page).

## YouTube transcripts (2 January 2027)

Off until Adrian creates a Google client and turns `youtube_settings.open` on. With no client the route answers
"not switched on" and nothing can be connected.

**The route.** The channel's owner signs in with Google and grants access; we then read through the YouTube Data
API. Nothing is scraped. On Sources a person who may change the company's sources saves the channel's address and
presses Connect with Google. The database gives a one-time word (kept only as a hash, good for ten minutes and one
use), the worker (`app/youtube.js`) sends them to Google with it, and on return exchanges Google's code, checks the
Google account owns the channel that was saved, and hands the permission to the database. If they signed in as a
different channel, or the account has no channel, or Google did not give a lasting permission, nothing is stored
and the permission is handed straight back to Google.

**What is asked of Google.** One scope, `youtube.force-ssl`. Google offers no read-only scope for caption tracks,
so its consent page says we can "see, edit and delete" videos and captions. The Sources panel and Help say this
before the person goes, and say we only read. The code makes three kinds of call and no other: list the channel's
uploads, list a video's caption tracks, fetch one track.

**Where the permission is kept.** The refresh token is in the database's vault, encrypted. `source_grant` holds
only the vault id. No browser role can read `source_grant`, the vault, or the connect table. Removing the channel
or disconnecting destroys the token, and on disconnect Google is told to revoke it.

**What is read** (`tools/youtube.py`, job `youtube.read`, once a day per company with a connected channel, and at
once after connecting):
- Public videos only. Private and unlisted videos are listed as not read and their captions are never asked for.
  A video later made private or taken down has its transcript retired.
- A caption track written by a person is preferred to one YouTube made from the sound. Which it was is recorded
  per video and the screen says how many are machine-made, because those can mishear names and figures.
- Every transcript passes the upload screen (`tools/screen.py`) before it is stored. One that trips it is held and
  its text kept nowhere.
- A transcript is a document of kind `video`, type "Video transcript", origin "YouTube", with the video's address.
  Paragraphs start with the time they were said. New and changed transcripts are read for facts by the same steps
  as a changed page, under the company's daily cap and plan.
- Changed captions replace the text in the same document. Unchanged ones are looked at again after
  `recheck_days` and not fetched.

**Limits, all settings in `youtube_settings`.** Google gives the whole project 10,000 units a day. A transcript
costs 250 (50 to list the tracks, 200 to fetch one), so about 32 transcripts a day across every customer on the
default budget of [8,000]. One company's run reads at most [10] videos, newest first. When the day's budget is
used the rest wait and the screen says so; nothing is marked failed. A higher quota is a request to Google.
The API is free, so there is no spend-log line and no entry in `balances.SERVICES`; units are in `youtube_quota`.

**Not built or not verified.** No real Google sign-in has been made: every test stands in for Google. Transcripts
in a language other than English are read as they are. A fact from a machine-made transcript is not marked
differently from one a person wrote. Old-style `/c/name` channel addresses cannot be matched and are refused.
Google must verify the app before people outside the test list can connect without a warning screen.

Tests: `tools/test_youtube.py` (rules, on the fixtures), `app/test_youtube_routes.mjs` (the worker),
`tools/test_youtube_pages.py` (the rendered Sources panel and Help).
