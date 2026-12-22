-- 001_core.sql -- the system of record for the product. Plain PostgreSQL 15+, no extensions.
-- Parts of the product each block serves are numbered as in README.md.
--
-- Three rules the tables enforce rather than leave to the app:
--   1. Every row belongs to one tenant, and every foreign key carries tenant_id, so a row in one client's
--      data cannot point at a row in another's.
--   2. A fact cannot be marked verified unless it rests on a source: a document the client published, or an
--      answer the client gave.
--   3. Nothing here records software posting to a forum. A draft reply ends as "posted" only with the name
--      of the person who posted it.
--
-- Dry-run against the project database on 2026-12-22 (PostgreSQL 17) before first deploy.

create type member_role      as enum ('owner', 'editor', 'answerer', 'viewer');
create type doc_kind         as enum ('page', 'pdf', 'upload', 'note');
create type entity_kind      as enum ('product', 'range', 'brand', 'organisation', 'scheme', 'condition', 'concept');
create type entity_relation  as enum ('own', 'supplied', 'competitor', 'other');
create type review_status    as enum ('proposed', 'active', 'merged', 'rejected');
create type coverage_level   as enum ('unknown', 'none', 'thin', 'covered');
create type fact_status      as enum ('draft', 'verified', 'disputed', 'retired');
create type question_origin  as enum ('conflict', 'gap', 'thread', 'onboarding', 'staff');
create type question_status  as enum ('open', 'asked', 'answered', 'declined', 'stale');
create type answer_status    as enum ('given', 'approved', 'superseded');
create type article_status   as enum ('draft', 'approved', 'published', 'stale');
create type publication_kind as enum ('llms_txt', 'llm_info', 'kb_page', 'kb_json');
create type access_kind      as enum ('feed', 'api', 'search', 'refused');
create type screen_verdict   as enum ('keep', 'drop');
create type mark_status      as enum ('commented', 'not_relevant', 'relevant');
create type rule_kind        as enum ('community', 'pattern', 'guidance');
create type draft_status     as enum ('draft', 'approved', 'posted', 'discarded');
create type rec_kind         as enum ('new_page', 'add_to_page', 'correct_page');
create type rec_status       as enum ('proposed', 'accepted', 'done', 'rejected');

-- ------------------------------------------------------------------ tenancy

create table tenant (
  id          uuid primary key default gen_random_uuid(),
  slug        text not null unique check (slug ~ '^[a-z0-9-]{2,40}$'),
  name        text not null,
  describes   text not null default '',            -- one sentence: what the company sells and to whom
  region      text not null default '',
  own_domain  text not null default '',
  settings    jsonb not null default '{}',         -- caps, schedules, alert recipients
  created_at  timestamptz not null default now()
);

-- user_id is the login provider's user id (auth.users.id on Supabase). No FK here so this file stays portable.
create table member (
  tenant_id   uuid not null references tenant on delete cascade,
  user_id     uuid not null,
  role        member_role not null default 'viewer',
  display_name text not null default '',
  added_at    timestamptz not null default now(),
  primary key (tenant_id, user_id)
);

-- ------------------------------------------------- part 1: what the company has published

create table document (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant on delete cascade,
  kind         doc_kind not null,
  url          text,                                -- null for an upload or a note
  title        text not null default '',
  storage_path text,                                -- the original file in object storage, for a PDF or upload
  content_hash text,                                -- of the extracted text; a change re-opens the facts drawn from it
  body         text not null default '',            -- extracted text
  fetched_at   timestamptz,
  gone_at      timestamptz,                         -- the page stopped resolving; facts resting only on it are flagged
  unique (tenant_id, id),
  unique (tenant_id, url)
);

-- ------------------------------------------- part 2: entities and pain points

create table entity (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant on delete cascade,
  kind         entity_kind not null,
  relation     entity_relation not null default 'other',
  name         text not null,
  slug         text not null,
  parent_id    uuid,                                -- a product's range, a range's brand
  wikidata_qid text check (wikidata_qid ~ '^Q[0-9]+$'),
  status       review_status not null default 'proposed',
  merged_into  uuid,
  attributes   jsonb not null default '{}',         -- display only; anything stated as true belongs in fact
  created_at   timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, slug),
  foreign key (tenant_id, parent_id)   references entity (tenant_id, id),
  foreign key (tenant_id, merged_into) references entity (tenant_id, id),
  check (status <> 'merged' or merged_into is not null)
);

create table entity_alias (
  tenant_id  uuid not null,
  entity_id  uuid not null,
  alias      text not null,
  primary key (tenant_id, entity_id, alias),
  foreign key (tenant_id, entity_id) references entity (tenant_id, id) on delete cascade
);
create index entity_alias_lookup on entity_alias (tenant_id, lower(alias));

-- What the tracker calls a theme: a difficulty customers have, in their words, that the company can speak to.
create table pain_point (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant on delete cascade,
  slug         text not null,
  name         text not null,
  description  text not null default '',
  coverage     coverage_level not null default 'unknown',   -- how well the company's own site answers it today
  status       review_status not null default 'proposed',
  merged_into  uuid,
  created_at   timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, slug),
  foreign key (tenant_id, merged_into) references pain_point (tenant_id, id),
  check (status <> 'merged' or merged_into is not null)
);

create table entity_pain_point (
  tenant_id     uuid not null,
  entity_id     uuid not null,
  pain_point_id uuid not null,
  primary key (tenant_id, entity_id, pain_point_id),
  foreign key (tenant_id, entity_id)     references entity (tenant_id, id) on delete cascade,
  foreign key (tenant_id, pain_point_id) references pain_point (tenant_id, id) on delete cascade
);

-- ------------------------------------------------------- part 4: the truth database
-- Declared before fact because a fact may rest on an answer.

create table question (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant on delete cascade,
  body         text not null,                       -- the question as put to the company
  why_asked    text not null default '',            -- what answering it unlocks, shown to the person asked
  origin       question_origin not null,
  status       question_status not null default 'open',
  priority     smallint not null default 2 check (priority between 1 and 3),
  assigned_to  uuid,                                -- member.user_id
  asked_at     timestamptz,
  created_at   timestamptz not null default now(),
  unique (tenant_id, id),
  foreign key (tenant_id, assigned_to) references member (tenant_id, user_id)
);
create index question_open on question (tenant_id, priority, created_at) where status in ('open', 'asked');

create table answer (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null,
  question_id  uuid not null,
  body         text not null,                       -- verbatim, as the person gave it
  answered_by  uuid not null,                       -- member.user_id: an answer always has a named person
  answered_at  timestamptz not null default now(),
  status       answer_status not null default 'given',
  supersedes   uuid,
  unique (tenant_id, id),
  foreign key (tenant_id, question_id) references question (tenant_id, id) on delete cascade,
  foreign key (tenant_id, answered_by) references member (tenant_id, user_id),
  foreign key (tenant_id, supersedes)  references answer (tenant_id, id)
);

-- ------------------------------------------------------ part 3: the knowledge base
-- A fact is one checkable statement. Articles are assembled from facts, so a corrected fact can flag every
-- article and every drafted reply that used it.

create table fact (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references tenant on delete cascade,
  entity_id     uuid,
  pain_point_id uuid,
  statement     text not null,                      -- "The Dali Eco is 218 cm long overall."
  attribute     text,                               -- optional machine key, e.g. 'length_overall'
  value_num     numeric,
  unit          text,
  status        fact_status not null default 'draft',
  verified_by   uuid,
  verified_at   timestamptz,
  review_after  date,                               -- prices, lead times and standards go out of date
  created_at    timestamptz not null default now(),
  unique (tenant_id, id),
  foreign key (tenant_id, entity_id)     references entity (tenant_id, id),
  foreign key (tenant_id, pain_point_id) references pain_point (tenant_id, id),
  foreign key (tenant_id, verified_by)   references member (tenant_id, user_id),
  check (entity_id is not null or pain_point_id is not null),
  check (status <> 'verified' or (verified_by is not null and verified_at is not null))
);
create index fact_by_entity on fact (tenant_id, entity_id, attribute);

create table fact_source (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  fact_id     uuid not null,
  document_id uuid,
  answer_id   uuid,
  locator     text not null default '',             -- page number, heading or table cell
  quote       text not null default '',             -- the words relied on, short
  foreign key (tenant_id, fact_id)     references fact (tenant_id, id) on delete cascade,
  foreign key (tenant_id, document_id) references document (tenant_id, id),
  foreign key (tenant_id, answer_id)   references answer (tenant_id, id),
  check ((document_id is null) <> (answer_id is null))
);
create index fact_source_fact on fact_source (tenant_id, fact_id);

-- Rule 2. Deferred so a fact and its first source can be written in one transaction.
create function fact_needs_source() returns trigger language plpgsql as $$
begin
  if new.status = 'verified' and not exists
     (select 1 from fact_source s where s.tenant_id = new.tenant_id and s.fact_id = new.id) then
    raise exception 'fact % cannot be verified without a source', new.id;
  end if;
  return null;
end $$;
create constraint trigger fact_needs_source after insert or update of status on fact
  deferrable initially deferred for each row execute function fact_needs_source();

-- Two sources that disagree. Each conflict should raise one question; the answer settles which fact stands.
create table fact_conflict (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  fact_a      uuid not null,
  fact_b      uuid not null,
  note        text not null default '',
  question_id uuid,
  resolved_at timestamptz,
  foreign key (tenant_id, fact_a)      references fact (tenant_id, id) on delete cascade,
  foreign key (tenant_id, fact_b)      references fact (tenant_id, id) on delete cascade,
  foreign key (tenant_id, question_id) references question (tenant_id, id),
  check (fact_a <> fact_b)
);

-- What a question is about. A question may touch several things; each row names exactly one.
create table question_link (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null,
  question_id   uuid not null,
  entity_id     uuid,
  pain_point_id uuid,
  fact_id       uuid,
  thread_id     uuid,                               -- FK added below, once thread exists
  foreign key (tenant_id, question_id)   references question (tenant_id, id) on delete cascade,
  foreign key (tenant_id, entity_id)     references entity (tenant_id, id),
  foreign key (tenant_id, pain_point_id) references pain_point (tenant_id, id),
  foreign key (tenant_id, fact_id)       references fact (tenant_id, id),
  check (num_nonnulls(entity_id, pain_point_id, fact_id, thread_id) = 1)
);
create index question_link_q on question_link (tenant_id, question_id);

create table article (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references tenant on delete cascade,
  entity_id     uuid,
  pain_point_id uuid,
  slug          text not null,
  title         text not null,
  body_md       text not null default '',
  status        article_status not null default 'draft',
  version       integer not null default 1,
  approved_by   uuid,
  updated_at    timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, slug),
  foreign key (tenant_id, entity_id)     references entity (tenant_id, id),
  foreign key (tenant_id, pain_point_id) references pain_point (tenant_id, id),
  foreign key (tenant_id, approved_by)   references member (tenant_id, user_id),
  check (status not in ('approved', 'published') or approved_by is not null)
);

create table article_fact (
  tenant_id  uuid not null,
  article_id uuid not null,
  fact_id    uuid not null,
  primary key (tenant_id, article_id, fact_id),
  foreign key (tenant_id, article_id) references article (tenant_id, id) on delete cascade,
  foreign key (tenant_id, fact_id)    references fact (tenant_id, id)
);

-- A fact that stops being verified marks every published article built on it as stale.
create function fact_change_stales_articles() returns trigger language plpgsql as $$
begin
  if old.status = 'verified' and (new.status <> 'verified' or new.statement <> old.statement) then
    update article a set status = 'stale', updated_at = now()
     where a.tenant_id = new.tenant_id and a.status in ('approved', 'published')
       and exists (select 1 from article_fact af
                    where af.tenant_id = a.tenant_id and af.article_id = a.id and af.fact_id = new.id);
  end if;
  return null;
end $$;
create trigger fact_change_stales_articles after update on fact
  for each row execute function fact_change_stales_articles();

-- ------------------------------------------------ part 5: what has been published, and when

create table publication (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant on delete cascade,
  kind         publication_kind not null,
  path         text not null,                       -- /llms.txt, /llm-info/, /kb/<slug>
  article_id   uuid,
  content_hash text not null,
  published_by uuid not null,
  published_at timestamptz not null default now(),
  foreign key (tenant_id, article_id)   references article (tenant_id, id),
  foreign key (tenant_id, published_by) references member (tenant_id, user_id)
);
create index publication_latest on publication (tenant_id, path, published_at desc);

-- --------------------------------------- parts 6 and 7: where customers talk, and what they say

create table community (
  id         uuid primary key default gen_random_uuid(),
  tenant_id  uuid not null references tenant on delete cascade,
  place      text not null,                         -- forum.example.org, reddit.com/r/name
  access     access_kind not null,
  feed_url   text,
  watched    boolean not null default false,        -- a person decides; discovery only proposes
  found_by   text not null default '',
  unique (tenant_id, id),
  unique (tenant_id, place)
);

create table thread (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references tenant on delete cascade,
  community_id  uuid not null,
  url           text not null,
  title         text not null default '',
  excerpt       text not null default '',           -- first post only; we do not store whole threads
  first_post    date,
  last_post     date,
  closed        boolean not null default false,
  question      text not null default '',           -- what the person is asking, as read
  pain          text not null default '',           -- the difficulty behind it, as read
  pain_point_id uuid,
  answered      text not null default 'unknown' check (answered in ('yes', 'partly', 'no', 'unknown')),
  has_error     boolean not null default false,     -- a reply states something a verified fact contradicts
  verdict       screen_verdict,
  drop_reason   text not null default '',
  first_seen    timestamptz not null default now(),
  unique (tenant_id, id),
  unique (tenant_id, url),
  foreign key (tenant_id, community_id)  references community (tenant_id, id),
  foreign key (tenant_id, pain_point_id) references pain_point (tenant_id, id)
);
create index thread_open on thread (tenant_id, last_post desc) where verdict = 'keep' and not closed;

alter table question_link add foreign key (tenant_id, thread_id) references thread (tenant_id, id);

create table thread_entity (
  tenant_id uuid not null,
  thread_id uuid not null,
  entity_id uuid not null,
  primary key (tenant_id, thread_id, entity_id),
  foreign key (tenant_id, thread_id) references thread (tenant_id, id) on delete cascade,
  foreign key (tenant_id, entity_id) references entity (tenant_id, id) on delete cascade
);

-- One current mark per thread. The history of marks is the examples the screen learns from.
create table mark (
  tenant_id uuid not null,
  thread_id uuid not null,
  status    mark_status not null,
  reason    text not null default '',
  note      text not null default '',
  marked_by uuid not null,
  marked_at timestamptz not null default now(),
  primary key (tenant_id, thread_id),
  foreign key (tenant_id, thread_id) references thread (tenant_id, id) on delete cascade,
  foreign key (tenant_id, marked_by) references member (tenant_id, user_id),
  check (status <> 'not_relevant' or reason <> '')
);

create table relevance_rule (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null references tenant on delete cascade,
  kind        rule_kind not null,
  value       text not null,
  why         text not null default '',
  status      review_status not null default 'proposed',
  marks_behind  integer not null default 0,
  would_remove  integer not null default 0,
  decided_by  uuid,
  decided_at  timestamptz,
  created_at  timestamptz not null default now(),
  unique (tenant_id, kind, value),
  foreign key (tenant_id, decided_by) references member (tenant_id, user_id),
  check (status = 'proposed' or decided_by is not null)
);

-- -------------------------------------------------------------- part 8: drafted replies

create table draft_reply (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  thread_id   uuid not null,
  body        text not null,
  status      draft_status not null default 'draft',
  posted_by   uuid,                                 -- the person who posted it, under their own name
  posted_at   timestamptz,
  created_at  timestamptz not null default now(),
  unique (tenant_id, id),
  foreign key (tenant_id, thread_id) references thread (tenant_id, id) on delete cascade,
  foreign key (tenant_id, posted_by) references member (tenant_id, user_id),
  check (status <> 'posted' or (posted_by is not null and posted_at is not null))        -- rule 3
);

-- A draft may only be built from verified facts; the app refuses otherwise, and this records which.
create table draft_fact (
  tenant_id uuid not null,
  draft_id  uuid not null,
  fact_id   uuid not null,
  primary key (tenant_id, draft_id, fact_id),
  foreign key (tenant_id, draft_id) references draft_reply (tenant_id, id) on delete cascade,
  foreign key (tenant_id, fact_id)  references fact (tenant_id, id)
);

-- ------------------------------------------ part 9: what the site should say that it does not

create table recommendation (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references tenant on delete cascade,
  kind          rec_kind not null,
  title         text not null,
  target_url    text,                               -- null for a new page
  rationale     text not null default '',
  pain_point_id uuid,
  status        rec_status not null default 'proposed',
  created_at    timestamptz not null default now(),
  unique (tenant_id, id),
  foreign key (tenant_id, pain_point_id) references pain_point (tenant_id, id)
);

create table recommendation_thread (
  tenant_id         uuid not null,
  recommendation_id uuid not null,
  thread_id         uuid not null,
  primary key (tenant_id, recommendation_id, thread_id),
  foreign key (tenant_id, recommendation_id) references recommendation (tenant_id, id) on delete cascade,
  foreign key (tenant_id, thread_id)         references thread (tenant_id, id) on delete cascade
);

-- ----------------------------------------------------------------------- run log

create table job_run (
  id         bigint generated always as identity primary key,
  tenant_id  uuid references tenant on delete cascade,
  step       text not null,
  n          integer not null default 0,
  spent_usd  numeric(10, 4) not null default 0,
  problems   jsonb not null default '[]',
  ran_at     timestamptz not null default now()
);
create index job_run_recent on job_run (tenant_id, ran_at desc);

-- Rule 2, the other way in: the last source cannot be taken from under a verified fact.
create function fact_source_keep_one() returns trigger language plpgsql as $$
begin
  if exists (select 1 from fact f where f.tenant_id = old.tenant_id and f.id = old.fact_id and f.status = 'verified')
     and not exists (select 1 from fact_source s where s.tenant_id = old.tenant_id and s.fact_id = old.fact_id) then
    raise exception 'fact % is verified and would be left with no source', old.fact_id;
  end if;
  return null;
end $$;
create constraint trigger fact_source_keep_one after delete on fact_source
  deferrable initially deferred for each row execute function fact_source_keep_one();
