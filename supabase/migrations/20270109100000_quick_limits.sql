-- The quick read's limits in total, the Turnstile gate, the time to the page, and the acceptance wording's new line
-- (Adrian, 31 December 2026). Everything stays behind the existing switches, off.

alter table signup_settings
  add column if not exists quick_day integer not null default 40,                  -- [40] quick reads a day across everyone
  add column if not exists quick_per_network_day integer not null default 3,       -- [3] a day from one visitor address
  add column if not exists turnstile_sitekey text;                                 -- public. The secret is held by the worker only

alter table free_quick
  add column if not exists network text,                    -- the one-way mark of the visitor address, as signup_attempt keeps it
  add column if not exists shown_at timestamptz,            -- when the page first fetched a finding
  add column if not exists seen_seconds numeric;            -- from the button to that fetch
create index if not exists free_quick_day on free_quick (submitted_at);

create table quick_day (
  day        date primary key,
  reached_at timestamptz not null default now(),            -- the daily ceiling was reached
  told_at    timestamptz                                    -- and the operator was told, once
);
alter table quick_day enable row level security;
revoke all on quick_day from anon, authenticated;

alter table consent_wording add column if not exists read_line text;     -- says that pressing the button starts a read of the website named

drop function if exists quick_begin(uuid);
-- Asked by the worker when a free sign-up has passed every check the form makes. Every guard that belongs to the read
-- is held here, before anything is read or spent. A refusal here never refuses the sign-up: the link is still sent.
create or replace function quick_begin(p_person uuid, p_network text, p_pressed timestamptz, p_human boolean) returns jsonb
language plpgsql security definer set search_path = public as $$
declare s signup_settings; per signup_person; q free_quick; v_test boolean; d date := (now() at time zone 'utc')::date; n int;
        pressed timestamptz := case when p_pressed between now() - interval '2 minutes' and now() then p_pressed else now() end;
begin
  select * into s from signup_settings;
  if p_human is not true then return jsonb_build_object('ok', false, 'why', 'not_checked'); end if;          -- no valid Turnstile result: nothing is read
  select * into per from signup_person where id = p_person for update;
  if per.id is null or per.choice is distinct from 'free' or per.accepted_at is null or per.tenant_id is not null or per.website is null then return jsonb_build_object('ok', false, 'why', 'not_a_free_signup'); end if;
  select * into q from free_quick where person_id = per.id;
  if q.id is not null then return jsonb_build_object('ok', true, 'id', q.id, 'key', q.key, 'show', s.quick_show_at_once, 'again', true); end if;
  v_test := lower(per.email) = any (select lower(x) from unnest(s.test_addresses) x);
  if not v_test then
    if not s.signup_open then return jsonb_build_object('ok', false, 'why', 'closed'); end if;
    if not same_domain(per.email, per.website) and not exists (select 1 from signup_exception x where x.email = lower(per.email) and x.host = per.website) then return jsonb_build_object('ok', false, 'why', 'domain'); end if;
    perform pg_advisory_xact_lock(hashtext('free_check:' || per.website));
    if exists (select 1 from free_check where host = per.website and not test) or exists (select 1 from free_quick where host = per.website and not test) then return jsonb_build_object('ok', false, 'why', 'already_read'); end if;
    if exists (select 1 from tenant x where site_host(x.own_domain) = per.website) or exists (select 1 from source x where x.kind = 'website' and site_host(x.config->>'domain') = per.website) then
      return jsonb_build_object('ok', false, 'why', 'already_customer');
    end if;
    if p_network is not null and (select count(*) from free_quick where not test and network = p_network and (submitted_at at time zone 'utc')::date = d) >= s.quick_per_network_day then
      return jsonb_build_object('ok', false, 'why', 'network');
    end if;
    perform pg_advisory_xact_lock(hashtext('free_quick:day'));
    select count(*) into n from free_quick where not test and (submitted_at at time zone 'utc')::date = d;
    if n >= s.quick_day then
      insert into quick_day (day) values (d) on conflict do nothing;
      return jsonb_build_object('ok', false, 'why', 'day');
    end if;
  end if;
  insert into free_quick (person_id, host, company, test, network, submitted_at) values (per.id, per.website, coalesce(per.company, ''), v_test, p_network, pressed) returning * into q;
  return jsonb_build_object('ok', true, 'id', q.id, 'key', q.key, 'show', s.quick_show_at_once);
end $$;

-- The one-time page asks with the record's id and its key. It gets the few public findings of that one read and
-- nothing else, and nothing at all when the at-once display is off. The first fetch that carries a finding is timed.
drop function if exists quick_view(uuid, text);
create or replace function quick_view(p_id uuid, p_key text) returns jsonb language plpgsql security definer set search_path = public as $$
declare q free_quick;
begin
  if not (select quick_show_at_once from signup_settings) then return null; end if;
  select * into q from free_quick where id = p_id and key = p_key and submitted_at > now() - interval '1 day';
  if q.id is null then return null; end if;
  if q.shown_at is null and q.first_finding_at is not null then
    update free_quick set shown_at = now(), seen_seconds = round(extract(epoch from now() - submitted_at)::numeric, 1) where id = q.id;
  end if;
  return quick_public(q);
end $$;

-- A check made after the link is clicked gets its quick read too, unless the day's ceiling has been reached.
create or replace function free_check_quick() returns trigger language plpgsql security definer set search_path = public as $$
declare q free_quick; pressed timestamptz; d date := (now() at time zone 'utc')::date;
begin
  if new.person_id is not null then select * into q from free_quick where person_id = new.person_id; end if;
  if q.id is not null then
    update free_quick set tenant_id = new.tenant_id where id = q.id;
    update spend set tenant_id = new.tenant_id where tenant_id is null and step = 'free.quick' and what like 'quick ' || q.id::text || '%';
    update free_check set first_finding_seconds = coalesce(q.seen_seconds, q.seconds) where id = new.id and q.seconds is not null;
  elsif new.test or (select count(*) from free_quick where not test and (submitted_at at time zone 'utc')::date = d) < (select quick_day from signup_settings) then
    select max(at) into pressed from signup_consent where person_id = new.person_id and form = 'signup';
    begin
      insert into free_quick (person_id, tenant_id, host, company, test, submitted_at)
        values (new.person_id, new.tenant_id, new.host, (select name from tenant where id = new.tenant_id), new.test, coalesce(pressed, now()));
    exception when unique_violation then null;                 -- somebody else's quick read of this website stands; this check goes without
    end;
  else
    insert into quick_day (day) values (d) on conflict do nothing;
  end if;
  return new;
end $$;

create or replace function signup_state() returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('free_open', signup_open, 'paid_open', signup_paid_open, 'terms', terms_version is not null and privacy_version is not null, 'terms_url', terms_url, 'privacy_url', privacy_url,
                            'pages', free_pages, 'searches', free_searches, 'rows', free_rows, 'keep_days', free_keep_days,
                            'quick', quick_show_at_once, 'turnstile', turnstile_sitekey,
                            'wording', (select jsonb_build_object('version', version, 'accept', accept_label, 'news', news_label, 'read', read_line) from consent_wording where form = 'signup' and current))
    from signup_settings
$$;

-- The clock is a parameter so the self-test can ask "and in twenty minutes?" without waiting twenty minutes.
drop function if exists free_check_stages(free_check);
create or replace function free_check_stages(fc free_check, p_now timestamptz default now()) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare s signup_settings; st jsonb; out jsonb := '[]'::jsonb; j record; tm stage_time; since timestamptz; prev_end timestamptz := greatest(fc.start_after, fc.queued_at);
        secs numeric; slow boolean; stalled boolean; blocked boolean := false; state text; told boolean;
begin
  select * into s from signup_settings;
  told := exists (select 1 from stall_item i where i.tenant_id = fc.tenant_id and i.told_at is not null and i.cleared_at is null);
  for st in select * from jsonb_array_elements(fc.stages) loop
    state := st->>'state'; slow := false; stalled := false; secs := null;
    select * into tm from stage_time where kind = 'free.' || (st->>'key');
    select x.id, x.state, x.started_at, x.heartbeat_at, x.run_after into j from job x where x.chain = fc.chain and x.kind = 'free.' || (st->>'key') order by x.id desc limit 1;
    if fc.state in ('queued', 'running') and fc.subscribed_at is null and tm.kind is not null and not blocked and fc.start_after <= p_now and state in ('waiting', 'working') then
      if j.id is null then
        stalled := extract(epoch from p_now - prev_end) > s.stall_pickup_s;                       -- the stage before finished and this one was never queued
      elsif j.state = 'running' then
        secs := extract(epoch from p_now - j.started_at);
        slow := secs > tm.expected_s;
        stalled := secs > tm.longest_s or extract(epoch from p_now - coalesce(j.heartbeat_at, j.started_at)) > s.stall_heartbeat_s;
      elsif j.state = 'queued' then
        secs := extract(epoch from p_now - greatest(j.run_after, prev_end));
        slow := secs > 90;
        stalled := secs > s.stall_pickup_s;                                                      -- due, and nothing has picked it up
      end if;
    end if;
    if state in ('waiting', 'working') then blocked := true; end if;
    if st->>'finished' is not null then prev_end := greatest(prev_end, (st->>'finished')::timestamptz); end if;
    out := out || jsonb_build_object('key', st->>'key', 'label', st->>'label', 'state', state, 'slow', slow and not stalled, 'stalled', stalled,
                                     'missing', state = 'failed', 'told', told and (stalled or state = 'failed'));
  end loop;
  return out;
end $$;

create or replace function signup_watch() returns jsonb language plpgsql stable security definer set search_path = public as $$
declare s signup_settings; d date := (now() at time zone 'utc')::date;
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  select * into s from signup_settings;
  return jsonb_build_object(
    'quick', (select jsonb_build_object('aim', s.quick_seconds_aim, 'n', count(coalesce(seen_seconds, seconds)),
                'median', round((percentile_cont(0.5) within group (order by coalesce(seen_seconds, seconds)))::numeric, 1), 'worst', round(max(coalesce(seen_seconds, seconds)), 1),
                'over', count(*) filter (where coalesce(seen_seconds, seconds) > s.quick_seconds_aim), 'no_finding', count(*) filter (where state in ('done', 'failed') and seconds is null),
                'tests', count(*) filter (where test), 'cost', round(coalesce(sum(cost_usd), 0), 4),
                'today', count(*) filter (where not test and (submitted_at at time zone 'utc')::date = d), 'ceiling', s.quick_day, 'per_network', s.quick_per_network_day,
                'today_cost', round(coalesce(sum(cost_usd) filter (where (submitted_at at time zone 'utc')::date = d), 0), 4), 'cost_limit', s.quick_cost_usd,
                'ceiling_reached', exists (select 1 from quick_day where day = d), 'show_at_once', s.quick_show_at_once, 'turnstile', s.turnstile_sitekey is not null) from free_quick),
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

revoke all on function quick_begin(uuid, text, timestamptz, boolean), quick_view(uuid, text), free_check_stages(free_check, timestamptz), free_check_quick(), signup_watch() from public, anon, authenticated;
grant execute on function quick_begin(uuid, text, timestamptz, boolean), quick_view(uuid, text) to service_role;
grant execute on function signup_watch() to authenticated;
