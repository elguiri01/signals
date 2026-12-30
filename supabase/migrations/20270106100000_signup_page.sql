-- Sign-up, step 2: the sign-up page's submission (the free check, or the paid plan), still closed. Both switches
-- are off; while they are, only the addresses the operator has named in signup_settings.test_addresses get through.
--
-- The paid choice changes one thing in billing: the payment comes first and the company is made from it. A
-- completed Checkout that names a sign-up record and no company makes the company, once and only once.

alter table signup_person add column signin_sent_at timestamptz;
create table signup_exception (email text not null, host text not null, allowed_by text not null, at timestamptz not null default now(), primary key (email, host));   -- the operator's hand: this address may run a free check on this website
create table signup_checkout (
  id uuid primary key default gen_random_uuid(), person_id uuid not null references signup_person(id), created_at timestamptz not null default now(),
  state text not null default 'started' check (state in ('started', 'sent', 'paid')),
  stripe_customer_id text, stripe_session_id text, session_url text, session_expires timestamptz
);
create index signup_checkout_person on signup_checkout (person_id);
alter table signup_exception enable row level security; alter table signup_checkout enable row level security;
revoke all on signup_exception, signup_checkout from anon, authenticated;

create function site_host(p text) returns text language sql immutable as $$
  select nullif(regexp_replace(regexp_replace(regexp_replace(lower(trim(coalesce(p, ''))), '^[a-z]+://', ''), '[/?#:].*$', ''), '^www\.', ''), '')
$$;
-- The email's domain and the website's are the same organisation: equal, or one is a subdomain of the other.
create function same_domain(p_email text, p_host text) returns boolean language sql immutable as $$
  select d = p_host or d like '%.' || p_host or p_host like '%.' || d from (select split_part(lower(p_email), '@', 2) as d) x
$$;

create or replace function signup_submit(p jsonb) returns jsonb language plpgsql security definer set search_path = public as $$
declare s signup_settings; w consent_wording; e text := lower(trim(coalesce(p->>'email', ''))); f text := p->>'form'; net text := nullif(p->>'network', '');
        per signup_person; fresh boolean := false; v_news boolean := coalesce((p->>'news')::boolean, false); ch text := p->>'choice';
        nm text := left(trim(coalesce(p->>'name', '')), 120); co text := left(trim(coalesce(p->>'company', '')), 120); v_host text := site_host(p->>'website');
        test boolean; dry boolean := coalesce((p->>'check_only')::boolean, false);
begin
  select * into s from signup_settings;
  if f not in ('early_access', 'signup') then return jsonb_build_object('ok', false, 'why', 'closed'); end if;
  if e !~ '^[^\s@]+@[^\s@]+\.[^\s@]{2,}$' or length(e) > 200 then return jsonb_build_object('ok', false, 'why', 'email'); end if;
  test := e = any (s.test_addresses);
  if f = 'signup' then
    if ch is null or ch not in ('free', 'paid') then return jsonb_build_object('ok', false, 'why', 'choice'); end if;
    if not test and not (case ch when 'free' then s.signup_open else s.signup_paid_open end) then return jsonb_build_object('ok', false, 'why', 'closed'); end if;
  end if;
  if s.terms_version is null or s.privacy_version is null then return jsonb_build_object('ok', false, 'why', 'terms_not_published'); end if;
  if coalesce((p->>'accept')::boolean, false) is not true then return jsonb_build_object('ok', false, 'why', 'accept_needed'); end if;
  select * into w from consent_wording where form = f and current;
  if w.version is null or w.version is distinct from p->>'wording' then return jsonb_build_object('ok', false, 'why', 'stale_form'); end if;
  if f = 'signup' then
    if length(nm) < 2 then return jsonb_build_object('ok', false, 'why', 'name'); end if;
    if length(co) < 2 then return jsonb_build_object('ok', false, 'why', 'company'); end if;
    if v_host is null or v_host !~ '^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$' or length(v_host) > 120 then return jsonb_build_object('ok', false, 'why', 'website'); end if;
    if ch = 'free' and not same_domain(e, v_host) and not exists (select 1 from signup_exception x where x.email = e and x.host = v_host) then
      return jsonb_build_object('ok', false, 'why', 'domain', 'host', v_host);          -- nobody runs a check on someone else's website at our cost
    end if;
  end if;
  -- A sign-up is asked twice: first to check it (counted against the limits here, before the worker looks at the
  -- website), then to record it once the website has answered.
  if f = 'early_access' or dry then
    if (select count(*) from signup_attempt where email = e and at > now() - interval '1 day') >= s.limit_per_email_day
       or (net is not null and (select count(*) from signup_attempt where network = net and at > now() - interval '1 day') >= s.limit_per_network_day) then
      return jsonb_build_object('ok', false, 'why', 'too_many');
    end if;
    insert into signup_attempt (email, network) values (e, net);
  end if;
  if dry then return jsonb_build_object('ok', true, 'checked', true, 'host', v_host); end if;
  if f = 'signup' and coalesce((p->>'site_answers')::boolean, false) is not true then return jsonb_build_object('ok', false, 'why', 'site_down', 'host', v_host); end if;
  select * into per from signup_person where email = e for update;
  if per.id is null then
    insert into signup_person (email, source, accepted_at, terms_version, privacy_version, wording_version, sequence, name, company, website, choice, news, news_at)
    values (e, f, now(), s.terms_version, s.privacy_version, w.version, f = 'early_access', nullif(nm, ''), nullif(co, ''), v_host, ch, f = 'signup' and v_news, case when f = 'signup' and v_news then now() end) returning * into per;
    fresh := true;
  elsif per.tenant_id is not null and f = 'signup' then
    return jsonb_build_object('ok', false, 'why', 'has_account');
  else                                                         -- known already: the acceptance is recorded; unsubscribed and bounced stay as they are
    update signup_person set before_terms = false, accepted_at = now(), terms_version = s.terms_version, privacy_version = s.privacy_version, wording_version = w.version,
           sequence = sequence or f = 'early_access', name = coalesce(nullif(nm, ''), name), company = coalesce(nullif(co, ''), company), website = coalesce(v_host, signup_person.website), choice = coalesce(ch, choice),
           news = signup_person.news or (f = 'signup' and v_news and unsubscribed_at is null), news_at = case when f = 'signup' and v_news and not signup_person.news then now() else news_at end
     where id = per.id returning * into per;
  end if;
  insert into signup_consent (person_id, form, wording_version, terms_version, privacy_version, accepted, news, network) values (per.id, f, w.version, s.terms_version, s.privacy_version, true, f = 'signup' and v_news, net);
  return jsonb_build_object('ok', true, 'person', per.id, 'new', fresh, 'choice', ch, 'host', v_host);
end $$;

-- What the page may show before anyone submits: whether each way in is open, and the free check's numbers.
create function signup_state() returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('free_open', signup_open, 'paid_open', signup_paid_open, 'terms', terms_version is not null and privacy_version is not null, 'terms_url', terms_url, 'privacy_url', privacy_url,
                            'pages', free_pages, 'searches', free_searches, 'rows', free_rows, 'keep_days', free_keep_days,
                            'wording', (select jsonb_build_object('version', version, 'accept', accept_label, 'news', news_label) from consent_wording where form = 'signup' and current))
    from signup_settings
$$;

-- The paid choice: one Checkout for one person. The worker saves each Stripe id here the moment it has it.
create function signup_checkout_begin(p_person uuid) returns uuid language plpgsql security definer set search_path = public as $$
declare per signup_person; op uuid;
begin
  select * into per from signup_person where id = p_person for update;
  if per.id is null or per.choice is distinct from 'paid' or per.accepted_at is null then raise exception 'no paid sign-up on record'; end if;
  if per.tenant_id is not null then raise exception 'this sign-up already has its company'; end if;
  select id into op from signup_checkout where person_id = p_person and state in ('started', 'sent') and created_at > now() - interval '30 minutes' order by created_at desc limit 1;
  if op is null then insert into signup_checkout (person_id) values (p_person) returning id into op; end if;
  return op;
end $$;

create function signup_checkout_ticket(p_op uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('op', k.id, 'person', p.id, 'email', p.email, 'company', p.company, 'has_company', p.tenant_id is not null, 'customer', (select max(x.stripe_customer_id) from signup_checkout x where x.person_id = p.id),
                            'session_url', k.session_url, 'session_expires', k.session_expires, 'setup_fee', (select setup_fee_on from billing_settings))
    from signup_checkout k join signup_person p on p.id = k.person_id where k.id = p_op and k.created_at > now() - interval '30 minutes'
$$;

create function signup_checkout_save(p_op uuid, p_customer text, p_session text, p_url text, p_expires timestamptz) returns void language sql security definer set search_path = public as $$
  update signup_checkout set stripe_customer_id = coalesce(p_customer, stripe_customer_id), stripe_session_id = coalesce(p_session, stripe_session_id), session_url = coalesce(p_url, session_url),
         session_expires = coalesce(p_expires, session_expires), state = case when p_session is not null then 'sent' else state end where id = p_op
$$;

-- Stripe says something about a subscription that names a sign-up record. If it is paid and there is no company
-- yet, the company is made here: once, whatever arrives twice or out of order. Then the event is applied as any other.
create function signup_paid(p_event text, p_type text, p_sub jsonb) returns jsonb language plpgsql security definer set search_path = public as $$
declare per signup_person; pid text := p_sub->'metadata'->>'vc_signup'; st text := p_sub->>'status'; sid text := p_sub->>'id'; cus text := p_sub->>'customer';
        t uuid; pay uuid; base text; v_slug text; n integer := 0; made boolean := false; out text;
begin
  if pid is null or pid !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then raise exception 'not a sign-up'; end if;
  if coalesce((p_sub->>'livemode')::boolean, false) and not (select live_mode from billing_settings) then raise exception 'sandbox only: a live subscription was refused'; end if;
  select * into per from signup_person where id = pid::uuid for update;             -- one at a time for this person
  if per.id is null then return jsonb_build_object('result', 'refused', 'why', 'no such sign-up'); end if;
  if per.tenant_id is null then
    if st not in ('active', 'trialing') then return jsonb_build_object('result', 'not paid yet'); end if;      -- nothing is created and nothing is spent before the payment succeeds
    if cus is null or not exists (select 1 from signup_checkout k where k.person_id = per.id and k.stripe_customer_id = cus) then
      return jsonb_build_object('result', 'refused', 'why', 'the Stripe customer is not the one this sign-up was sent to Checkout with');
    end if;
    base := left(trim(both '-' from regexp_replace(lower(coalesce(per.company, per.website, 'company')), '[^a-z0-9]+', '-', 'g')), 30);
    if length(base) < 2 then base := 'company'; end if;
    v_slug := base;
    while exists (select 1 from tenant where tenant.slug = v_slug) loop n := n + 1; v_slug := base || '-' || n; end loop;
    insert into tenant (slug, name, own_domain, billed_to, settings) values (v_slug, per.company, coalesce(per.website, ''), 'company', jsonb_build_object('signup', per.id, 'unreviewed', true)) returning id into t;
    insert into tracker_state (tenant_id, config) values (t, '{}'::jsonb) on conflict do nothing;
    insert into billing_payer (kind, tenant_id, stripe_customer_id, livemode) values ('company', t, cus, coalesce((p_sub->>'livemode')::boolean, false)) returning id into pay;
    insert into billing_subscription (tenant_id, payer_id, stripe_subscription_id, status) values (t, pay, sid, 'incomplete');
    insert into invite (tenant_id, email, display_name, is_admin, can_answer, can_verify, can_engage, can_approve) values (t, per.email, coalesce(per.name, ''), true, true, true, true, true);
    update signup_person set tenant_id = t where id = per.id;
    update signup_checkout set state = 'paid' where person_id = per.id and stripe_customer_id = cus;
    made := true;
  end if;
  out := billing_apply(p_event, p_type, p_sub);
  select * into per from signup_person where id = per.id;
  return jsonb_build_object('result', out, 'made', made, 'tenant', per.tenant_id, 'email', per.email, 'send_link', per.signin_sent_at is null);
end $$;

create function signup_link_sent(p_person uuid) returns void language sql security definer set search_path = public as $$
  update signup_person set signin_sent_at = coalesce(signin_sent_at, now()) where id = p_person
$$;

revoke all on function signup_submit(jsonb), signup_state(), signup_checkout_begin(uuid), signup_checkout_ticket(uuid), signup_checkout_save(uuid, text, text, text, timestamptz), signup_paid(text, text, jsonb), signup_link_sent(uuid), site_host(text), same_domain(text, text) from public, anon, authenticated;
grant execute on function signup_submit(jsonb), signup_state(), signup_checkout_begin(uuid), signup_checkout_ticket(uuid), signup_checkout_save(uuid, text, text, text, timestamptz), signup_paid(text, text, jsonb), signup_link_sent(uuid), site_host(text), same_domain(text, text) to service_role;
