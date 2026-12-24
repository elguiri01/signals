# Schema

The system of record for the product, written 2026-12-22. PostgreSQL, intended for Supabase.
Dry-run against the project database on 2026-12-22 (PostgreSQL 17): all three files applied in one rolled-back transaction, and the three rules below were tested with sample rows.

| file | holds | needs |
|---|---|---|
| `migrations/20261222120000_core.sql` | tenants, documents, entities, pain points, the truth database, facts, articles, publications, communities, threads, marks, rules, drafts, recommendations | plain PostgreSQL 15+ |
| `migrations/20261222120100_search.sql` | passages and embeddings for finding facts | pgvector |
| `migrations/20261222120200_row_level_security.sql` | who can see and change what | Supabase auth |

## The nine parts, and where each lives

1. Scrape the site and its PDFs: `document`, `chunk`
2. Entities and pain points: `entity`, `entity_alias`, `pain_point`, `entity_pain_point`
3. Knowledge base: `fact`, `fact_source`, `fact_conflict`, `article`, `article_fact`
4. Truth database: `question`, `question_link`, `answer`
5. llms.txt and llm-info: `publication`
6. Where customers talk: `community`
7. What they say: `thread`, `thread_entity`, `mark`, `relevance_rule`
8. Drafted replies: `draft_reply`, `draft_fact`
9. Content recommendations: `recommendation`, `recommendation_thread`

## The idea the rest hangs on

The unit of knowledge is a **fact**: one checkable statement, tied to an entity or a pain point, resting on
a source. A source is either a document the company published or an answer one of its people gave. Articles,
drafted replies and the published context layer are assembled from facts, never written free-hand, so a
correction made once reaches everything built on it.

## A real case, walked through

Lisclare's manual and brochure give the Dali Eco as 218 cm long. The website says 216.

1. The scrape stores three `document` rows. Extraction writes two `fact` rows for the Dali Eco `entity`,
   attribute `length_overall`, values 218 and 216, each with a `fact_source` naming its document and page.
2. Two facts with the same entity and attribute and different values raise a `fact_conflict`, which opens a
   `question` of origin `conflict`: "Is the Dali Eco 218 or 216 cm long overall?", linked to the entity.
3. Someone at Lisclare answers. The `answer` is kept verbatim with their name. The fact it supports gains a
   second `fact_source` pointing at the answer and becomes `verified`; the other becomes `retired`.
4. A `recommendation` of kind `correct_page` is raised against the page that had the wrong figure.
5. Any `article` built on the retired fact was marked `stale` by trigger the moment its status changed.
6. A forum thread asking whether the bed fits a 2.5 m room can now get a `draft_reply` built from verified
   facts only, and `draft_fact` records which.

## Decisions taken here that are worth challenging

- **Every foreign key carries `tenant_id`.** More typing, but one client's row cannot reference another's
  even if application code is wrong.
- **Only the first post of a thread is stored.** Enough to read the question; avoids holding other people's
  conversations wholesale.
- **Nothing records software posting.** A reply is `posted` only with the name of the person who posted it.
- **Themes are called pain points here.** `tenant.json` and `threads.db` still say theme.
- **Embeddings are in a separate file** with a placeholder width, because no embedding model is chosen.

## Not covered yet

Billing and plans, an audit log of who changed what, per-role write rules in the database, and the import
from `threads.db`, `tenant.json` and `learned/lisclare.json`.

## Accounts (migration 20261223100000)

`agency` and `agency_member` sit above `tenant` (a company); `tenant.agency_id` is null for a company that signed
up on its own. `member` no longer has a role: it has `is_admin` and four switches (`can_answer`, `can_verify`,
`can_engage`, `can_approve`). `invite` holds an address and the access it will get; `accept_invites()` turns open
invitations into memberships when that person signs in with a confirmed address.

The rules are triggers, so they bind the service role too: an answer, a verified fact, an approved article, a
publication and a posted reply each need a company member with the matching switch, and when someone is signed in
the name recorded must be their own. An agency's person can never be a member of a company it looks after.
`tools/test_accounts.py` tries 54 cases on the real database and rolls back. `tools/accounts.py` creates agencies
and invitations from the droplet.

## Verification policy (migrations 20261224090000, 20261224120000, 20261224120100)

- `tenant.verify_preset` (light, standard, strict, advanced) and five settings a trigger fixes for the named
  presets: `accept_statements`, `accept_specifications`, `accept_other`, `confirmations_needed` (1 or 2),
  `agency_may_confirm`.
- `fact.kind` (company_statement, specification, external, other; null until classified by
  `tools/truth.py classify`). `fact.status` gains `accepted`. `fact.accepted_at`, `fact.agency_confirmed_by`,
  `fact.on_word_of`. A verified fact names a company member, or an agency person plus whose word.
- `fact_confirmation` holds one row per person per fact, so a strict company can ask for two.
- `answer.answered_by` may be null when `recorded_by_agency` and `on_word_of` are set.
- `may_act(tenant, user, perm)` returns member, agency or null. The agency counts only when the company allows it.
- Functions, all security definer, callable only when signed in (or by the service):
  `apply_policy(tenant)`, `confirm_fact(fact, on_word_of)`, `unconfirm_fact(fact)`,
  `resolve_conflict(conflict, choice, note, on_word_of)`.
- A fact becomes `accepted` only inside `apply_policy`; a direct update is refused by trigger.
- Tests: `tools/test_settle.py` (27 cases), `tools/test_accounts.py` (54), all rolled back.
