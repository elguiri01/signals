-- Sign-up, step 1: one record of the people who gave us their details, what they accepted, and the short email
-- sequence for early access. Every switch is off. Nothing here can be read or written from a browser: the tables
-- are closed to anon and authenticated, and every function is for the service role (a worker route or the job
-- runner), except the counts, which are for operators.
--
-- A person cannot accept terms that are not published: while terms_version is null every submission is refused.

create table signup_settings (
  id boolean primary key default true check (id),
  early_access_sequence boolean not null default false,       -- off: the form records people and nothing is sent
  signup_open boolean not null default false,                 -- the free check
  signup_paid_open boolean not null default false,            -- the paid plan from the sign-up page
  terms_version text, privacy_version text, terms_url text, privacy_url text,   -- null until published
  from_email text, from_name text not null default 'VeroContext', reply_to text,   -- an address that is read; null means nothing can be sent
  seq_problem_day integer not null default 3, seq_offer_day integer not null default 7,
  limit_per_email_day integer not null default 3, limit_per_network_day integer not null default 10,
  test_addresses text[] not null default '{}',                -- while sign-up is closed, these addresses may use it
  free_pages integer not null default 50, free_searches integer not null default 10, free_rows integer not null default 3,
  free_cost_stop_usd numeric not null default 10, free_checks_day integer not null default 10, free_keep_days integer not null default 60
);
insert into signup_settings default values;

-- The words a person saw beside the boxes, by version, so an acceptance can always be read back as it was shown.
create table consent_wording (
  version text primary key, form text not null check (form in ('early_access', 'signup')), current boolean not null default false,
  accept_label text not null, news_label text, receive_line text, created_at timestamptz not null default now()
);
create unique index consent_wording_current on consent_wording (form) where current;
insert into consent_wording (version, form, current, accept_label, news_label, receive_line) values
 ('ea-1', 'early_access', true, 'I accept the terms and the privacy policy.', null,
  'You will receive a few emails about how VeroContext works and news of when it opens. Every email has an unsubscribe link.'),
 ('su-1', 'signup', true, 'I accept the terms and the privacy policy.', 'Send me product news by email. Optional.', null);

create table signup_person (
  id uuid primary key default gen_random_uuid(),
  email text not null unique check (email = lower(email)),
  name text, company text, website text,
  source text not null check (source in ('early_access', 'signup')),          -- where they first came from
  choice text check (choice in ('free', 'paid')),
  created_at timestamptz not null default now(),
  before_terms boolean not null default false,                -- on the list before there were terms: accepted nothing, sent nothing
  accepted_at timestamptz, terms_version text, privacy_version text, wording_version text references consent_wording(version),
  sequence boolean not null default false,                    -- asked for the early-access emails by submitting that form
  news boolean not null default false, news_at timestamptz,   -- ticked the optional product-news box
  confirm_token text not null unique default replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''),
  unsub_token text not null unique default replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''),
  confirmed_at timestamptz, unsubscribed_at timestamptz, bounced_at timestamptz,
  tenant_id uuid references tenant(id), user_id uuid
);

-- Every submission, as it was made: the wording shown, its version, the time and what was ticked.
create table signup_consent (
  id bigint generated always as identity primary key, person_id uuid not null references signup_person(id),
  form text not null, at timestamptz not null default now(), wording_version text not null references consent_wording(version),
  terms_version text not null, privacy_version text not null, accepted boolean not null, news boolean not null default false, network text
);
create table signup_attempt (id bigint generated always as identity primary key, at timestamptz not null default now(), email text, network text);
create index signup_attempt_at on signup_attempt (at);

-- The emails, by version. One is sent only if it has been approved, and a changed one needs approving again.
create table email_copy (
  step text not null check (step in ('confirm', 'problem', 'offer')), version integer not null, subject text not null, body text not null,
  facts jsonb, drafted_at timestamptz not null default now(), approved_at timestamptz, approved_by text, primary key (step, version)
);
create table signup_send (
  id bigint generated always as identity primary key, person_id uuid not null references signup_person(id), step text not null, version integer,
  at timestamptz not null default now(), state text not null check (state in ('sent', 'refused', 'failed')), detail text
);
create unique index signup_send_once on signup_send (person_id, step) where state = 'sent';

do $$ declare t text; begin
  foreach t in array array['signup_settings', 'consent_wording', 'signup_person', 'signup_consent', 'signup_attempt', 'email_copy', 'signup_send'] loop
    execute format('alter table %I enable row level security', t);
    execute format('revoke all on %I from anon, authenticated', t);
  end loop;
end $$;

-- A submission from a form. Refuses without the acceptance, with a form that shows old wording, when the terms are
-- not published, and past the limits. The answer never says whether the address was already known.
create function signup_submit(p jsonb) returns jsonb language plpgsql security definer set search_path = public as $$
declare s signup_settings; w consent_wording; e text := lower(trim(coalesce(p->>'email', ''))); f text := p->>'form'; net text := nullif(p->>'network', '');
        per signup_person; fresh boolean := false; news boolean := coalesce((p->>'news')::boolean, false);
begin
  select * into s from signup_settings;
  if f is distinct from 'early_access' then return jsonb_build_object('ok', false, 'why', 'closed'); end if;          -- the sign-up page comes with step 2
  if e !~ '^[^\s@]+@[^\s@]+\.[^\s@]{2,}$' or length(e) > 200 then return jsonb_build_object('ok', false, 'why', 'email'); end if;
  if s.terms_version is null or s.privacy_version is null then return jsonb_build_object('ok', false, 'why', 'terms_not_published'); end if;
  if coalesce((p->>'accept')::boolean, false) is not true then return jsonb_build_object('ok', false, 'why', 'accept_needed'); end if;
  select * into w from consent_wording where form = f and current;
  if w.version is null or w.version is distinct from p->>'wording' then return jsonb_build_object('ok', false, 'why', 'stale_form'); end if;
  if (select count(*) from signup_attempt where email = e and at > now() - interval '1 day') >= s.limit_per_email_day
     or (net is not null and (select count(*) from signup_attempt where network = net and at > now() - interval '1 day') >= s.limit_per_network_day) then
    return jsonb_build_object('ok', false, 'why', 'too_many');
  end if;
  insert into signup_attempt (email, network) values (e, net);
  select * into per from signup_person where email = e;
  if per.id is null then
    insert into signup_person (email, source, accepted_at, terms_version, privacy_version, wording_version, sequence)
    values (e, f, now(), s.terms_version, s.privacy_version, w.version, true) returning * into per;
    fresh := true;
  else                                                         -- known already: the acceptance is recorded; unsubscribed and bounced stay as they are
    update signup_person set before_terms = false, accepted_at = now(), terms_version = s.terms_version, privacy_version = s.privacy_version, wording_version = w.version, sequence = true where id = per.id;
  end if;
  insert into signup_consent (person_id, form, wording_version, terms_version, privacy_version, accepted, news, network) values (per.id, f, w.version, s.terms_version, s.privacy_version, true, false, net);
  return jsonb_build_object('ok', true, 'person', per.id, 'new', fresh);
end $$;

create function signup_confirm(p_token text) returns boolean language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  update signup_person set confirmed_at = coalesce(confirmed_at, now()) where confirm_token = p_token and p_token ~ '^[0-9a-f]{64}$';
  get diagnostics n = row_count; return n = 1;
end $$;

create function signup_unsubscribe(p_token text) returns boolean language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  update signup_person set unsubscribed_at = coalesce(unsubscribed_at, now()), news = false where unsub_token = p_token and p_token ~ '^[0-9a-f]{64}$';
  get diagnostics n = row_count; return n = 1;
end $$;

-- THE one place that says who may be sent which email of the sequence now. The job asks it for the list, and asks
-- it again for the one person at the moment of sending.
create function signup_due(p_person uuid default null) returns table (person_id uuid, email text, step text, version integer, subject text, body text, confirm_token text, unsub_token text)
language sql stable security definer set search_path = public as $$
  with s as (select * from signup_settings),
       c as (select distinct on (step) step, version, subject, body from email_copy where approved_at is not null order by step, version desc),
       ok as (select p.* from signup_person p, s
               where s.early_access_sequence and s.terms_version is not null and s.from_email is not null and s.reply_to is not null
                 and p.sequence and not p.before_terms and p.accepted_at is not null and p.unsubscribed_at is null and p.bounced_at is null
                 and (p_person is null or p.id = p_person)),
       want as (
         select ok.id, 'confirm' as step from ok where ok.confirmed_at is null
         union all select ok.id, 'problem' from ok, s where ok.confirmed_at is not null and ok.accepted_at < now() - make_interval(days => s.seq_problem_day)
         union all select ok.id, 'offer' from ok, s where ok.confirmed_at is not null and ok.accepted_at < now() - make_interval(days => s.seq_offer_day)
                      and exists (select 1 from signup_send d where d.person_id = ok.id and d.step = 'problem' and d.state = 'sent' and d.at < now() - interval '1 day'))
  select ok.id, ok.email, want.step, c.version, c.subject, c.body, ok.confirm_token, ok.unsub_token
    from want join ok on ok.id = want.id join c on c.step = want.step
   where not exists (select 1 from signup_send d where d.person_id = ok.id and d.step = want.step and d.state = 'sent')
     and not exists (select 1 from signup_send d where d.person_id = ok.id and d.step = want.step and d.state <> 'sent' and d.at > now() - interval '6 hours')
   order by ok.accepted_at
$$;

create function signup_sent(p_person uuid, p_step text, p_version integer, p_state text, p_detail text) returns void language sql security definer set search_path = public as $$
  insert into signup_send (person_id, step, version, state, detail) values (p_person, p_step, p_version, p_state, left(p_detail, 300)) on conflict do nothing
$$;

create function signup_bounced(p_emails text[]) returns integer language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  update signup_person set bounced_at = now() where bounced_at is null and email = any (select lower(x) from unnest(p_emails) x);
  get diagnostics n = row_count; return n;
end $$;

-- For operators: how many people are in each state, and the switches. No address leaves the database here.
create function signup_counts() returns jsonb language plpgsql stable security definer set search_path = public as $$
declare s signup_settings;
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  select * into s from signup_settings;
  return jsonb_build_object(
    'switches', jsonb_build_object('early_access_sequence', s.early_access_sequence, 'signup_open', s.signup_open, 'signup_paid_open', s.signup_paid_open),
    'ready', jsonb_build_object('terms', s.terms_version is not null and s.privacy_version is not null, 'reply_to', s.reply_to is not null, 'from', s.from_email is not null,
                                'copy', (select coalesce(jsonb_object_agg(x.step, x.state), '{}'::jsonb) from (select distinct on (step) step, case when approved_at is null then 'drafted' else 'approved' end as state from email_copy order by step, version desc) x)),
    'people', (select jsonb_build_object('recorded', count(*), 'before_terms', count(*) filter (where before_terms), 'accepted', count(*) filter (where accepted_at is not null),
                                         'confirmed', count(*) filter (where confirmed_at is not null), 'unsubscribed', count(*) filter (where unsubscribed_at is not null),
                                         'bounced', count(*) filter (where bounced_at is not null), 'news', count(*) filter (where news),
                                         'early_access', count(*) filter (where source = 'early_access'), 'signup', count(*) filter (where source = 'signup')) from signup_person),
    'sent', (select coalesce(jsonb_object_agg(step, n), '{}'::jsonb) from (select step, count(*) as n from signup_send where state = 'sent' group by step) x),
    'test_addresses', coalesce(array_length(s.test_addresses, 1), 0));
end $$;

revoke all on function signup_submit(jsonb), signup_confirm(text), signup_unsubscribe(text), signup_due(uuid), signup_sent(uuid, text, integer, text, text), signup_bounced(text[]) from public, anon, authenticated;
grant execute on function signup_submit(jsonb), signup_confirm(text), signup_unsubscribe(text), signup_due(uuid), signup_sent(uuid, text, integer, text, text), signup_bounced(text[]) to service_role;
revoke all on function signup_counts() from public, anon;
grant execute on function signup_counts() to authenticated;
