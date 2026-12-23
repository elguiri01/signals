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

Built so far: website pages (`tools/scan.py`) and PDF text. Not built: fetching PDFs from the site, YouTube
transcripts, an upload screen. The schema's `doc_kind` has page, pdf, upload and note; a video transcript needs a
kind of its own before it is loaded.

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
