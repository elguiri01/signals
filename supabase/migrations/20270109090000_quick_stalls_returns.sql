-- Three additions to sign-up and the free check (Adrian, 31 December 2026). All ship behind the existing switches, off.
--   1. A first finding inside a minute: a quick read of the home page and the pages it links to most prominently.
--   2. A visible failure: expected and longest times a stage, stalls found, retried once, shown, and the operator told.
--   3. The return link after an abandoned Checkout: two emails at most, a one-use link, a fresh Checkout on click.
-- Numbers in the settings below are Adrian's proposals in square brackets, or mine where he gave none (marked).

alter table signup_settings
  add column if not exists quick_cost_usd numeric not null default 0.25,           -- [0.25] the quick stage's own cost limit
  add column if not exists quick_pages integer not null default 8,                 -- [8] and its page limit
  add column if not exists quick_show_at_once boolean not null default true,       -- option (a): the findings show in the browser that submitted. Off is option (b)
  add column if not exists quick_seconds_aim integer not null default 60,          -- [60]
  add column if not exists checkout_return_emails boolean not null default false,  -- the switch. Off
  add column if not exists return_first_minutes integer not null default 60,       -- [1 hour]
  add column if not exists return_second_hours integer not null default 24,        -- [the next day]
  add column if not exists return_link_days integer not null default 7,            -- [7 days]
  add column if not exists return_news_only boolean not null default true,         -- only people who ticked the product-news box, until the solicitor says otherwise (mine)
  add column if not exists stall_pickup_s integer not null default 180,            -- a job due and not picked up for this long: the worker is not running (mine)
  add column if not exists stall_heartbeat_s integer not null default 150,         -- a running job beats every 60 seconds; silent this long, it has stopped (mine)
  add column if not exists setup_watch_days integer not null default 7;            -- how long after paying a company's first jobs count as its set-up (mine)

-- ------------------------------------------------------------------ 1. the quick stage
create table free_quick (
  id               uuid primary key default gen_random_uuid(),
  key              text not null default replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''),   -- the one-time page is opened with this
  person_id        uuid references signup_person (id) on delete cascade,
  tenant_id        uuid references tenant (id) on delete cascade,
  host             text not null,
  company          text not null default '',
  test             boolean not null default false,
  state            text not null default 'queued' check (state in ('queued', 'working', 'done', 'failed')),
  attempts         integer not null default 0,
  submitted_at     timestamptz not null default now(),      -- when the person pressed the button
  started_at       timestamptz,
  first_finding_at timestamptz,
  finished_at      timestamptz,
  seconds          numeric,                                 -- from the button to the first finding
  pages_read       integer not null default 0,
  findings         jsonb not null default '{}',
  cost_usd         numeric not null default 0,
  note             text not null default ''
);
create unique index free_quick_one_a_website on free_quick (host) where not test;
create unique index free_quick_one_a_person on free_quick (person_id) where person_id is not null;
create index free_quick_tenant on free_quick (tenant_id);
alter table free_quick enable row level security;
revoke all on free_quick from anon, authenticated;

alter table free_check add column if not exists first_finding_seconds numeric;

-- Asked by the worker when a free sign-up has passed every check the form makes (the hidden field, the domain match,
-- the tries allowed a day, the website answering). The guards that belong to the check itself are held here, before
-- anything is read or spent: one for each website, not a customer already, and the day's allowance.
create or replace function quick_begin(p_person uuid) returns jsonb language plpgsql security definer set search_path = public as $$
declare s signup_settings; per signup_person; q free_quick; v_test boolean; d date := (now() at time zone 'utc')::date;
begin
  select * into s from signup_settings;
  select * into per from signup_person where id = p_person for update;
  if per.id is null or per.choice is distinct from 'free' or per.accepted_at is null or per.tenant_id is not null or per.website is null then return jsonb_build_object('ok', false, 'why', 'not_a_free_signup'); end if;
  select * into q from free_quick where person_id = per.id;
  if q.id is not null then return jsonb_build_object('ok', true, 'id', q.id, 'key', q.key, 'show', s.quick_show_at_once, 'again', true); end if;
  v_test := lower(per.email) = any (select lower(x) from unnest(s.test_addresses) x);
  if not v_test then
    if not s.signup_open then return jsonb_build_object('ok', false, 'why', 'closed'); end if;
    if not same_domain(per.email, per.website) and not exists (select 1 from signup_exception x where x.email = lower(per.email) and x.host = per.website) then return jsonb_build_object('ok', false, 'why', 'domain'); end if;
    perform pg_advisory_xact_lock(hashtext('free_check:' || per.website));
    if exists (select 1 from free_check where host = per.website and not test) or exists (select 1 from free_quick where host = per.website and not test) then return jsonb_build_object('ok', false, 'why', 'already_checked'); end if;
    if exists (select 1 from tenant x where site_host(x.own_domain) = per.website) or exists (select 1 from source x where x.kind = 'website' and site_host(x.config->>'domain') = per.website) then
      return jsonb_build_object('ok', false, 'why', 'already_customer');
    end if;
    perform pg_advisory_xact_lock(hashtext('free_check:day'));
    if (select count(*) from free_quick where not test and (submitted_at at time zone 'utc')::date = d) >= s.free_checks_day then return jsonb_build_object('ok', false, 'why', 'day'); end if;
  end if;
  insert into free_quick (person_id, host, company, test) values (per.id, per.website, coalesce(per.company, ''), v_test) returning * into q;
  return jsonb_build_object('ok', true, 'id', q.id, 'key', q.key, 'show', s.quick_show_at_once);
end $$;

-- What the one-time page may show: the few public findings and nothing else. No name, no email, no cost.
create or replace function quick_public(q free_quick) returns jsonb language sql stable set search_path = public as $$
  select jsonb_build_object('state', q.state, 'website', q.host, 'pages_read', q.pages_read, 'full_pages', (select free_pages from signup_settings),
    'facts', coalesce(q.findings->'facts', '[]'::jsonb), 'contradiction', q.findings->'contradiction',
    'none_yet', q.state = 'done' and q.findings->'contradiction' is null, 'could_not', q.state = 'failed' or (q.state = 'done' and jsonb_array_length(coalesce(q.findings->'facts', '[]'::jsonb)) = 0))
$$;

create or replace function quick_view(p_id uuid, p_key text) returns jsonb language sql stable security definer set search_path = public as $$
  select quick_public(q) from free_quick q
   where q.id = p_id and q.key = p_key and q.submitted_at > now() - interval '1 day' and (select quick_show_at_once from signup_settings)
$$;

-- A free check always has its quick stage. One made at the form is joined to the company here, with what it cost;
-- a check that has none (the display is off, or it was refused at the form) gets one now, timed from the button.
create or replace function free_check_quick() returns trigger language plpgsql security definer set search_path = public as $$
declare q free_quick; pressed timestamptz;
begin
  if new.person_id is not null then select * into q from free_quick where person_id = new.person_id; end if;
  if q.id is not null then
    update free_quick set tenant_id = new.tenant_id where id = q.id;
    update spend set tenant_id = new.tenant_id where tenant_id is null and step = 'free.quick' and what like 'quick ' || q.id::text || '%';
    update free_check set first_finding_seconds = q.seconds where id = new.id and q.seconds is not null;
  else
    select max(at) into pressed from signup_consent where person_id = new.person_id and form = 'signup';
    begin
      insert into free_quick (person_id, tenant_id, host, company, test, submitted_at)
        values (new.person_id, new.tenant_id, new.host, (select name from tenant where id = new.tenant_id), new.test, coalesce(pressed, now()));
    exception when unique_violation then null;                 -- somebody else's quick read of this website stands; this check goes without
    end;
  end if;
  return new;
end $$;
create trigger free_check_quick after insert on free_check for each row execute function free_check_quick();

-- ------------------------------------------------------------------ 2. expected and longest times, and what has stalled
create table stage_time (
  kind       text primary key,
  label      text not null,
  expected_s integer not null,          -- past this the page says it is taking longer than usual
  longest_s  integer not null check (longest_s >= expected_s)
);
-- Set from the one measured run (Lisclare, 30 December 2026: 246, 229, 68, 63, 797, 355 and 1 seconds), with room. Mine, to be confirmed.
insert into stage_time (kind, label, expected_s, longest_s) values
  ('free.quick', 'The first look at your website', 45, 120),
  ('free.scan', 'Reading your website', 360, 1200), ('free.facts', 'Finding the facts it states', 360, 1200),
  ('free.check', 'Checking each fact against its source, and for contradictions', 180, 900),
  ('free.setup', 'Working out what you sell and the problems your customers have', 180, 900),
  ('free.forums', 'Looking for forum conversations in your field', 1200, 2700),
  ('free.outside', 'Finding other websites that describe what you sell, and comparing them', 600, 1800),
  ('free.finish', 'Putting the results together', 30, 300),
  ('truth.rescan', 'Reading your website', 1200, 3600);
alter table stage_time enable row level security;
revoke all on stage_time from anon, authenticated;

create table stall_item (
  id             bigint generated always as identity primary key,
  tenant_id      uuid references tenant (id) on delete cascade,
  job_id         bigint,
  kind           text not null,
  what           text not null check (what in ('no_heartbeat', 'not_picked_up', 'not_queued', 'too_long', 'failed')),
  paying         boolean not null default false,
  first_seen     timestamptz not null default now(),
  last_seen      timestamptz not null default now(),
  seconds        integer not null default 0,
  retried_at     timestamptz,
  failed_at      timestamptz,
  told_at        timestamptz,            -- the operator was told
  person_told_at timestamptz,
  cleared_at     timestamptz,
  last_error     text not null default ''
);
create index stall_item_open on stall_item (tenant_id) where cleared_at is null;
alter table stall_item enable row level security;
revoke all on stall_item from anon, authenticated;
create policy stall_item_operator on stall_item for select to authenticated using (is_platform_admin());
grant select on stall_item to authenticated;

-- Is this company's work watched as a paying customer's set-up? It signed up and paid, and it is still inside the window.
create or replace function setup_watched(t uuid) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from tenant x where x.id = t and x.billed_to = 'company' and x.settings ? 'signup' and not is_free_check(x.id)
                   and x.created_at > now() - make_interval(days => (select setup_watch_days from signup_settings)))
$$;

-- Each stage of a free check as the person may see it, worked out from the clock at the moment of asking, so the page
-- tells the truth even when nothing on our side is running to mark it.
create or replace function free_check_stages(fc free_check) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare s signup_settings; st jsonb; out jsonb := '[]'::jsonb; j record; tm stage_time; since timestamptz; prev_end timestamptz := greatest(fc.start_after, fc.queued_at);
        secs numeric; slow boolean; stalled boolean; blocked boolean := false; state text; told boolean;
begin
  select * into s from signup_settings;
  told := exists (select 1 from stall_item i where i.tenant_id = fc.tenant_id and i.told_at is not null and i.cleared_at is null);
  for st in select * from jsonb_array_elements(fc.stages) loop
    state := st->>'state'; slow := false; stalled := false; secs := null;
    select * into tm from stage_time where kind = 'free.' || (st->>'key');
    select x.state, x.started_at, x.heartbeat_at, x.run_after into j from job x where x.chain = fc.chain and x.kind = 'free.' || (st->>'key') order by x.id desc limit 1;
    if fc.state in ('queued', 'running') and fc.subscribed_at is null and tm.kind is not null then
      if state = 'working' then
        since := coalesce((st->>'started')::timestamptz, j.started_at, prev_end);
        secs := extract(epoch from now() - since);
        slow := secs > tm.expected_s;
        stalled := secs > tm.longest_s or (j.state = 'running' and extract(epoch from now() - coalesce(j.heartbeat_at, j.started_at)) > s.stall_heartbeat_s + 60)
                   or (j.state = 'queued' and j.run_after <= now() and extract(epoch from now() - j.run_after) > s.stall_pickup_s);
      elsif state = 'waiting' and not blocked and fc.start_after <= now() then
        secs := extract(epoch from now() - prev_end);
        slow := secs > 90;
        stalled := secs > s.stall_pickup_s;
      end if;
    end if;
    if state in ('waiting', 'working') then blocked := true; end if;
    if st->>'finished' is not null then prev_end := greatest(prev_end, (st->>'finished')::timestamptz); end if;
    out := out || jsonb_build_object('key', st->>'key', 'label', st->>'label', 'state', state, 'slow', slow and not stalled, 'stalled', stalled,
                                     'missing', state = 'failed', 'told', told and (stalled or state = 'failed'));
  end loop;
  return out;
end $$;

-- The page's own answer, with the quick findings above the stages until the full results replace them.
create or replace function free_check_mine() returns jsonb
language plpgsql security definer set search_path = public as $$
declare v_email text; per signup_person; fc free_check; t tenant; made jsonb; res jsonb; q free_quick;
begin
  select lower(u.email) into v_email from auth.users u where u.id = auth.uid() and u.email_confirmed_at is not null;
  if v_email is null then return null; end if;
  select * into per from signup_person where lower(email) = v_email;
  if per.id is null then return null; end if;
  select * into fc from free_check where person_id = per.id;
  if fc.id is null then
    if per.choice is distinct from 'free' or per.accepted_at is null or per.tenant_id is not null then return null; end if;
    made := free_check_create(per.id);
    if not coalesce((made->>'ok')::boolean, false) then
      return jsonb_build_object('state', 'refused', 'why', made->>'why', 'host', made->>'host');
    end if;
    select * into fc from free_check where person_id = per.id;
  end if;
  update signup_person set user_id = coalesce(user_id, auth.uid()), confirmed_at = coalesce(confirmed_at, now()) where id = per.id;
  update free_check set visits = visits + case when seen_at is null or seen_at < now() - interval '30 minutes' then 1 else 0 end, seen_at = now() where id = fc.id;
  select * into t from tenant where id = fc.tenant_id;
  if fc.subscribed_at is not null then
    return jsonb_build_object('state', 'subscribed', 'company', t.name);
  end if;
  if fc.first_results_at is not null or fc.state in ('done', 'stopped') then
    res := free_check_results(fc.tenant_id, (fc.limits->>'rows')::integer);
  end if;
  select * into q from free_quick where tenant_id = fc.tenant_id;
  return jsonb_build_object('state', fc.state, 'company', t.name, 'website', fc.host, 'waiting_until', case when fc.state = 'queued' and fc.start_after > now() + interval '2 minutes' then fc.start_after end,
    'stages', free_check_stages(fc),
    'stopped_early', fc.state = 'stopped', 'finished', fc.state in ('done', 'stopped', 'failed'),
    'rows', (fc.limits->>'rows')::integer, 'pages', (fc.limits->>'pages')::integer, 'pages_read', (select count(*) from document d where d.tenant_id = fc.tenant_id and d.kind = 'page'),
    'keep_days', (fc.limits->>'keep_days')::integer, 'keep_until', fc.keep_until,
    'paid_open', (select signup_paid_open from signup_settings) or exists (select 1 from signup_settings s where lower(per.email) = any(select lower(x) from unnest(s.test_addresses) x)),
    'quick', case when res is null and q.id is not null then quick_public(q) end,          -- never beside the full results: those replace it
    'results', res);
end $$;
revoke all on function free_check_mine() from public, anon;
grant execute on function free_check_mine() to authenticated;

-- A paying company's own view of its set-up: only what is late or stopped, and whether we have been told.
create or replace function setup_stalls(p_tenant uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_object('label', coalesce((select label from stage_time s where s.kind = i.kind), 'Part of your set-up'), 'late', i.failed_at is null, 'stopped', i.failed_at is not null,
                                               'told', i.told_at is not null) order by i.first_seen), '[]'::jsonb)
    from stall_item i where i.tenant_id = p_tenant and i.cleared_at is null and i.paying and (p_tenant in (select my_tenants()) or is_platform_admin())
$$;

-- The operator's list, and the retry button.
create or replace function stall_list() returns jsonb language plpgsql stable security definer set search_path = public as $$
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  return coalesce((select jsonb_agg(jsonb_build_object('id', i.id, 'company', t.name, 'free_check', is_free_check(t.id), 'paying', i.paying, 'stage', coalesce((select label from stage_time s where s.kind = i.kind), i.kind),
           'kind', i.kind, 'what', i.what, 'seconds', greatest(i.seconds, extract(epoch from i.last_seen - i.first_seen)::int), 'since', i.first_seen, 'retried', i.retried_at is not null, 'failed', i.failed_at is not null,
           'told', i.told_at, 'person_told', i.person_told_at, 'error', i.last_error) order by i.paying desc, i.first_seen)
      from stall_item i left join tenant t on t.id = i.tenant_id where i.cleared_at is null), '[]'::jsonb);
end $$;

create or replace function stall_retry(p_id bigint) returns jsonb language plpgsql security definer set search_path = public as $$
declare i stall_item; fc free_check; k text; n int := 0;
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  select * into i from stall_item where id = p_id and cleared_at is null for update;
  if i.id is null then return jsonb_build_object('ok', false, 'why', 'gone'); end if;
  select * into fc from free_check where tenant_id = i.tenant_id;
  if i.job_id is not null then
    update job set state = 'queued', run_after = now(), attempts = 0, error = '', finished_at = null, started_at = null, heartbeat_at = null where id = i.job_id and state in ('failed', 'queued', 'cancelled');
    get diagnostics n = row_count;
  elsif fc.id is not null then
    insert into job (tenant_id, kind, args, chain, run_after, max_attempts) values (i.tenant_id, i.kind, '{}'::jsonb, fc.chain, now(), 2); n := 1;
  end if;
  if fc.id is not null and i.kind like 'free.%' then
    k := substr(i.kind, 6);
    update free_check set stages = (select jsonb_agg(case when s->>'key' = k then s || '{"state": "waiting", "note": ""}'::jsonb else s end order by o) from jsonb_array_elements(fc.stages) with ordinality x(s, o)),
           state = case when state in ('done', 'stopped', 'failed') then 'running' else state end where id = fc.id;
  end if;
  update stall_item set cleared_at = now() where id = i.id;
  return jsonb_build_object('ok', true, 'queued', n);
end $$;

-- ------------------------------------------------------------------ 3. the return link after an abandoned Checkout
create table signup_return (
  id          bigint generated always as identity primary key,
  person_id   uuid not null references signup_person (id) on delete cascade,
  checkout_id uuid not null references signup_checkout (id) on delete cascade,
  n           integer not null check (n in (1, 2)),
  kind        text not null check (kind in ('free', 'paid')),
  token_hash  text not null unique,              -- the link's secret is never kept, only its hash
  version     integer not null default 0,
  sent_at     timestamptz not null default now(),
  expires_at  timestamptz not null,
  used_at     timestamptz,
  state       text not null default 'sent' check (state in ('sent', 'refused', 'failed')),
  unique (person_id, n)                          -- two emails at most for one person, ever
);
alter table signup_return enable row level security;
revoke all on signup_return from anon, authenticated;

-- Who is owed a return email now. Nobody who has subscribed, unsubscribed, bounced or come back since.
-- "Left" is read from the clock: Checkout was reached and not paid. We are not told the moment a person closes Stripe's page.
create or replace function return_due(p_person uuid default null)
returns table (person_id uuid, email text, n integer, kind text, checkout_id uuid, unsub_token text, step text, version integer, subject text, body text)
language sql stable security definer set search_path = public as $$
  with s as (select * from signup_settings),
  last as (select distinct on (k.person_id) k.* from signup_checkout k order by k.person_id, k.created_at desc),
  who as (
    select p.id, p.email, p.unsub_token, l.id as checkout_id, l.created_at,
           case when p.tenant_id is null then 'paid' when exists (select 1 from free_check f where f.tenant_id = p.tenant_id and f.subscribed_at is null) then 'free' end as kind,
           (select count(*) from signup_return r where r.person_id = p.id)::int as sent,
           (select min(r.sent_at) from signup_return r where r.person_id = p.id) as first_sent
      from last l join signup_person p on p.id = l.person_id, s
     where l.state = 'sent'                                                                    -- reached Checkout, not paid
       and not exists (select 1 from signup_checkout k where k.person_id = p.id and k.state = 'paid')
       and p.accepted_at is not null and p.unsubscribed_at is null and p.bounced_at is null
       and (not s.return_news_only or p.news)
       and l.created_at > now() - make_interval(days => s.return_link_days)
       and not exists (select 1 from signup_return r where r.person_id = p.id and r.used_at is not null)                                   -- came back by the link
       and not exists (select 1 from signup_return r where r.person_id = p.id and l.created_at > r.sent_at)                               -- came back and reached Checkout again
       and (p_person is null or p.id = p_person))
  select w.id, w.email, w.sent + 1, w.kind, w.checkout_id, w.unsub_token, c.step, c.version, c.subject, c.body
    from who w, s, lateral (select e.step, e.version, e.subject, e.body from email_copy e where e.step = 'return_' || w.kind || '_' || (w.sent + 1) and e.approved_at is not null order by e.version desc limit 1) c
   where w.kind is not null and w.sent < 2
     and ((w.sent = 0 and w.created_at <= now() - make_interval(mins => s.return_first_minutes))
       or (w.sent = 1 and w.created_at <= now() - make_interval(hours => s.return_second_hours) and w.first_sent <= now() - interval '1 hour'))
$$;

create or replace function return_issue(p_person uuid, p_checkout uuid, p_n integer, p_kind text, p_hash text, p_version integer, p_state text default 'sent') returns bigint
language sql security definer set search_path = public as $$
  insert into signup_return (person_id, checkout_id, n, kind, token_hash, version, state, expires_at)
    values (p_person, p_checkout, p_n, p_kind, p_hash, p_version, p_state, now() + make_interval(days => (select return_link_days from signup_settings)))
  on conflict (person_id, n) do nothing returning id
$$;

-- The link is opened. One use. A used or expired link, or one for a person who has since subscribed, gives nothing away.
create or replace function return_open(p_token text) returns jsonb language plpgsql security definer set search_path = public as $$
declare r signup_return; per signup_person; s signup_settings; op uuid; fc free_check;
begin
  if p_token is null or p_token !~ '^[0-9a-f]{64}$' then return jsonb_build_object('ok', false, 'why', 'bad'); end if;
  select * into r from signup_return where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex') for update;
  if r.id is null then return jsonb_build_object('ok', false, 'why', 'bad'); end if;
  if r.used_at is not null then return jsonb_build_object('ok', false, 'why', 'used'); end if;
  if r.expires_at < now() or r.state <> 'sent' then return jsonb_build_object('ok', false, 'why', 'expired'); end if;
  select * into per from signup_person where id = r.person_id for update;
  select * into s from signup_settings;
  update signup_return set used_at = now() where id = r.id;
  if exists (select 1 from signup_checkout k where k.person_id = per.id and k.state = 'paid') then return jsonb_build_object('ok', true, 'kind', 'has_account'); end if;
  if per.tenant_id is not null then
    select * into fc from free_check where tenant_id = per.tenant_id;
    if fc.id is null or fc.subscribed_at is not null then return jsonb_build_object('ok', true, 'kind', 'has_account'); end if;
    return jsonb_build_object('ok', true, 'kind', 'free', 'email', per.email);             -- their own finished results, with the subscribe button. Nothing is run again
  end if;
  insert into signup_checkout (person_id) values (per.id) returning id into op;            -- a fresh Checkout, never the old session, on the same sign-up record
  return jsonb_build_object('ok', true, 'kind', 'paid', 'op', op,
    'offer_free', per.website is not null and same_domain(per.email, per.website) and (s.signup_open or lower(per.email) = any (select lower(x) from unnest(s.test_addresses) x))
                  and not exists (select 1 from free_check f where f.host = per.website and not f.test));
end $$;

-- From the page the link opened, within half an hour: the free check instead of paying.
create or replace function return_choose_free(p_token text) returns jsonb language plpgsql security definer set search_path = public as $$
declare r signup_return; per signup_person;
begin
  if p_token is null or p_token !~ '^[0-9a-f]{64}$' then return jsonb_build_object('ok', false); end if;
  select * into r from signup_return where token_hash = encode(sha256(convert_to(p_token, 'UTF8')), 'hex');
  if r.id is null or r.used_at is null or r.used_at < now() - interval '30 minutes' or r.kind <> 'paid' then return jsonb_build_object('ok', false); end if;
  select * into per from signup_person where id = r.person_id for update;
  if per.tenant_id is not null or per.website is null or not same_domain(per.email, per.website) then return jsonb_build_object('ok', false); end if;
  update signup_person set choice = 'free' where id = per.id;
  return jsonb_build_object('ok', true, 'email', per.email, 'person', per.id);
end $$;

-- ------------------------------------------------------------------ the System page: the three new things in one answer
create or replace function signup_watch() returns jsonb language plpgsql stable security definer set search_path = public as $$
declare s signup_settings;
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  select * into s from signup_settings;
  return jsonb_build_object(
    'quick', (select jsonb_build_object('aim', s.quick_seconds_aim, 'n', count(seconds), 'median', round((percentile_cont(0.5) within group (order by seconds))::numeric, 1), 'worst', round(max(seconds), 1),
                                        'over', count(*) filter (where seconds > s.quick_seconds_aim), 'no_finding', count(*) filter (where state in ('done', 'failed') and seconds is null),
                                        'tests', count(*) filter (where test), 'cost', round(coalesce(sum(cost_usd), 0), 4)) from free_quick),
    'stalls', stall_list(),
    'returns', jsonb_build_object('switch', s.checkout_return_emails, 'news_only', s.return_news_only,
      'reached', (select count(distinct person_id) from signup_checkout where state in ('sent', 'paid')),
      'left', (select count(*) from (select distinct on (k.person_id) k.* from signup_checkout k order by k.person_id, k.created_at desc) l
                where l.state = 'sent' and l.created_at <= now() - make_interval(mins => s.return_first_minutes) and not exists (select 1 from signup_checkout k where k.person_id = l.person_id and k.state = 'paid')),
      'emailed', (select count(distinct person_id) from signup_return where state = 'sent'),
      'came_back', (select count(distinct r.person_id) from signup_return r where r.state = 'sent' and (r.used_at is not null or exists (select 1 from signup_checkout k where k.person_id = r.person_id and k.created_at > r.sent_at))),
      'subscribed', (select count(distinct person_id) from signup_checkout where state = 'paid'),
      'subscribed_after_email', (select count(distinct r.person_id) from signup_return r where r.state = 'sent' and exists (select 1 from signup_checkout k where k.person_id = r.person_id and k.state = 'paid'))));
end $$;

revoke all on function quick_begin(uuid), quick_view(uuid, text), quick_public(free_quick), free_check_quick(), free_check_stages(free_check), setup_watched(uuid), return_due(uuid),
  return_issue(uuid, uuid, integer, text, text, integer, text), return_open(text), return_choose_free(text), signup_watch(), stall_list(), stall_retry(bigint), setup_stalls(uuid) from public, anon, authenticated;
grant execute on function quick_begin(uuid), quick_view(uuid, text), setup_watched(uuid), return_due(uuid), return_issue(uuid, uuid, integer, text, text, integer, text), return_open(text), return_choose_free(text) to service_role;
grant execute on function signup_watch(), stall_list(), stall_retry(bigint), setup_stalls(uuid) to authenticated;
