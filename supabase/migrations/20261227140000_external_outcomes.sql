-- 20261227140000_external_outcomes.sql -- What deciding an external contradiction does.
-- "Ours is wrong": the person gives the right statement. Our fact is retired and the right statement stands in its
--   place, resting on their answer, exactly as when neither side of an internal contradiction is right.
-- "Their site is wrong": it joins a list of corrections for that site, which the company or its agency raises with
--   the site and then marks as raised. We never contact the site.

alter table external_conflict
  add column correct_statement text not null default '',
  add column new_fact_id uuid,
  add column answer_id   uuid,
  add column raised_at   timestamptz,
  add column raised_by   uuid;

drop function decide_external_conflict(uuid, text, text);
create function decide_external_conflict(p_conflict uuid, p_choice text, p_on_word_of text default '', p_correct text default '') returns void
language plpgsql security definer set search_path = public as $$
declare
  k external_conflict; f fact; u uuid := auth.uid(); w text := btrim(coalesce(p_on_word_of, '')); right_ text := btrim(coalesce(p_correct, ''));
  role text; vrole text; need smallint; n integer; q uuid; a uuid; nf uuid; site text; addr text; body text;
begin
  select * into k from external_conflict where id = p_conflict for update;
  if not found or u is null or not can_review(k.tenant_id) then
    raise exception 'you are not allowed to decide this';
  end if;
  if p_choice not in ('open', 'theirs_wrong', 'ours_wrong', 'not_conflict') then
    raise exception 'unknown choice';
  end if;
  if k.status = 'ours_wrong' then
    raise exception 'this one changed our facts and cannot be decided again; correct the new fact instead';
  end if;
  role := case when exists (select 1 from member m where m.tenant_id = k.tenant_id and m.user_id = u) then 'member' else 'agency' end;
  if role = 'agency' and p_choice in ('theirs_wrong', 'ours_wrong') and w = '' then
    raise exception 'say on whose word at the company you are recording this';
  end if;

  if p_choice = 'ours_wrong' then
    if length(right_) < 3 or length(right_) > 600 then
      raise exception 'say what the right statement is';
    end if;
    if may_act(k.tenant_id, u, 'answer') is null then
      raise exception 'you are not allowed to record answers for this company';
    end if;
    select * into f from fact where id = k.fact_id for update;
    select s.domain, p.url into site, addr from external_page p join external_source s on s.id = p.source_id where p.id = k.page_id;
    insert into question (tenant_id, body, why_asked, origin, status, priority)
      values (k.tenant_id, left('Our documents say: ' || f.statement || ' ' || site || ' says: ' || k.their_statement || ' Which is right?', 900),
              left('A website the company follows disagrees with its documents. ' || addr, 600), 'conflict', 'answered', 2) returning id into q;
    body := 'Our statement was not correct: ' || f.statement || ' The right answer: ' || right_;
    if role = 'member' then
      insert into answer (tenant_id, question_id, body, answered_by) values (k.tenant_id, q, body, u) returning id into a;
    else
      insert into answer (tenant_id, question_id, body, recorded_by_agency, on_word_of) values (k.tenant_id, q, body, u, w) returning id into a;
    end if;
    insert into question_link (tenant_id, question_id, fact_id) values (k.tenant_id, q, f.id);
    update fact set status = 'retired' where id = f.id;
    insert into fact (tenant_id, entity_id, pain_point_id, statement, attribute, unit, kind)
      values (k.tenant_id, f.entity_id, f.pain_point_id, right_, f.attribute, f.unit, f.kind) returning id into nf;
    insert into fact_source (tenant_id, fact_id, answer_id, quote) values (k.tenant_id, nf, a, left(right_, 500));
    vrole := may_act(k.tenant_id, u, 'verify');
    if vrole is not null then
      insert into fact_confirmation (tenant_id, fact_id, user_id, on_word_of) values (k.tenant_id, nf, u, w) on conflict do nothing;
      select confirmations_needed into need from tenant where id = k.tenant_id;
      select count(*) into n from fact_confirmation where fact_id = nf;
      if n >= need then
        if vrole = 'member' then
          update fact set status = 'verified', verified_by = u, verified_at = now() where id = nf;
        else
          update fact set status = 'verified', agency_confirmed_by = u, on_word_of = w, verified_at = now() where id = nf;
        end if;
      end if;
    end if;
    update external_conflict set status = 'ours_wrong', on_word_of = case when role = 'member' then '' else left(w, 300) end, decided_by = u, decided_at = now(),
           correct_statement = right_, new_fact_id = nf, answer_id = a where id = k.id;
    return;
  end if;

  update external_conflict set status = p_choice, on_word_of = case when p_choice = 'open' or role = 'member' then '' else left(w, 300) end,
         decided_by = case when p_choice = 'open' then null else u end, decided_at = case when p_choice = 'open' then null else now() end,
         raised_at = null, raised_by = null
  where id = k.id;
end $$;

-- The corrections to raise with each outside site, and marking them raised.
create function external_corrections(p_tenant uuid)
returns table (id uuid, domain text, url text, page_title text, product text, their_statement text, their_quote text, our_statement text, our_sources text, decided_at timestamptz, raised_at timestamptz)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  select k.id, x.domain, p.url, p.title, e.name, k.their_statement, k.their_quote, f.statement,
         (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id), k.decided_at, k.raised_at
  from external_conflict k join fact f on f.id = k.fact_id left join entity e on e.id = f.entity_id
       join external_page p on p.id = k.page_id join external_source x on x.id = p.source_id
  where k.tenant_id = p_tenant and k.status = 'theirs_wrong'
  order by (k.raised_at is not null), x.domain, e.name, k.decided_at
  limit 500;
end $$;

create function mark_corrections_raised(p_ids uuid[], p_raised boolean default true) returns integer language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  if auth.uid() is null or exists (select 1 from external_conflict k where k.id = any (p_ids) and not can_write(k.tenant_id)) then
    raise exception 'only the company''s admin or its agency can mark corrections as raised';
  end if;
  update external_conflict set raised_at = case when p_raised then now() end, raised_by = case when p_raised then auth.uid() end
    where id = any (p_ids) and status = 'theirs_wrong';
  get diagnostics n = row_count;
  return n;
end $$;

drop function external_conflicts(uuid, text);
create function external_conflicts(p_tenant uuid, p_status text default 'open')
returns table (id uuid, status text, product text, note text, our_statement text, our_status text, our_sources text, our_quote text,
               their_domain text, their_url text, their_title text, their_statement text, their_quote text, their_read timestamptz,
               on_word_of text, decided_at timestamptz, created_at timestamptz, correct_statement text, new_status text)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  select k.id, k.status, e.name, k.note, f.statement, f.status::text,
         (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id),
         (select s.quote from fact_source s where s.fact_id = f.id and s.quote is not null and s.document_id is not null order by s.id limit 1),
         x.domain, p.url, p.title, k.their_statement, k.their_quote, p.fetched_at, k.on_word_of, k.decided_at, k.created_at,
         k.correct_statement, (select g.status::text from fact g where g.id = k.new_fact_id)
  from external_conflict k join fact f on f.id = k.fact_id left join entity e on e.id = f.entity_id
       join external_page p on p.id = k.page_id join external_source x on x.id = p.source_id
  where k.tenant_id = p_tenant
    and case when p_status = 'open' then k.status = 'open' and x.status = 'tracked' and f.status <> 'retired' else k.status <> 'open' end
  order by k.decided_at desc nulls last, e.name, k.created_at
  limit 300;
end $$;

revoke execute on function decide_external_conflict(uuid, text, text, text), external_corrections(uuid), mark_corrections_raised(uuid[], boolean), external_conflicts(uuid, text) from public, anon;
grant  execute on function decide_external_conflict(uuid, text, text, text), external_corrections(uuid), mark_corrections_raised(uuid[], boolean), external_conflicts(uuid, text) to authenticated;
