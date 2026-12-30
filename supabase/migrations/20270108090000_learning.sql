-- Cross-customer learning: the data layer (Adrian, 30 December 2026).
--   Layer A: detail per company. Read by platform_admin only. Removed with the company (every table cascades from tenant).
--   Layer B: anonymised totals. No company id, no names, no text. Built by a job, and never rebuilt once a month has closed,
--            so a total survives a company leaving.
--   History is append-only: a verdict, cause or tag is never overwritten. A correction is a new row pointing at the old one.
--   Nothing here is shown to a customer. Pooling one company's text with another's is not built; the switch for it ships off.

-- ---------------------------------------------------------------- the controlled lists, used everywhere
create table learn_list (
  list     text not null check (list in ('trade', 'fact_kind', 'cause')),
  key      text not null,
  label    text not null,
  position int  not null default 0,
  primary key (list, key)
);
insert into learn_list (list, key, label, position) values
  ('trade', 'medical_and_care_equipment', 'Medical and care equipment', 1), ('trade', 'building_and_facilities_products', 'Building and facilities products', 2),
  ('trade', 'industrial_and_engineering', 'Industrial and engineering', 3), ('trade', 'professional_and_business_services', 'Professional and business services', 4),
  ('trade', 'software_and_technology', 'Software and technology', 5), ('trade', 'consumer_goods', 'Consumer goods', 6), ('trade', 'food_and_drink', 'Food and drink', 7),
  ('trade', 'health_and_wellbeing_services', 'Health and wellbeing services', 8), ('trade', 'education_and_training', 'Education and training', 9),
  ('trade', 'financial_and_legal', 'Financial and legal', 10), ('trade', 'travel_and_hospitality', 'Travel and hospitality', 11), ('trade', 'other', 'Other', 99),
  ('fact_kind', 'price', 'Price', 1), ('fact_kind', 'size', 'Size', 2), ('fact_kind', 'capacity_or_limit', 'Capacity or limit', 3), ('fact_kind', 'material', 'Material', 4),
  ('fact_kind', 'compatibility', 'Compatibility', 5), ('fact_kind', 'use', 'Use', 6), ('fact_kind', 'availability', 'Availability', 7),
  ('fact_kind', 'terms_or_warranty', 'Terms or warranty', 8), ('fact_kind', 'certification', 'Certification', 9), ('fact_kind', 'other', 'Other', 99),
  ('cause', 'site_contradiction', 'The company''s site contradicts itself', 1), ('cause', 'outside_contradiction', 'An outside page contradicts it', 2),
  ('cause', 'published_nowhere', 'The fact is published nowhere', 3), ('cause', 'name_collision', 'A name collision with another maker''s product', 4),
  ('cause', 'record_may_be_wrong', 'The record may be the one that is wrong', 5), ('cause', 'unknown', 'Unknown', 99);

create table learning_settings (
  one            boolean primary key default true check (one),
  pool_text      boolean not null default false,          -- would permit pooling one company's text with another's. Off. Nothing depends on it.
  min_companies  int not null default 5,
  min_answers    int not null default 200,
  auto_tag       boolean not null default false           -- on: the daily job tags every real company. Off: tagging is run by hand, one company at a time.
);
insert into learning_settings default values;

-- ---------------------------------------------------------------- the company: what it is, its trade, and its switch
create or replace function learn_listed(p_list text, p_key text) returns boolean language sql stable set search_path = public as
$$ select p_key is null or exists (select 1 from learn_list where list = p_list and key = p_key) $$;

alter table tenant
  add column if not exists kind text not null default 'real' check (kind in ('real', 'test', 'demo', 'fixture')),
  add column if not exists trade text check (learn_listed('trade', trade)),
  add column if not exists trade_text text not null default '',
  add column if not exists learn_exclude boolean not null default false;     -- on: this company is left out of the anonymised totals
update tenant set kind = 'test' where slug in ('vc-test', 'vc-test-agency') or slug like 'vc-free-%';
update tenant set kind = 'fixture' where slug in ('vc-test-dryers', 'vc-test-engineers');
update tenant set kind = 'demo' where slug = 'demo';

-- Does this company count in the totals? Real, not excluded, not a free check.
create or replace function learn_counts(t uuid) returns boolean language sql stable security definer set search_path = public as
$$ select exists (select 1 from tenant x where x.id = t and x.kind = 'real' and not x.learn_exclude) and not is_free_check(t) $$;

-- ---------------------------------------------------------------- tags and judgments, append-only (items 1, 2, 3, 8)
create table learn_tag (
  id             bigint generated always as identity primary key,
  tenant_id      uuid not null references tenant (id) on delete cascade,
  subject        text not null check (subject in ('tenant', 'fact', 'answer_question', 'answer_run')),
  subject_id     text not null,
  tag            text not null check (tag in ('trade', 'fact_kind', 'cause', 'verdict')),
  value          text not null,
  made_by        text not null check (made_by in ('model', 'rule', 'person')),
  model          text not null default '',
  prompt_version text not null default '',
  confidence     numeric check (confidence is null or (confidence >= 0 and confidence <= 1)),
  user_id        uuid,
  supersedes     bigint references learn_tag (id) on delete cascade,      -- a correction points at the row it corrects; that row stays
  conflict_kind  text check (conflict_kind is null or conflict_kind in ('fact_conflict', 'external_conflict')),
  conflict_id    uuid,
  note           text not null default '',
  at             timestamptz not null default now(),
  check (tag = 'verdict' or learn_listed(tag, value)),
  check ((tag = 'trade') = (subject = 'tenant'))
);
create index learn_tag_subject on learn_tag (subject, subject_id, tag);
create index learn_tag_tenant on learn_tag (tenant_id, tag);
create unique index learn_tag_one_correction on learn_tag (supersedes) where supersedes is not null;

create or replace function learn_append_only() returns trigger language plpgsql as $$
begin raise exception '% is append-only: add a row that points at this one', tg_table_name; end $$;
create trigger learn_tag_append_only before update on learn_tag for each row execute function learn_append_only();

-- What stands now: the row nothing has corrected.
create view learn_tag_now with (security_invoker = true) as
  select t.* from learn_tag t where not exists (select 1 from learn_tag n where n.supersedes = t.id);

create or replace function learn_tag_add(p_tenant uuid, p_subject text, p_id text, p_tag text, p_value text, p_by text, p_model text default '', p_prompt text default '',
                                         p_confidence numeric default null, p_user uuid default null, p_note text default '', p_conflict_kind text default null, p_conflict uuid default null)
returns bigint language plpgsql security definer set search_path = public as $$
declare old bigint; new_id bigint;
begin
  select id into old from learn_tag_now where subject = p_subject and subject_id = p_id and tag = p_tag;
  insert into learn_tag (tenant_id, subject, subject_id, tag, value, made_by, model, prompt_version, confidence, user_id, supersedes, conflict_kind, conflict_id, note)
    values (p_tenant, p_subject, p_id, p_tag, p_value, p_by, coalesce(p_model, ''), coalesce(p_prompt, ''), p_confidence, p_user, old, p_conflict_kind, p_conflict, left(coalesce(p_note, ''), 400))
    returning id into new_id;
  if p_tag = 'trade' then update tenant set trade = p_value where id = p_tenant; end if;       -- the company's row carries the standing value, for joins
  return new_id;
end $$;

-- ---------------------------------------------------------------- every human correction (item 7)
create table learn_correction (
  id         bigint generated always as identity primary key,
  tenant_id  uuid not null references tenant (id) on delete cascade,
  what       text not null check (what in ('fact_approved', 'fact_edited', 'fact_rejected', 'fact_accepted_by_rule', 'verdict_overridden', 'cause_overridden', 'kind_overridden', 'trade_overridden')),
  subject_id text not null,
  user_id    uuid,
  tag_id     bigint references learn_tag (id) on delete cascade,
  at         timestamptz not null default now()
);
create index learn_correction_tenant on learn_correction (tenant_id, what);
create trigger learn_correction_append_only before update on learn_correction for each row execute function learn_append_only();

-- A person overrides a model's judgment. The operator only, for now.
create or replace function learn_override(p_subject text, p_id text, p_tag text, p_value text, p_note text default '') returns bigint
language plpgsql security definer set search_path = public as $$
declare t uuid; new_id bigint;
begin
  if not is_platform_admin() then raise exception 'only the operator can override a judgment'; end if;
  t := case p_subject when 'tenant' then p_id::uuid
         when 'fact' then (select tenant_id from fact where id = p_id::uuid)
         when 'answer_question' then (select tenant_id from answer_question where id = p_id::uuid)
         when 'answer_run' then (select tenant_id from answer_run where id = p_id::bigint) end;
  if t is null then raise exception 'that was not found'; end if;
  new_id := learn_tag_add(t, p_subject, p_id, p_tag, p_value, 'person', '', '', null, auth.uid(), p_note);
  insert into learn_correction (tenant_id, what, subject_id, user_id, tag_id)
    values (t, case p_tag when 'verdict' then 'verdict_overridden' when 'cause' then 'cause_overridden' when 'fact_kind' then 'kind_overridden' else 'trade_overridden' end, p_id, auth.uid(), new_id);
  return new_id;
end $$;

-- ---------------------------------------------------------------- one timeline per company (item 4)
create table learn_event (
  id         bigint generated always as identity primary key,
  tenant_id  uuid not null references tenant (id) on delete cascade,
  kind       text not null check (kind in ('page_placed', 'contradiction_resolved', 'outside_contradiction_decided', 'fact_changed', 'reply_posted')),
  at         timestamptz not null,
  entity_id  uuid,
  fact_id    uuid,
  ref_id     text not null default '',
  detail     jsonb not null default '{}',
  recorded_at timestamptz not null default now()
);
create index learn_event_tenant on learn_event (tenant_id, at);
create index learn_event_fact on learn_event (fact_id) where fact_id is not null;
create trigger learn_event_append_only before update on learn_event for each row execute function learn_append_only();

-- The triggers below must never stop the write they watch: a fault in recording is swallowed and the write goes on.
create or replace function learn_on_article() returns trigger language plpgsql security definer set search_path = public as $$
begin
  begin
    insert into learn_event (tenant_id, kind, at, entity_id, ref_id, detail) values (new.tenant_id, 'page_placed', new.placed_at, new.entity_id, new.id::text, jsonb_build_object('version', new.placed_version));
  exception when others then null; end;
  return new;
end $$;
create trigger learn_article_placed after update on article for each row when (new.placed_at is not null and new.placed_at is distinct from old.placed_at) execute function learn_on_article();

create or replace function learn_on_conflict() returns trigger language plpgsql security definer set search_path = public as $$
begin
  begin
    insert into learn_event (tenant_id, kind, at, fact_id, ref_id, detail) values (new.tenant_id, 'contradiction_resolved', new.resolved_at, new.fact_a, new.id::text, jsonb_build_object('fact_a', new.fact_a, 'fact_b', new.fact_b));
  exception when others then null; end;
  return new;
end $$;
create trigger learn_conflict_resolved after update on fact_conflict for each row when (new.resolved_at is not null and old.resolved_at is null) execute function learn_on_conflict();

create or replace function learn_on_external() returns trigger language plpgsql security definer set search_path = public as $$
begin
  begin
    insert into learn_event (tenant_id, kind, at, fact_id, ref_id, detail) values (new.tenant_id, 'outside_contradiction_decided', coalesce(new.decided_at, now()), new.fact_id, new.id::text, jsonb_build_object('status', new.status));
  exception when others then null; end;
  return new;
end $$;
create trigger learn_external_decided after update on external_conflict for each row when (old.status = 'open' and new.status <> 'open') execute function learn_on_external();

-- A fact: an accepted fact that changes or is withdrawn goes on the timeline; a person's decision on a proposed fact is a correction.
create or replace function learn_on_fact() returns trigger language plpgsql security definer set search_path = public as $$
declare who uuid := auth.uid(); edited boolean := new.statement is distinct from old.statement or new.value_num is distinct from old.value_num;
begin
  begin
    if old.status = 'accepted' and (edited or new.status <> 'accepted') then
      insert into learn_event (tenant_id, kind, at, entity_id, fact_id, ref_id, detail) values (new.tenant_id, 'fact_changed', now(), new.entity_id, new.id, new.id::text,
        jsonb_build_object('status_from', old.status, 'status_to', new.status, 'reworded', edited));
    end if;
    if old.status = 'draft' and new.status in ('accepted', 'verified') then
      insert into learn_correction (tenant_id, what, subject_id, user_id) values (new.tenant_id, case when who is null then 'fact_accepted_by_rule' when edited then 'fact_edited' else 'fact_approved' end, new.id::text, who);
    elsif old.status = 'draft' and new.status in ('retired', 'disputed') and who is not null then
      insert into learn_correction (tenant_id, what, subject_id, user_id) values (new.tenant_id, 'fact_rejected', new.id::text, who);
    elsif old.status = 'draft' and new.status = 'draft' and edited and who is not null then
      insert into learn_correction (tenant_id, what, subject_id, user_id) values (new.tenant_id, 'fact_edited', new.id::text, who);
    end if;
  exception when others then null; end;
  return new;
end $$;
create trigger learn_fact_changed after update on fact for each row
  when (new.status is distinct from old.status or new.statement is distinct from old.statement or new.value_num is distinct from old.value_num) execute function learn_on_fact();

-- ---------------------------------------------------------------- what happened to each drafted reply (item 6)
alter table draft_reply add column if not exists written_body text;          -- the draft as we wrote it, kept when a person edits
update draft_reply set written_body = body where written_body is null and edited_at is null and state = 'written';

create table reply_outcome (
  id         bigint generated always as identity primary key,
  tenant_id  uuid not null references tenant (id) on delete cascade,
  draft_id   uuid not null,
  outcome    text not null check (outcome in ('posted_as_written', 'posted_edited', 'not_used', 'removed', 'drew_response')),
  edit_share numeric check (edit_share is null or (edit_share >= 0 and edit_share <= 1)),   -- the share of words changed before posting
  reason     text not null default '',
  seen_by    text not null check (seen_by in ('person', 'tracker')),
  user_id    uuid,
  at         timestamptz not null default now(),
  foreign key (tenant_id, draft_id) references draft_reply (tenant_id, id) on delete cascade
);
create index reply_outcome_draft on reply_outcome (draft_id);
create trigger reply_outcome_append_only before update on reply_outcome for each row execute function learn_append_only();

create or replace function word_change_share(a text, b text) returns numeric language sql immutable as $$
  with wa as (select w, count(*) n from regexp_split_to_table(lower(coalesce(a, '')), '\W+') w where w <> '' group by w),
       wb as (select w, count(*) n from regexp_split_to_table(lower(coalesce(b, '')), '\W+') w where w <> '' group by w),
       tot as (select (select coalesce(sum(n), 0) from wa) na, (select coalesce(sum(n), 0) from wb) nb, (select coalesce(sum(least(wa.n, wb.n)), 0) from wa join wb using (w)) common)
  select case when na + nb = 0 then 0 else round(1 - (2.0 * common) / (na + nb), 3) end from tot
$$;

create or replace function learn_on_reply() returns trigger language plpgsql security definer set search_path = public as $$
declare share numeric;
begin
  begin
    if new.status = 'posted' then
      share := case when new.written_body is null then null else word_change_share(new.written_body, new.body) end;
      insert into reply_outcome (tenant_id, draft_id, outcome, edit_share, seen_by, user_id, at)
        values (new.tenant_id, new.id, case when coalesce(share, 0) = 0 then 'posted_as_written' else 'posted_edited' end, share, 'person', new.posted_by, coalesce(new.posted_at, now()));
      insert into learn_event (tenant_id, kind, at, ref_id, detail) values (new.tenant_id, 'reply_posted', coalesce(new.posted_at, now()), new.id::text, jsonb_build_object('thread', new.thread_id, 'edit_share', share));
    elsif new.status = 'discarded' and new.state = 'written' then
      insert into reply_outcome (tenant_id, draft_id, outcome, reason, seen_by, user_id) values (new.tenant_id, new.id, 'not_used', '', 'person', auth.uid());
    end if;
  exception when others then null; end;
  return new;
end $$;
create trigger learn_reply_outcome after update on draft_reply for each row when (new.status is distinct from old.status) execute function learn_on_reply();

-- A person at the company, or its agency, says what became of a reply: why it was not used, that it was removed, that it drew a response.
create or replace function reply_outcome_record(p_draft uuid, p_outcome text, p_reason text default '') returns jsonb language plpgsql security definer set search_path = public as $$
declare d draft_reply;
begin
  select * into d from draft_reply where id = p_draft;
  if d.id is null or not reply_may(d.tenant_id) then raise exception 'only a person at the company who is allowed to engage, or its agency, can record this'; end if;
  if p_outcome not in ('not_used', 'removed', 'drew_response') then raise exception 'record not_used, removed or drew_response'; end if;
  if p_outcome in ('removed', 'drew_response') and d.status <> 'posted' then raise exception 'that reply is not recorded as posted'; end if;
  insert into reply_outcome (tenant_id, draft_id, outcome, reason, seen_by, user_id) values (d.tenant_id, d.id, p_outcome, left(btrim(coalesce(p_reason, '')), 300), 'person', auth.uid());
  return jsonb_build_object('ok', true);
end $$;

-- Seen in the tracker's ordinary reading: a posted reply whose conversation gained comments afterwards. No new contact with any forum.
create or replace function learn_replies_seen() returns int language plpgsql security definer set search_path = public as $$
declare n int;
begin
  insert into reply_outcome (tenant_id, draft_id, outcome, seen_by, at)
    select d.tenant_id, d.id, 'drew_response', 'tracker', th.follow_changed from draft_reply d join thread th on th.tenant_id = d.tenant_id and th.id = d.thread_id
     where d.status = 'posted' and th.follow_changed is not null and th.follow_changed > d.posted_at
       and not exists (select 1 from reply_outcome o where o.draft_id = d.id and o.outcome = 'drew_response');
  get diagnostics n = row_count; return n;
end $$;

-- ---------------------------------------------------------------- the comparison group (item 5)
create table learn_reading (
  id          bigint generated always as identity primary key,
  tenant_id   uuid not null references tenant (id) on delete cascade,
  label       text not null default '',
  before_from timestamptz not null, before_to timestamptz not null,
  after_from  timestamptz not null, after_to  timestamptz not null,
  made_by     uuid,
  made_at     timestamptz not null default now(),
  check (before_from < before_to and before_to <= after_from and after_from < after_to)
);
create table learn_reading_question (
  reading_id  bigint not null references learn_reading (id) on delete cascade,
  tenant_id   uuid not null references tenant (id) on delete cascade,
  question_id uuid not null,
  grp         text not null check (grp in ('changed', 'unchanged')),
  event_ids   bigint[] not null default '{}',
  primary key (reading_id, question_id)
);
create trigger learn_reading_append_only before update on learn_reading for each row execute function learn_append_only();
create trigger learn_reading_question_append_only before update on learn_reading_question for each row execute function learn_append_only();

-- A before-and-after reading is stored with both groups or not at all: the questions a change touched between the two
-- windows, and the questions nothing touched. A question is touched when an event names its fact or its product.
create or replace function learn_reading_make(p_tenant uuid, p_before_from timestamptz, p_before_to timestamptz, p_after_from timestamptz, p_after_to timestamptz, p_label text default '')
returns bigint language plpgsql security definer set search_path = public as $$
declare rid bigint; n_changed int; n_unchanged int;
begin
  if auth.uid() is not null and not is_platform_admin() then raise exception 'only the operator can make a reading'; end if;
  insert into learn_reading (tenant_id, label, before_from, before_to, after_from, after_to, made_by) values (p_tenant, left(coalesce(p_label, ''), 120), p_before_from, p_before_to, p_after_from, p_after_to, auth.uid()) returning id into rid;
  insert into learn_reading_question (reading_id, tenant_id, question_id, grp, event_ids)
    select rid, p_tenant, q.id, case when ev.ids is null then 'unchanged' else 'changed' end, coalesce(ev.ids, '{}')
      from answer_question q
      left join lateral (select array_agg(e.id order by e.id) ids from learn_event e where e.tenant_id = p_tenant and e.at >= p_before_to and e.at < p_after_from
                          and ((q.fact_id is not null and (e.fact_id = q.fact_id or e.detail->>'fact_b' = q.fact_id::text)) or (q.entity_id is not null and e.entity_id = q.entity_id))) ev on true
     where q.tenant_id = p_tenant and q.retired_at is null
       and exists (select 1 from answer_run r where r.question_id = q.id and r.asked_at >= p_before_from and r.asked_at < p_before_to)
       and exists (select 1 from answer_run r where r.question_id = q.id and r.asked_at >= p_after_from and r.asked_at < p_after_to);
  select count(*) filter (where grp = 'changed'), count(*) filter (where grp = 'unchanged') into n_changed, n_unchanged from learn_reading_question where reading_id = rid;
  if n_changed = 0 or n_unchanged = 0 then
    raise exception 'not stored: a reading needs questions that had a change and questions that had none (% changed, % unchanged)', n_changed, n_unchanged;
  end if;
  return rid;
end $$;

-- The reading itself: both groups, side by side, always. The bad numbers first.
create or replace function learn_reading_result(p_reading bigint) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare rd learn_reading;
begin
  if auth.uid() is not null and not is_platform_admin() then raise exception 'only the operator can read this'; end if;
  select * into rd from learn_reading where id = p_reading;
  return (select jsonb_object_agg(g.grp, g.j) from (
    select lq.grp, jsonb_build_object('questions', count(distinct lq.question_id),
        'before', jsonb_build_object('answers', count(*) filter (where b), 'wrong', count(*) filter (where b and v = 'wrong'), 'missing', count(*) filter (where b and v in ('absent', 'no_answer')), 'right', count(*) filter (where b and v = 'right')),
        'after',  jsonb_build_object('answers', count(*) filter (where not b), 'wrong', count(*) filter (where not b and v = 'wrong'), 'missing', count(*) filter (where not b and v in ('absent', 'no_answer')), 'right', count(*) filter (where not b and v = 'right'))) j
      from learn_reading_question lq
      join lateral (select r.asked_at < rd.before_to b, coalesce((select value from learn_tag_now t where t.subject = 'answer_run' and t.subject_id = r.id::text and t.tag = 'verdict'), r.verdict) v
                      from answer_run r where r.question_id = lq.question_id and ((r.asked_at >= rd.before_from and r.asked_at < rd.before_to) or (r.asked_at >= rd.after_from and r.asked_at < rd.after_to))) x on true
     where lq.reading_id = p_reading group by lq.grp) g);
end $$;

-- ---------------------------------------------------------------- free checks: counts only, kept after the check is deleted (item 9)
create table free_check_benchmark (
  id                     bigint generated always as identity primary key,
  finished_on            date not null,
  test                   boolean not null,
  stopped_early          boolean not null default false,
  pages                  int, facts int, contradictions_inside int, contradictions_outside int, conversations int
);
create or replace function learn_on_free_check() returns trigger language plpgsql security definer set search_path = public as $$
begin
  begin
    insert into free_check_benchmark (finished_on, test, stopped_early, pages, facts, contradictions_inside, contradictions_outside, conversations)
      values (coalesce(new.finished_at, now())::date, new.test, new.state = 'stopped', (new.counts->>'pages')::int, (new.counts->>'facts')::int,
              (new.counts->>'contradictions_inside')::int, (new.counts->>'contradictions_outside')::int, (new.counts->>'conversations')::int);
  exception when others then null; end;
  return new;
end $$;
create trigger learn_free_check_done after update on free_check for each row when (new.state in ('done', 'stopped') and old.state not in ('done', 'stopped')) execute function learn_on_free_check();
insert into free_check_benchmark (finished_on, test, stopped_early, pages, facts, contradictions_inside, contradictions_outside, conversations)
  select coalesce(finished_at, now())::date, test, state = 'stopped', (counts->>'pages')::int, (counts->>'facts')::int, (counts->>'contradictions_inside')::int, (counts->>'contradictions_outside')::int, (counts->>'conversations')::int
    from free_check where state in ('done', 'stopped');

-- ---------------------------------------------------------------- the forum map, shared (item 10)
-- forum_rules is already one row per forum, tied to no company. What it lacked is the trades a forum serves.
create table forum_trade (
  forum_key  text not null references forum_rules (key) on delete cascade,
  trade      text not null check (learn_listed('trade', trade)),
  first_seen date not null default current_date,
  last_seen  date not null default current_date,
  primary key (forum_key, trade)
);

-- ---------------------------------------------------------------- layer B: anonymised totals
create table learn_total (
  period     date not null,                  -- the first day of the month
  grain      text not null check (grain in ('all', 'assistant', 'trade', 'fact_kind', 'cause', 'assistant_fact_kind')),
  trade      text not null default '',
  assistant  text not null default '',
  fact_kind  text not null default '',
  cause      text not null default '',
  answers    int not null,
  wrong      int not null default 0,
  missing    int not null default 0,
  correct    int not null default 0,
  unscored   int not null default 0,
  companies  int not null,
  built_at   timestamptz not null default now(),
  primary key (period, grain, trade, assistant, fact_kind, cause)
);
create table learn_total_run (
  id bigint generated always as identity primary key, at timestamptz not null default now(), periods int not null, cells int not null, answers int not null, companies int not null,
  replies_seen int not null default 0, usd numeric not null default 0
);

-- Builds the open months only: this month and last. A closed month is never rebuilt, so it survives a company leaving.
create or replace function learn_totals_build(p_all boolean default false) returns jsonb language plpgsql security definer set search_path = public as $$
declare since date := case when p_all then date '2000-01-01' else (date_trunc('month', now()) - interval '1 month')::date end; n_cells int; n_ans int; n_co int; n_per int; seen int;
begin
  if auth.uid() is not null and not is_platform_admin() then raise exception 'only the operator can build the totals'; end if;
  seen := learn_replies_seen();
  create temp table _b on commit drop as
    select date_trunc('month', r.asked_at)::date period, r.tenant_id tid, coalesce(t.trade, 'untagged') trade, r.engine assistant,
           case when q.kind <> 'fact' then 'not_a_fact_question' else coalesce((select value from learn_tag_now k where k.subject = 'answer_question' and k.subject_id = q.id::text and k.tag = 'fact_kind'), 'untagged') end fact_kind,
           coalesce((select value from learn_tag_now k where k.subject = 'answer_run' and k.subject_id = r.id::text and k.tag = 'verdict'), r.verdict, 'unscored') v,
           coalesce((select value from learn_tag_now k where k.subject = 'answer_run' and k.subject_id = r.id::text and k.tag = 'cause'), 'untagged') cause
      from answer_run r join answer_question q on q.id = r.question_id join tenant t on t.id = r.tenant_id
     where r.asked_at >= since and learn_counts(r.tenant_id);
  delete from learn_total where period >= since;
  insert into learn_total (period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies)
    select period, g.grain, case when g.grain = 'trade' then trade else '' end, case when g.grain in ('assistant', 'assistant_fact_kind') then assistant else '' end,
           case when g.grain in ('fact_kind', 'assistant_fact_kind') then fact_kind else '' end, '',
           count(*), count(*) filter (where v = 'wrong'), count(*) filter (where v in ('absent', 'no_answer')), count(*) filter (where v = 'right'), count(*) filter (where v = 'unscored'), count(distinct tid)
      from _b cross join (values ('all'), ('assistant'), ('trade'), ('fact_kind'), ('assistant_fact_kind')) g(grain) group by 1, 2, 3, 4, 5;
  insert into learn_total (period, grain, cause, answers, wrong, missing, companies)
    select period, 'cause', cause, count(*), count(*) filter (where v = 'wrong'), count(*) filter (where v in ('absent', 'no_answer')), count(distinct tid) from _b where v in ('wrong', 'absent', 'no_answer') group by 1, 3;
  insert into forum_trade (forum_key, trade)
    select distinct fr.key, t.trade from community c join tenant t on t.id = c.tenant_id join forum_rules fr on fr.place = c.place
     where t.trade is not null and learn_counts(t.id) and exists (select 1 from thread th where th.community_id = c.id and th.listed)
    on conflict (forum_key, trade) do update set last_seen = current_date;
  select count(*), count(distinct period) into n_cells, n_per from learn_total where period >= since;
  select count(*), count(distinct tid) into n_ans, n_co from _b;
  insert into learn_total_run (periods, cells, answers, companies, replies_seen) values (n_per, n_cells, n_ans, n_co, seen);
  return jsonb_build_object('periods', n_per, 'cells', n_cells, 'answers', n_ans, 'companies', n_co, 'replies_seen', seen);
end $$;

-- Honest numbers: no share for a cell resting on too few companies or too few answers.
create or replace function learn_share(p_part bigint, p_answers bigint, p_companies bigint) returns numeric language sql stable set search_path = public as $$
  select case when p_companies >= s.min_companies and p_answers >= s.min_answers and p_answers > 0 then round(100.0 * p_part / p_answers, 1) end from learning_settings s
$$;

create or replace function learn_totals_read() returns jsonb language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and not is_platform_admin() then raise exception 'only the operator can read the totals'; end if;
  return coalesce((select jsonb_agg(jsonb_build_object('period', period, 'grain', grain, 'trade', trade, 'assistant', assistant, 'fact_kind', fact_kind, 'cause', cause,
      'answers', answers, 'companies', companies, 'wrong', wrong, 'missing', missing, 'right', correct, 'unscored', unscored,
      'wrong_pct', learn_share(wrong, answers, companies), 'missing_pct', learn_share(missing, answers, companies), 'right_pct', learn_share(correct, answers, companies),
      'readable', learn_share(0, answers, companies) is not null) order by period desc, grain, answers desc) from learn_total), '[]'::jsonb);
end $$;

-- ---------------------------------------------------------------- the Learning page: one answer for the operator
create or replace function learning_page() returns jsonb language plpgsql stable security definer set search_path = public as $$
declare rec jsonb; err jsonb; job_row jsonb;
begin
  if not is_platform_admin() then raise exception 'only the operator can open this'; end if;
  select jsonb_agg(jsonb_build_object('item', item, 'store', store, 'rows', n, 'since', since) order by pos) into rec from (
    select 1 pos, 'Company kind (real, test, demo, fixture)' item, 'tenant.kind' store, (select count(*) from tenant) n, (select min(created_at) from tenant) since
    union all select 2, 'Trade category on each company', 'tenant.trade, learn_tag', (select count(*) from learn_tag_now where tag = 'trade'), (select min(at) from learn_tag where tag = 'trade')
    union all select 3, 'Kind of fact, on facts', 'learn_tag', (select count(*) from learn_tag_now where tag = 'fact_kind' and subject = 'fact'), (select min(at) from learn_tag where tag = 'fact_kind' and subject = 'fact')
    union all select 4, 'Kind of fact, on fact questions', 'learn_tag', (select count(*) from learn_tag_now where tag = 'fact_kind' and subject = 'answer_question'), (select min(at) from learn_tag where tag = 'fact_kind' and subject = 'answer_question')
    union all select 5, 'Answers, with engine and model', 'answer_run', (select count(*) from answer_run), (select min(asked_at) from answer_run)
    union all select 6, 'Verdict judgments, with model and prompt version', 'learn_tag', (select count(*) from learn_tag where tag = 'verdict'), (select min(at) from learn_tag where tag = 'verdict')
    union all select 7, 'Cause on wrong and missing answers', 'learn_tag', (select count(*) from learn_tag_now where tag = 'cause'), (select min(at) from learn_tag where tag = 'cause')
    union all select 8, 'Changes that could move an answer', 'learn_event', (select count(*) from learn_event), (select min(at) from learn_event)
    union all select 9, 'Before-and-after readings, with their comparison group', 'learn_reading', (select count(*) from learn_reading), (select min(made_at) from learn_reading)
    union all select 10, 'What happened to drafted replies', 'reply_outcome', (select count(*) from reply_outcome), (select min(at) from reply_outcome)
    union all select 11, 'Human decisions on proposed facts, and overrides', 'learn_correction', (select count(*) from learn_correction), (select min(at) from learn_correction)
    union all select 12, 'Free check counts, per site', 'free_check_benchmark', (select count(*) from free_check_benchmark), (select min(finished_on)::timestamptz from free_check_benchmark)
    union all select 13, 'Forums, with posting rules and when read', 'forum_rules', (select count(*) from forum_rules), (select min(read_on)::timestamptz from forum_rules)
    union all select 14, 'Trades each forum serves', 'forum_trade', (select count(*) from forum_trade), (select min(first_seen)::timestamptz from forum_trade)
    union all select 15, 'Anonymised totals', 'learn_total', (select count(*) from learn_total), (select min(period)::timestamptz from learn_total)) x;
  select jsonb_build_object(
      'facts_decided_by_people', count(*) filter (where what in ('fact_approved', 'fact_edited', 'fact_rejected')),
      'facts_edited', count(*) filter (where what = 'fact_edited'), 'facts_rejected', count(*) filter (where what = 'fact_rejected'), 'facts_approved', count(*) filter (where what = 'fact_approved'),
      'facts_accepted_by_rule', count(*) filter (where what = 'fact_accepted_by_rule'),
      'verdicts_overridden', count(*) filter (where what = 'verdict_overridden'), 'causes_overridden', count(*) filter (where what = 'cause_overridden'), 'kinds_overridden', count(*) filter (where what = 'kind_overridden'))
    into err from learn_correction c where learn_counts(c.tenant_id);
  err := err || jsonb_build_object('verdicts_judged', (select count(*) from learn_tag t where t.tag = 'verdict' and t.made_by = 'model' and learn_counts(t.tenant_id)),
                                   'causes_judged', (select count(*) from learn_tag t where t.tag = 'cause' and t.made_by <> 'person' and learn_counts(t.tenant_id)),
                                   'since', (select min(at) from learn_correction));
  select to_jsonb(r) into job_row from (select at, periods, cells, answers, companies, replies_seen, usd from learn_total_run order by id desc limit 1) r;
  return jsonb_build_object('recorded', rec, 'errors', err, 'totals', learn_totals_read(), 'last_run', job_row,
    'companies', (select jsonb_object_agg(kind, n) from (select kind, count(*) n from tenant group by kind) k),
    'counted', (select count(*) from tenant t where learn_counts(t.id)), 'excluded', (select count(*) from tenant where learn_exclude),
    'tagging_usd', (select coalesce(sum(usd), 0) from spend where step = 'learn.tag'),
    'settings', (select to_jsonb(s) from learning_settings s),
    'benchmark', (select jsonb_build_object('sites', count(*), 'test_sites', count(*) filter (where test)) from free_check_benchmark));
end $$;

-- ---------------------------------------------------------------- who can read what
do $$ declare t text; begin
  foreach t in array array['learn_list', 'learning_settings', 'learn_tag', 'learn_correction', 'learn_event', 'reply_outcome', 'learn_reading', 'learn_reading_question', 'free_check_benchmark', 'forum_trade', 'learn_total', 'learn_total_run'] loop
    execute format('alter table %I enable row level security', t);
    execute format('revoke all on %I from anon, authenticated', t);
    execute format('grant select on %I to authenticated', t);
    execute format('create policy %I on %I for select to authenticated using (is_platform_admin())', t || '_operator', t);
  end loop;
end $$;
revoke all on learn_tag_now from anon; grant select on learn_tag_now to authenticated;
revoke all on function learn_tag_add(uuid, text, text, text, text, text, text, text, numeric, uuid, text, text, uuid), learn_replies_seen(), learn_totals_build(boolean), learn_totals_read(), learning_page(),
  learn_override(text, text, text, text, text), learn_reading_make(uuid, timestamptz, timestamptz, timestamptz, timestamptz, text), learn_reading_result(bigint), reply_outcome_record(uuid, text, text) from public, anon;
grant execute on function learning_page(), learn_totals_read(), learn_totals_build(boolean), learn_override(text, text, text, text, text), learn_reading_make(uuid, timestamptz, timestamptz, timestamptz, timestamptz, text),
  learn_reading_result(bigint), reply_outcome_record(uuid, text, text) to authenticated;
grant execute on function learn_tag_add(uuid, text, text, text, text, text, text, text, numeric, uuid, text, text, uuid), learn_replies_seen() to service_role;

-- ---------------------------------------------------------------- what can be recovered from before today
insert into learn_event (tenant_id, kind, at, entity_id, ref_id, detail) select tenant_id, 'page_placed', placed_at, entity_id, id::text, jsonb_build_object('version', placed_version, 'backfilled', true) from article where placed_at is not null;
insert into learn_event (tenant_id, kind, at, fact_id, ref_id, detail) select tenant_id, 'contradiction_resolved', resolved_at, fact_a, id::text, jsonb_build_object('fact_a', fact_a, 'fact_b', fact_b, 'backfilled', true) from fact_conflict where resolved_at is not null;
insert into learn_event (tenant_id, kind, at, fact_id, ref_id, detail) select tenant_id, 'outside_contradiction_decided', decided_at, fact_id, id::text, jsonb_build_object('status', status, 'backfilled', true) from external_conflict where status <> 'open' and decided_at is not null;
insert into learn_correction (tenant_id, what, subject_id, user_id, at) select tenant_id, 'fact_approved', fact_id::text, user_id, confirmed_at from fact_confirmation;
-- The verdicts given before today, as judgments: the model and prompt of the time, no confidence because none was asked for.
insert into learn_tag (tenant_id, subject, subject_id, tag, value, made_by, model, prompt_version, note, at)
  select tenant_id, 'answer_run', id::text, 'verdict', verdict, case when verdict = 'no_answer' then 'rule' else 'model' end,
         case when verdict = 'no_answer' then '' else 'claude-sonnet-4-6' end, case when verdict = 'no_answer' then '' else 'score-1' end, 'recorded before confidence was asked for', asked_at
    from answer_run where verdict is not null;

