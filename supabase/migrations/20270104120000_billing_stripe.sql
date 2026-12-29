-- Billing, step 3 of billing/README.md: what the Checkout route, the webhook and the nightly re-read need from the
-- database. Stripe is never called from here. The worker and the nightly job call Stripe and hand what Stripe said
-- to these functions.
--
-- Who may call what. billing_checkout_begin is called AS THE SIGNED-IN PERSON, so the database decides whether
-- they may pay for that company. Everything else here is for the service only.

alter table billing_settings add column if not exists live_mode boolean not null default false;      -- sandbox only until Adrian says go
alter table billing_settings add column if not exists portal_configuration text;                      -- made by the catalogue script
alter table billing_payer drop column if exists link_token;                                           -- a checkout is one company's, so the link is too
alter table billing_subscription add column if not exists link_token text unique;

-- One row for each thing we ask Stripe to do, saved before Stripe is called. Its id is the idempotency key, and
-- for a checkout it is also the short-lived ticket the browser is sent to.
create table if not exists billing_operation (
  id uuid primary key default gen_random_uuid(),
  kind text not null check (kind in ('checkout', 'portal', 'upgrade')),
  tenant_id uuid not null references tenant(id),
  payer_id uuid not null references billing_payer(id),
  record_id uuid not null references billing_subscription(id),
  started_by uuid,                                   -- null when opened from a link we sent
  state text not null default 'started' check (state in ('started', 'sent', 'done', 'failed')),
  stripe_session_id text,
  session_url text,
  session_expires timestamptz,
  detail jsonb not null default '{}',
  created_at timestamptz not null default now()
);
create index if not exists billing_operation_tenant on billing_operation (tenant_id, kind, created_at desc);

-- Every webhook event we have acted on, by Stripe's id. Written in the same transaction as what it changed.
create table if not exists billing_event (
  id text primary key,
  type text not null,
  stripe_subscription_id text,
  outcome text not null,
  at timestamptz not null default now()
);

do $$ declare t text; begin
  foreach t in array array['billing_operation', 'billing_event'] loop
    execute format('alter table %I enable row level security', t);
    execute format('revoke all on %I from anon, authenticated', t);
  end loop;
end $$;

-- The payer and the subscription record for a company, made if they are not there. Internal.
create or replace function billing_records(p_tenant uuid) returns billing_subscription language plpgsql security definer set search_path = public as $$
declare c tenant; p uuid; b billing_subscription;
begin
  select * into c from tenant where id = p_tenant;
  if c.billed_to = 'nobody' then raise exception 'this account is not billed'; end if;
  if c.billed_to = 'agency' then
    insert into billing_payer (kind, agency_id) values ('agency', c.agency_id) on conflict (agency_id) do nothing;
    select id into p from billing_payer where agency_id = c.agency_id;
  else
    insert into billing_payer (kind, tenant_id) values ('company', c.id) on conflict (tenant_id) do nothing;
    select id into p from billing_payer where tenant_id = c.id;
  end if;
  insert into billing_subscription (tenant_id, payer_id) values (p_tenant, p) on conflict (tenant_id) do nothing;
  select * into b from billing_subscription where tenant_id = p_tenant for update;
  if b.payer_id <> p then                             -- who pays has changed since the record was made
    if b.status in ('none', 'canceled', 'incomplete_expired') then
      update billing_subscription set payer_id = p where id = b.id returning * into b;
    else
      raise exception 'this company has a subscription under another payer; it must end before the payer changes';
    end if;
  end if;
  return b;
end $$;

create or replace function billing_open_checkout(b billing_subscription, p_by uuid) returns uuid language plpgsql security definer set search_path = public as $$
declare op uuid;
begin
  if b.status in ('active', 'trialing', 'past_due', 'unpaid', 'paused') then raise exception 'this company already has a subscription'; end if;
  select id into op from billing_operation where record_id = b.id and kind = 'checkout' and state in ('started', 'sent') and created_at > now() - interval '20 minutes' order by created_at desc limit 1;
  if op is null then
    insert into billing_operation (kind, tenant_id, payer_id, record_id, started_by) values ('checkout', b.tenant_id, b.payer_id, b.id, p_by) returning id into op;
  end if;
  return op;
end $$;

-- Called as the signed-in person. Says whether they may pay for this company, and if so opens a checkout.
create or replace function billing_checkout_begin(p_tenant uuid) returns uuid language plpgsql security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); ok boolean;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  ok := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin))
     or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if not ok then raise exception 'billing for this company is not yours to change'; end if;
  return billing_open_checkout(billing_records(p_tenant), u);
end $$;
revoke all on function billing_checkout_begin(uuid) from public, anon;
grant execute on function billing_checkout_begin(uuid) to authenticated;

-- A link we sent: the token is the authority, and it opens that one company's checkout and nothing else.
create or replace function billing_link_begin(p_token text) returns uuid language plpgsql security definer set search_path = public as $$
declare b billing_subscription;
begin
  if p_token is null or length(p_token) < 32 then return null; end if;
  select * into b from billing_subscription where link_token = p_token for update;
  if not found then return null; end if;
  return billing_open_checkout(b, null);
end $$;

-- What the worker needs to send a ticket-holder to Stripe. Null when the ticket is unknown or older than 30 minutes.
create or replace function billing_ticket(p_op uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('op', o.id, 'state', o.state, 'tenant_id', o.tenant_id, 'company', t.name, 'record', o.record_id, 'payer', o.payer_id,
           'payer_name', case p.kind when 'agency' then (select name from agency where id = p.agency_id) else t.name end,
           'customer', p.stripe_customer_id, 'session_url', o.session_url, 'session_expires', o.session_expires,
           'status', b.status, 'setup_fee', (select setup_fee_on from billing_settings), 'live_mode', (select live_mode from billing_settings))
    from billing_operation o join tenant t on t.id = o.tenant_id join billing_payer p on p.id = o.payer_id join billing_subscription b on b.id = o.record_id
   where o.id = p_op and o.kind = 'checkout' and o.created_at > now() - interval '30 minutes'
$$;

-- Save every Stripe id as soon as it arrives.
create or replace function billing_save(p_op uuid, p_customer text, p_session text, p_url text, p_expires timestamptz, p_livemode boolean) returns void language plpgsql security definer set search_path = public as $$
declare o billing_operation; have text;
begin
  if coalesce(p_livemode, false) and not (select live_mode from billing_settings) then raise exception 'sandbox only: a live Stripe object was refused'; end if;
  select * into o from billing_operation where id = p_op for update;
  if not found then raise exception 'no such operation'; end if;
  if p_customer is not null then
    select stripe_customer_id into have from billing_payer where id = o.payer_id for update;
    if have is null then update billing_payer set stripe_customer_id = p_customer, livemode = coalesce(p_livemode, false) where id = o.payer_id;
    elsif have <> p_customer then raise exception 'this payer already has a different Stripe customer';
    end if;
  end if;
  if p_session is not null then
    update billing_operation set stripe_session_id = p_session, session_url = p_url, session_expires = p_expires, state = 'sent' where id = p_op;
  end if;
end $$;

-- Apply a subscription as Stripe has just reported it. p_sub is the subscription fetched from Stripe by id, never
-- the copy inside a webhook. With an event id (a webhook) the id is recorded in this same transaction, and a
-- second copy of the same event does nothing. Without one (the nightly re-read) it only corrects our copy.
--   applied    our copy now says what Stripe says
--   duplicate  this event was handled before
--   refused    the subscription is not the one on record, or not this payer's: recorded, nothing changed
-- Raises 'not saved yet' when our record does not exist, so the caller answers with an error and Stripe sends the
-- event again.
create or replace function billing_apply(p_event text, p_type text, p_sub jsonb) returns text language plpgsql security definer set search_path = public as $$
declare b billing_subscription; rec text := p_sub->'metadata'->>'vc_subscription'; sid text := p_sub->>'id'; cus text; pend timestamptz; it jsonb; st text := p_sub->>'status'; why text := '';
begin
  if sid is null or st is null then raise exception 'not a subscription'; end if;
  if coalesce((p_sub->>'livemode')::boolean, false) and not (select live_mode from billing_settings) then raise exception 'sandbox only: a live subscription was refused'; end if;
  if p_event is not null then
    insert into billing_event (id, type, stripe_subscription_id, outcome) values (p_event, p_type, sid, 'applied') on conflict (id) do nothing;
    if not found then return 'duplicate'; end if;
  end if;
  if rec ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then
    select * into b from billing_subscription where id = rec::uuid for update;
  else
    select * into b from billing_subscription where stripe_subscription_id = sid for update;
  end if;
  if b.id is null then raise exception 'not saved yet' using errcode = 'VC001'; end if;
  select stripe_customer_id into cus from billing_payer where id = b.payer_id;
  if cus is null then raise exception 'not saved yet' using errcode = 'VC001'; end if;           -- the customer id has not been stored: let Stripe send it again
  if cus <> coalesce(p_sub->>'customer', '') then why := 'the subscription belongs to a different Stripe customer from the one on record';
  elsif b.stripe_subscription_id is not null and b.stripe_subscription_id <> sid and b.status not in ('none', 'canceled', 'incomplete_expired') then why := 'the company has a different subscription on record';
  elsif b.stripe_subscription_id is not null and b.stripe_subscription_id <> sid and st in ('canceled', 'incomplete_expired') then why := 'an ended subscription that is not the one on record';
  end if;
  if why <> '' then
    if p_event is not null then update billing_event set outcome = 'refused: ' || why where id = p_event; end if;
    return 'refused';
  end if;
  select to_timestamp(min((i->>'current_period_end')::bigint)), coalesce(jsonb_object_agg(coalesce(i->'price'->>'lookup_key', i->'price'->>'id'), coalesce((i->>'quantity')::int, 1)), '{}'::jsonb)
    into pend, it from jsonb_array_elements(coalesce(p_sub->'items'->'data', '[]'::jsonb)) i;
  if pend is null and p_sub->>'current_period_end' is not null then pend := to_timestamp((p_sub->>'current_period_end')::bigint); end if;
  update billing_subscription set stripe_subscription_id = sid, status = st, items = coalesce(it, '{}'::jsonb), current_period_end = pend,
         cancel_at = case when p_sub->>'cancel_at' is not null then to_timestamp((p_sub->>'cancel_at')::bigint) when coalesce((p_sub->>'cancel_at_period_end')::boolean, false) then pend end,
         first_failed_at = case when st = 'past_due' then coalesce(first_failed_at, now()) end,
         livemode = coalesce((p_sub->>'livemode')::boolean, false), read_at = now(), updated_at = now()
   where id = b.id;
  if st in ('active', 'trialing', 'past_due') then perform apply_entitlement(b.tenant_id); end if;   -- an ended subscription keeps its last limits on record: nothing held is removed, and paid work is stopped by its status
  update billing_operation set state = 'done' where record_id = b.id and kind = 'checkout' and state in ('started', 'sent') and st in ('active', 'trialing');
  return 'applied';
end $$;

-- The token for a link we send. Made once; the same link keeps working until the company has a subscription.
create or replace function billing_link_token(p_tenant uuid) returns text language plpgsql security definer set search_path = public as $$
declare b billing_subscription;
begin
  b := billing_records(p_tenant);
  if b.link_token is null then
    update billing_subscription set link_token = encode(gen_random_bytes(24), 'hex') where id = b.id returning * into b;
  end if;
  return b.link_token;
end $$;

do $$ declare f text; begin
  foreach f in array array['billing_records(uuid)', 'billing_open_checkout(billing_subscription, uuid)', 'billing_link_begin(text)', 'billing_ticket(uuid)',
                           'billing_save(uuid, text, text, text, timestamptz, boolean)', 'billing_apply(text, text, jsonb)', 'billing_link_token(uuid)'] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to service_role', f);
  end loop;
end $$;

-- The Billing page also needs to know whether a checkout is waiting for Stripe's confirmation.
create or replace function my_billing(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; st jsonb; u uuid := auth.uid(); adm boolean; agy boolean; pays boolean; waiting boolean;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  adm := exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin);
  agy := is_agency_person(p_tenant, u);
  pays := (c.billed_to = 'company' and adm) or (c.billed_to = 'agency' and agy);
  st := company_standing(p_tenant);
  if c.billed_to = 'nobody' then
    return jsonb_build_object('billed_to', 'nobody', 'payer', false, 'limits', st->'limits', 'use', st->'use');
  end if;
  if not pays then
    return jsonb_build_object('billed_to', c.billed_to, 'payer', false, 'runs', st->'runs');
  end if;
  waiting := st->>'state' = 'not_started' and exists (select 1 from billing_operation o where o.tenant_id = p_tenant and o.kind = 'checkout' and o.state = 'sent' and o.created_at > now() - interval '1 day');
  return jsonb_build_object('billed_to', c.billed_to, 'payer', true, 'runs', st->'runs', 'why', st->'why', 'state', st->'state', 'grace_until', st->'grace_until', 'ends_on', st->'ends_on',
    'period_end', st->'period_end', 'upgrades', st->'upgrades', 'items', st->'items', 'limits', st->'limits', 'use', st->'use', 'confirmed', (st->>'read_at') is not null,
    'checkout_sent', waiting, 'setup_fee', (select setup_fee_on from billing_settings));
end $$;
revoke all on function my_billing(uuid) from public, anon;
grant execute on function my_billing(uuid) to authenticated;
