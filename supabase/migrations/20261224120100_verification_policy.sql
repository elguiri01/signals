-- 20261224120100_verification_policy.sql -- how much proof a company asks for, and who may give it.
--
-- Adrian, 2026-12-24. This replaces the flat rule that an agency can never answer or verify. What really
-- happens is a conversation: the client talks, the agency records. So:
--   * Each company has a verification policy: light, standard, strict, or advanced (set field by field).
--   * A fact has a KIND, and each kind has a natural proof:
--       company_statement  what the company says it does or sells     -> its own website or documents
--       specification      a figure or property of a product          -> the manufacturer's document (a PDF)
--       external           a claim about the world outside            -> a citation, always; never automatic
--       other              advice, policy, practice                   -> a person
--   * A fact the policy takes on the strength of its source is ACCEPTED. One a person confirmed is VERIFIED.
--   * Where the policy allows, the agency may confirm or answer, but must say ON WHOSE WORD: the record reads
--     "confirmed by the agency on Keith's word, call of 21 December", never just "verified".
--   * A contradiction always needs a person: nothing in an unsettled contradiction is ever accepted.

-- ------------------------------------------------------------------ the policy, on the company

alter table tenant
  add column verify_preset         text     not null default 'standard' check (verify_preset in ('light', 'standard', 'strict', 'advanced')),
  add column accept_statements     boolean  not null default true,
  add column accept_specifications boolean  not null default true,
  add column accept_other          boolean  not null default false,
  add column confirmations_needed  smallint not null default 1 check (confirmations_needed in (1, 2)),
  add column agency_may_confirm    boolean  not null default true;

-- A named preset fixes the five settings; only 'advanced' leaves them as given.
create function tenant_preset() returns trigger language plpgsql as $$
begin
  if new.verify_preset = 'light' then
    new.accept_statements := true;  new.accept_specifications := true;  new.accept_other := true;  new.confirmations_needed := 1; new.agency_may_confirm := true;
  elsif new.verify_preset = 'standard' then
    new.accept_statements := true;  new.accept_specifications := true;  new.accept_other := false; new.confirmations_needed := 1; new.agency_may_confirm := true;
  elsif new.verify_preset = 'strict' then
    new.accept_statements := false; new.accept_specifications := false; new.accept_other := false; new.confirmations_needed := 2; new.agency_may_confirm := false;
  end if;
  return new;
end $$;
create trigger tenant_preset before insert or update on tenant for each row execute function tenant_preset();

-- ------------------------------------------------------------------ facts: kind, acceptance, confirmation on someone's word

alter table fact
  add column kind                fact_kind,
  add column accepted_at         timestamptz,
  add column agency_confirmed_by uuid,                       -- an agency person, when the agency confirmed it
  add column on_word_of          text not null default '';   -- whose word the agency was acting on, and how it was given
alter table fact drop constraint fact_check1;
alter table fact add constraint fact_verified_named check
  (status <> 'verified' or (verified_at is not null and (verified_by is not null or (agency_confirmed_by is not null and btrim(on_word_of) <> ''))));
create index fact_kind_status on fact (tenant_id, status, kind);

create table fact_confirmation (
  tenant_id    uuid not null,
  fact_id      uuid not null,
  user_id      uuid not null,
  on_word_of   text not null default '',
  confirmed_at timestamptz not null default now(),
  primary key (fact_id, user_id),
  foreign key (tenant_id, fact_id) references fact (tenant_id, id) on delete cascade
);
alter table fact_confirmation enable row level security;
create policy fact_confirmation_read on fact_confirmation for select using (tenant_id in (select my_tenants()));
-- No write policy: confirmations are written only by confirm_fact() and resolve_conflict().

alter table answer alter column answered_by drop not null;
alter table answer
  add column recorded_by_agency uuid,
  add column on_word_of         text not null default '';
alter table answer add constraint answer_named check
  (answered_by is not null or (recorded_by_agency is not null and btrim(on_word_of) <> ''));

-- Who may confirm a fact, or answer, in this company: 'member', 'agency', or null.
create function may_act(t uuid, u uuid, perm text) returns text language sql stable security definer set search_path = public as $$
  select case
    when member_can(t, u, perm) then 'member'
    when is_agency_person(t, u) and (select agency_may_confirm from tenant where id = t) then 'agency'
  end
$$;

-- A source is needed for an accepted fact as much as for a verified one.
create or replace function fact_needs_source() returns trigger language plpgsql as $$
begin
  if new.status in ('verified', 'accepted') and not exists
     (select 1 from fact_source s where s.tenant_id = new.tenant_id and s.fact_id = new.id) then
    raise exception 'fact % cannot be % without a source', new.id, new.status;
  end if;
  return null;
end $$;

create or replace function fact_verified_by_permitted() returns trigger language plpgsql as $$
declare need smallint;
begin
  if new.status = 'accepted' and (tg_op = 'INSERT' or old.status <> 'accepted') and coalesce(current_setting('vc.policy', true), '') <> 'on' then
    raise exception 'a fact is accepted only by the company''s verification policy, not directly';
  end if;
  if new.status = 'verified' and (tg_op = 'INSERT' or old.status <> 'verified' or new.verified_by is distinct from old.verified_by
                                  or new.agency_confirmed_by is distinct from old.agency_confirmed_by) then
    if new.verified_by is not null then
      perform own_name(new.verified_by);
      if not member_can(new.tenant_id, new.verified_by, 'verify') then
        raise exception 'only a person at the company who is allowed to verify can verify a fact';
      end if;
    else
      perform own_name(new.agency_confirmed_by);
      if may_act(new.tenant_id, new.agency_confirmed_by, 'verify') is distinct from 'agency' then
        raise exception 'this company has not allowed its agency to confirm facts';
      end if;
    end if;
    select confirmations_needed into need from tenant where id = new.tenant_id;
    if need > 1 and (select count(*) from fact_confirmation where fact_id = new.id) < need then
      raise exception 'this company asks for % people to confirm a fact', need;
    end if;
  end if;
  return new;
end $$;

create or replace function answer_by_permitted() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' or new.answered_by is distinct from old.answered_by or new.body is distinct from old.body
     or new.recorded_by_agency is distinct from old.recorded_by_agency then
    if new.answered_by is not null then
      perform own_name(new.answered_by);
      if not member_can(new.tenant_id, new.answered_by, 'answer') then
        raise exception 'only a person at the company who is allowed to answer can answer a question';
      end if;
    else
      perform own_name(new.recorded_by_agency);
      if may_act(new.tenant_id, new.recorded_by_agency, 'answer') is distinct from 'agency' then
        raise exception 'this company has not allowed its agency to record answers';
      end if;
    end if;
  end if;
  return new;
end $$;

-- ------------------------------------------------------------------ applying the policy

-- Accept every unverified fact the policy takes on its source, and put back any accepted fact it no longer
-- takes. Verified, disputed and retired facts are never touched. Run after classifying, and after a policy change.
create function apply_policy(p_tenant uuid) returns jsonb language plpgsql security definer set search_path = public as $$
declare c tenant; n_in integer; n_out integer;
begin
  if auth.uid() is not null and not can_write(p_tenant) then
    raise exception 'only the company''s admin or its agency can apply the verification policy';
  end if;
  select * into c from tenant where id = p_tenant;
  if not found then
    raise exception 'no such company';
  end if;
  perform set_config('vc.policy', 'on', true);
  create temporary table if not exists _takes (fact_id uuid primary key) on commit drop;
  truncate _takes;
  insert into _takes
    select f.id from fact f
    where f.tenant_id = p_tenant and f.status in ('draft', 'accepted') and f.kind is not null and f.kind <> 'external'
      and not exists (select 1 from fact_conflict k where k.tenant_id = p_tenant and k.resolved_at is null and f.id in (k.fact_a, k.fact_b))
      and ( (f.kind = 'company_statement' and c.accept_statements
               and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id is not null))
         or (f.kind = 'specification' and c.accept_specifications
               and exists (select 1 from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id and d.kind = 'pdf'))
         or (c.accept_other and f.kind in ('other', 'specification')
               and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id is not null)) );
  update fact f set status = 'accepted', accepted_at = now() where f.tenant_id = p_tenant and f.status = 'draft' and f.id in (select fact_id from _takes);
  get diagnostics n_in = row_count;
  update fact f set status = 'draft', accepted_at = null where f.tenant_id = p_tenant and f.status = 'accepted' and f.id not in (select fact_id from _takes);
  get diagnostics n_out = row_count;
  perform set_config('vc.policy', '', true);
  return jsonb_build_object('accepted', n_in, 'returned_to_unverified', n_out);
end $$;
revoke execute on function apply_policy(uuid) from public, anon;
grant  execute on function apply_policy(uuid) to authenticated;

-- ------------------------------------------------------------------ confirming a fact

create function confirm_fact(p_fact uuid, p_on_word_of text default '') returns text
language plpgsql security definer set search_path = public as $$
declare f fact; u uuid := auth.uid(); role text; need smallint; n integer; w text := btrim(coalesce(p_on_word_of, ''));
begin
  select * into f from fact where id = p_fact for update;
  if not found then
    raise exception 'that fact does not exist';
  end if;
  role := may_act(f.tenant_id, u, 'verify');
  if u is null or role is null then
    raise exception 'you are not allowed to confirm facts for this company';
  end if;
  if f.status = 'disputed' then
    raise exception 'this fact is part of a contradiction; settle that first';
  end if;
  if f.status not in ('draft', 'accepted') then
    raise exception 'only an unverified fact can be confirmed';
  end if;
  if role = 'agency' and w = '' then
    raise exception 'say on whose word you are confirming this';
  end if;
  insert into fact_confirmation (tenant_id, fact_id, user_id, on_word_of) values (f.tenant_id, f.id, u, w) on conflict do nothing;
  select confirmations_needed into need from tenant where id = f.tenant_id;
  select count(*) into n from fact_confirmation where fact_id = f.id;
  if n < need then
    return 'confirmed by ' || n || ' of ' || need;
  end if;
  if role = 'member' then
    update fact set status = 'verified', verified_by = u, agency_confirmed_by = null, on_word_of = '', verified_at = now(), accepted_at = null where id = f.id;
  else
    update fact set status = 'verified', verified_by = null, agency_confirmed_by = u, on_word_of = w, verified_at = now(), accepted_at = null where id = f.id;
  end if;
  return 'verified';
end $$;
revoke execute on function confirm_fact(uuid, text) from public, anon;
grant  execute on function confirm_fact(uuid, text) to authenticated;

-- Take a confirmation back: the fact returns to unverified and its confirmations are cleared.
create function unconfirm_fact(p_fact uuid) returns void language plpgsql security definer set search_path = public as $$
declare f fact;
begin
  select * into f from fact where id = p_fact for update;
  if not found or may_act(f.tenant_id, auth.uid(), 'verify') is null then
    raise exception 'you are not allowed to change this fact';
  end if;
  if f.status <> 'verified' then
    raise exception 'only a verified fact can be moved back';
  end if;
  delete from fact_confirmation where fact_id = f.id;
  update fact set status = 'draft', verified_by = null, agency_confirmed_by = null, on_word_of = '', verified_at = null where id = f.id;
end $$;
revoke execute on function unconfirm_fact(uuid) from public, anon;
grant  execute on function unconfirm_fact(uuid) to authenticated;

-- ------------------------------------------------------------------ settling a contradiction, now also by the agency on someone's word

drop function resolve_conflict(uuid, text, text);
create function resolve_conflict(p_conflict uuid, p_choice text, p_note text default '', p_on_word_of text default '') returns uuid
language plpgsql security definer set search_path = public as $$
declare
  k fact_conflict; fa fact; fb fact; u uuid := auth.uid(); v_answer uuid; v_keep uuid; v_body text;
  v_note text := btrim(coalesce(p_note, '')); w text := btrim(coalesce(p_on_word_of, '')); role text; vrole text; need smallint; n integer;
begin
  select * into k from fact_conflict where id = p_conflict for update;
  if not found then
    raise exception 'that contradiction does not exist';
  end if;
  role := may_act(k.tenant_id, u, 'answer');
  if u is null or role is null then
    raise exception 'you are not allowed to settle contradictions for this company';
  end if;
  if role = 'agency' and w = '' then
    raise exception 'say on whose word you are settling this';
  end if;
  if k.resolved_at is not null then
    raise exception 'that contradiction has already been settled';
  end if;
  if p_choice not in ('a', 'b', 'both', 'neither') then
    raise exception 'choose a, b, both or neither';
  end if;
  if p_choice = 'neither' and v_note = '' then
    raise exception 'say what the right answer is';
  end if;
  if k.question_id is null then
    raise exception 'that contradiction has no question to answer';
  end if;
  select * into fa from fact where tenant_id = k.tenant_id and id = k.fact_a;
  select * into fb from fact where tenant_id = k.tenant_id and id = k.fact_b;

  v_body := case p_choice
    when 'a'    then 'Correct: ' || fa.statement || ' Not correct: ' || fb.statement
    when 'b'    then 'Correct: ' || fb.statement || ' Not correct: ' || fa.statement
    when 'both' then 'Both statements are correct; this is not a contradiction.'
    else             'Neither statement is correct. The right answer: ' || v_note
  end || case when v_note <> '' and p_choice <> 'neither' then ' Note: ' || v_note else '' end;

  if role = 'member' then
    insert into answer (tenant_id, question_id, body, answered_by) values (k.tenant_id, k.question_id, v_body, u) returning id into v_answer;
  else
    insert into answer (tenant_id, question_id, body, recorded_by_agency, on_word_of) values (k.tenant_id, k.question_id, v_body, u, w) returning id into v_answer;
  end if;
  update question set status = 'answered' where tenant_id = k.tenant_id and id = k.question_id;

  if p_choice in ('a', 'b') then
    v_keep := case p_choice when 'a' then fa.id else fb.id end;
    update fact set status = 'retired' where id = case p_choice when 'a' then fb.id else fa.id end and status <> 'verified';
    update fact set status = 'draft' where id = v_keep and status = 'disputed';
  elsif p_choice = 'both' then
    update fact set status = 'draft' where id in (fa.id, fb.id) and status = 'disputed';
  else
    update fact set status = 'retired' where id in (fa.id, fb.id) and status <> 'verified';
    insert into fact (tenant_id, entity_id, pain_point_id, statement, attribute, unit, kind)
      values (k.tenant_id, fa.entity_id, fa.pain_point_id, v_note, fa.attribute, fa.unit, fa.kind) returning id into v_keep;
  end if;

  if v_keep is not null then                 -- the statement that stands rests on this answer, and is confirmed if the caller may
    insert into fact_source (tenant_id, fact_id, answer_id, quote) values (k.tenant_id, v_keep, v_answer, left(coalesce(nullif(v_note, ''), v_body), 500));
    vrole := may_act(k.tenant_id, u, 'verify');
    if vrole is not null and (select status from fact where id = v_keep) = 'draft' then
      insert into fact_confirmation (tenant_id, fact_id, user_id, on_word_of) values (k.tenant_id, v_keep, u, w) on conflict do nothing;
      select confirmations_needed into need from tenant where id = k.tenant_id;
      select count(*) into n from fact_confirmation where fact_id = v_keep;
      if n >= need then
        if vrole = 'member' then
          update fact set status = 'verified', verified_by = u, verified_at = now() where id = v_keep;
        else
          update fact set status = 'verified', agency_confirmed_by = u, on_word_of = w, verified_at = now() where id = v_keep;
        end if;
      end if;
    end if;
  end if;

  update fact_conflict set resolved_at = now() where id = k.id;
  return v_answer;
end $$;
revoke execute on function resolve_conflict(uuid, text, text, text) from public, anon;
grant  execute on function resolve_conflict(uuid, text, text, text) to authenticated;
