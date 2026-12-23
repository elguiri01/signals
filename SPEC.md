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

Built so far: website pages (`tools/scan.py`) and PDF text. Not built: fetching PDFs from the site, YouTube
transcripts, an upload screen, the three storage connections. The schema's `doc_kind` has page, pdf, upload and note; a video transcript needs a
kind of its own before it is loaded.

## Documents we should not touch (2026-12-23)

Adrian: "Very important that we have rules about documents we accidentally discover that we shouldn't touch, such
as financial information or client info." The rules below are a first draft for his review; none is built.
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
- **An agency person cannot answer a question.** Nor verify a fact, approve or publish an article, or be recorded
  as having replied on a forum. They can sort threads and tune the tracker. "Verified by the company" has to mean
  the company. The database enforces this, including for our own workers.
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

## Not decided

- Payment provider and prices.
- Whether a company may leave or change its agency itself (today only the service can change it).
- Whether an agency person may see a company's billing when the company pays.
- A "do not publish" flag on facts a company wants kept internal.
