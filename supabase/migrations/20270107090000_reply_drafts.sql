-- Draft forum replies (Adrian, 30 December 2026).
--   A draft is written only for a conversation a person picks; the company or its agency may ask.
--   Whether a reply may name the company's products is a rule kept per company, per forum. It ships off.
--   The person asking can change it for the one draft, and can ask for the forum's rule to be changed with it.
--   The disclosure line is the company's own wording, and is put at the head of the company's first reply in a conversation.
--   The software never posts. A draft is recorded as posted only by a person at the company (the existing trigger).

alter table community add column if not exists reply_names_products boolean not null default false;

alter table draft_reply
  add column if not exists state text not null default 'written' check (state in ('writing', 'written', 'none', 'failed')),
  add column if not exists reason text not null default '',
  add column if not exists requested_by uuid,
  add column if not exists names_products boolean not null default false,
  add column if not exists with_disclosure boolean not null default true,
  add column if not exists fact_ids uuid[] not null default '{}',
  add column if not exists edited_by uuid,
  add column if not exists edited_at timestamptz,
  add column if not exists written_at timestamptz;
alter table draft_reply alter column body set default '';
create index if not exists draft_reply_thread on draft_reply (tenant_id, thread_id, created_at desc);

create or replace function reply_disclosure(p_tenant uuid) returns text language sql stable security definer set search_path = public as $$
  select coalesce(nullif(btrim(t.settings->'replies'->>'disclosure'), ''), 'I work for ' || t.name || '.') from tenant t where t.id = p_tenant
$$;

-- Who may ask for, change or discard a draft: a person at the company allowed to engage, or its agency.
create or replace function reply_may(p_tenant uuid) returns boolean language sql stable security definer set search_path = public as $$
  select auth.uid() is not null and (member_can(p_tenant, auth.uid(), 'engage') or is_agency_person(p_tenant, auth.uid()))
$$;

create or replace function reply_disclosure_set(p_tenant uuid, p_text text) returns text language plpgsql security definer set search_path = public as $$
declare txt text := btrim(regexp_replace(coalesce(p_text, ''), '\s+', ' ', 'g'));
begin
  if not member_can(p_tenant, auth.uid(), 'engage') then
    raise exception 'only a person at the company who is allowed to engage can change how the company introduces itself';
  end if;
  if txt <> '' and (length(txt) < 10 or length(txt) > 300) then
    raise exception 'write one or two sentences, 10 to 300 characters, or leave it empty to go back to the standard line';
  end if;
  update tenant set settings = jsonb_set(coalesce(settings, '{}'::jsonb), '{replies}', coalesce(settings->'replies', '{}'::jsonb) || jsonb_build_object('disclosure', txt)) where id = p_tenant;
  return reply_disclosure(p_tenant);
end $$;

-- What the page needs before a person asks: the forum's rule, the disclosure line, whether this would be the first reply, and the drafts so far.
create or replace function reply_view(p_thread uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare th thread; cm community; first boolean;
begin
  select * into th from thread where id = p_thread;
  if th.id is null or th.tenant_id not in (select my_tenants()) then
    raise exception 'not your company';
  end if;
  select * into cm from community where id = th.community_id;
  first := not exists (select 1 from mark m where m.tenant_id = th.tenant_id and m.thread_id = th.id and m.status = 'commented')
       and not exists (select 1 from draft_reply d where d.tenant_id = th.tenant_id and d.thread_id = th.id and d.status = 'posted');
  return jsonb_build_object(
    'may', reply_may(th.tenant_id), 'may_post', member_can(th.tenant_id, auth.uid(), 'engage'),
    'place', cm.place, 'stance', coalesce(cm.rules->>'stance', ''), 'headline', coalesce(cm.rules->>'headline', ''),
    'names_products', cm.reply_names_products, 'first', first, 'disclosure', reply_disclosure(th.tenant_id),
    'drafts', coalesce((select jsonb_agg(jsonb_build_object('id', d.id, 'state', d.state, 'status', d.status, 'body', d.body, 'reason', d.reason,
        'names_products', d.names_products, 'with_disclosure', d.with_disclosure, 'created_at', d.created_at, 'written_at', d.written_at, 'edited_at', d.edited_at,
        'facts', (select coalesce(jsonb_agg(f.statement), '[]'::jsonb) from fact f where f.id = any(d.fact_ids))) order by d.created_at desc)
      from draft_reply d where d.tenant_id = th.tenant_id and d.thread_id = th.id and d.status <> 'discarded'), '[]'::jsonb));
end $$;

create or replace function reply_request(p_thread uuid, p_names_products boolean default null, p_remember boolean default false) returns jsonb
language plpgsql security definer set search_path = public as $$
declare th thread; cm community; names boolean; first boolean; d uuid;
begin
  select * into th from thread where id = p_thread;
  if th.id is null or not reply_may(th.tenant_id) then
    raise exception 'only a person at the company who is allowed to engage, or its agency, can ask for a draft';
  end if;
  if not th.listed then
    raise exception 'that conversation is not on the list';
  end if;
  select * into cm from community where id = th.community_id;
  if coalesce(cm.rules->>'stance', '') = 'prohibited' then
    return jsonb_build_object('ok', false, 'why', 'prohibited', 'message', 'This forum''s rules do not allow a company to post, so we do not draft a reply for it.');
  end if;
  names := coalesce(p_names_products, cm.reply_names_products);
  if p_remember and p_names_products is not null then
    update community set reply_names_products = p_names_products where id = cm.id;
  end if;
  select id into d from draft_reply where tenant_id = th.tenant_id and thread_id = th.id and state = 'writing' and created_at > now() - interval '15 minutes' limit 1;
  if d is not null then
    return jsonb_build_object('ok', true, 'draft', d, 'already', true);
  end if;
  first := not exists (select 1 from mark m where m.tenant_id = th.tenant_id and m.thread_id = th.id and m.status = 'commented')
       and not exists (select 1 from draft_reply x where x.tenant_id = th.tenant_id and x.thread_id = th.id and x.status = 'posted');
  insert into draft_reply (tenant_id, thread_id, body, state, requested_by, names_products, with_disclosure)
    values (th.tenant_id, th.id, '', 'writing', auth.uid(), names, first) returning id into d;
  insert into job (tenant_id, kind, args, requested_by, max_attempts) values (th.tenant_id, 'replies.draft', jsonb_build_object('draft', d), auth.uid(), 2);
  return jsonb_build_object('ok', true, 'draft', d);
end $$;

create or replace function reply_save(p_draft uuid, p_body text) returns jsonb language plpgsql security definer set search_path = public as $$
declare d draft_reply; txt text := btrim(coalesce(p_body, ''));
begin
  select * into d from draft_reply where id = p_draft;
  if d.id is null or not reply_may(d.tenant_id) then
    raise exception 'only a person at the company who is allowed to engage, or its agency, can change a draft';
  end if;
  if d.status = 'posted' then raise exception 'this reply is recorded as posted and is kept as it was'; end if;
  if length(txt) < 20 or length(txt) > 6000 then raise exception 'a reply is 20 to 6000 characters'; end if;
  update draft_reply set body = txt, state = 'written', edited_by = auth.uid(), edited_at = now() where id = p_draft;
  return jsonb_build_object('ok', true);
end $$;

create or replace function reply_discard(p_draft uuid) returns jsonb language plpgsql security definer set search_path = public as $$
declare d draft_reply;
begin
  select * into d from draft_reply where id = p_draft;
  if d.id is null or not reply_may(d.tenant_id) then
    raise exception 'only a person at the company who is allowed to engage, or its agency, can discard a draft';
  end if;
  if d.status = 'posted' then raise exception 'this reply is recorded as posted and is kept'; end if;
  update draft_reply set status = 'discarded' where id = p_draft;
  return jsonb_build_object('ok', true);
end $$;

-- "I posted this": only a person at the company, under their own name. The trigger on draft_reply checks it again.
create or replace function reply_posted(p_draft uuid) returns jsonb language plpgsql security definer set search_path = public as $$
declare d draft_reply;
begin
  select * into d from draft_reply where id = p_draft;
  if d.id is null or not member_can(d.tenant_id, auth.uid(), 'engage') then
    raise exception 'a reply is recorded as posted only by the person at the company who posted it';
  end if;
  if d.state <> 'written' or d.status = 'discarded' then raise exception 'there is no written draft to record'; end if;
  update draft_reply set status = 'posted', posted_by = auth.uid(), posted_at = now() where id = p_draft;
  insert into mark (tenant_id, thread_id, status, reason, note, marked_by, marked_at) values (d.tenant_id, d.thread_id, 'commented', '', '', auth.uid(), now())
    on conflict (tenant_id, thread_id) do update set status = 'commented', marked_by = excluded.marked_by, marked_at = excluded.marked_at;
  return jsonb_build_object('ok', true);
end $$;

revoke all on function reply_disclosure(uuid), reply_may(uuid), reply_disclosure_set(uuid, text), reply_view(uuid), reply_request(uuid, boolean, boolean), reply_save(uuid, text), reply_discard(uuid), reply_posted(uuid) from public, anon;
grant execute on function reply_disclosure_set(uuid, text), reply_view(uuid), reply_request(uuid, boolean, boolean), reply_save(uuid, text), reply_discard(uuid), reply_posted(uuid) to authenticated;
grant execute on function reply_disclosure(uuid), reply_may(uuid) to authenticated, service_role;
