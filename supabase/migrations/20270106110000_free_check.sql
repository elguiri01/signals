-- The free check: a company made from a sign-up, read once inside fixed limits, billed to nobody.
-- signup/README.md section 3. It is a set of limits on an ordinary company, not a new kind of account:
-- the limits live in the entitlements record (source 'free_check') and in free_check.limits, copied from
-- signup_settings when the check is made so a later change of setting does not move a check already promised.

alter table entitlement drop constraint entitlement_source_check;
alter table entitlement add constraint entitlement_source_check check (source in ('operator', 'subscription', 'free_check'));
alter table setup_step drop constraint setup_step_state_check;
alter table setup_step add constraint setup_step_state_check check (state in ('waiting', 'working', 'proposed', 'accepted', 'unreviewed'));

alter table signup_settings add column if not exists free_products integer not null default 8 check (free_products between 0 and 40);       -- [8] products searched for outside sources
alter table signup_settings add column if not exists free_outside_pages integer not null default 12 check (free_outside_pages between 0 and 60);  -- [12] outside pages compared
alter table signup_person add column if not exists country text check (country ~ '^[A-Z]{2}$');

create or replace function signup_set_country(p_person uuid, p_country text) returns void
language sql security definer set search_path = public as $$
  update signup_person set country = upper(p_country) where id = p_person and upper(coalesce(p_country, '')) ~ '^[A-Z]{2}$' and upper(p_country) not in ('XX', 'T1');
$$;
revoke all on function signup_set_country(uuid, text) from public, anon, authenticated;
grant execute on function signup_set_country(uuid, text) to service_role;

create table free_check (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null unique references tenant(id),
  person_id uuid references signup_person(id),
  host text not null,
  test boolean not null default false,                       -- made by the operator to measure; not counted as the website's one check
  state text not null default 'queued' check (state in ('queued', 'running', 'done', 'stopped', 'failed')),
  stages jsonb not null default '[]'::jsonb,                 -- [{key, label, state waiting|working|done|skipped|failed, started, finished, n, note, usd}]
  limits jsonb not null,                                     -- {pages, searches, rows, cost_stop_usd, keep_days, products, outside_pages}
  chain uuid not null default gen_random_uuid(),
  start_after timestamptz not null default now(),
  queued_at timestamptz not null default now(),
  started_at timestamptz,
  first_results_at timestamptz,
  finished_at timestamptz,
  stop_reason text not null default '',
  cost_usd numeric(10,4) not null default 0,
  counts jsonb not null default '{}'::jsonb,
  visits integer not null default 0,
  seen_at timestamptz,                                       -- when the person last came back to look
  keep_until timestamptz,
  subscribed_at timestamptz,
  operator_told_at timestamptz,
  notified jsonb not null default '{}'::jsonb
);
create unique index free_check_one_per_website on free_check (host) where not test;
create index free_check_state on free_check (state, start_after);
alter table free_check enable row level security;
revoke all on free_check from anon, authenticated;

-- Is this company a free check that has not subscribed? The one question the job runner and the cron workers ask.
create or replace function is_free_check(t uuid) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from free_check where tenant_id = t and subscribed_at is null);
$$;
revoke all on function is_free_check(uuid) from public, anon;
grant execute on function is_free_check(uuid) to authenticated, service_role;

-- What a free check has cost so far: every recorded charge for the company, whichever way it was recorded.
create or replace function free_check_cost(t uuid) returns numeric
language sql stable security definer set search_path = public as $$
  select coalesce(round(sum(usd), 4), 0) from cost_line where tenant_id = t;
$$;
revoke all on function free_check_cost(uuid) from public, anon, authenticated;
grant execute on function free_check_cost(uuid) to service_role;

-- Make the company and queue its stages. Called once the person has signed in from the emailed link (the email is
-- then confirmed, and nothing is spent before that), or by the operator for a measuring run (p_test).
create or replace function free_check_create(p_person uuid, p_company text default null, p_website text default null, p_test boolean default false, p_country text default null)
returns jsonb language plpgsql security definer set search_path = public as $$
declare s signup_settings; per signup_person; v_host text; v_name text; base text; v_slug text; n integer := 0; t uuid; fc free_check; d date := (now() at time zone 'utc')::date;
        v_start timestamptz := now(); ch uuid := gen_random_uuid(); cc text; lim jsonb; k text;
begin
  select * into s from signup_settings;
  if p_person is not null then
    select * into per from signup_person where id = p_person for update;
    if not found then return jsonb_build_object('ok', false, 'why', 'no_person'); end if;
    if per.tenant_id is not null then
      select * into fc from free_check where tenant_id = per.tenant_id;
      return jsonb_build_object('ok', fc.id is not null, 'why', case when fc.id is null then 'has_account' else 'already_started' end, 'tenant', per.tenant_id, 'check', fc.id, 'start_after', fc.start_after);
    end if;
    if not p_test and (per.choice is distinct from 'free' or per.accepted_at is null) then return jsonb_build_object('ok', false, 'why', 'not_a_free_signup'); end if;
  elsif not p_test then
    return jsonb_build_object('ok', false, 'why', 'no_person');
  end if;
  v_host := site_host(coalesce(nullif(btrim(p_website), ''), per.website));
  v_name := left(btrim(coalesce(nullif(btrim(p_company), ''), per.company, '')), 120);
  if v_host is null or v_host !~ '^([a-z0-9-]+\.)+[a-z]{2,}$' or length(v_name) < 2 then return jsonb_build_object('ok', false, 'why', 'website'); end if;
  if not p_test then
    perform pg_advisory_xact_lock(hashtext('free_check:' || v_host));
    if exists (select 1 from free_check where host = v_host and not test) then return jsonb_build_object('ok', false, 'why', 'already_checked', 'host', v_host); end if;
    if exists (select 1 from tenant x where site_host(x.own_domain) = v_host)
       or exists (select 1 from source x where x.kind = 'website' and site_host(x.config->>'domain') = v_host) then
      return jsonb_build_object('ok', false, 'why', 'already_customer', 'host', v_host);
    end if;
    -- the daily limit queues the rest: the first day with room
    perform pg_advisory_xact_lock(hashtext('free_check:day'));
    while (select count(*) from free_check where not test and (start_after at time zone 'utc')::date = d) >= s.free_checks_day loop d := d + 1; end loop;
    if d > (now() at time zone 'utc')::date then v_start := (d::timestamp at time zone 'utc') + interval '5 minutes'; end if;
  end if;
  cc := upper(coalesce(nullif(p_country, ''), per.country, 'GB'));
  if cc !~ '^[A-Z]{2}$' then cc := 'GB'; end if;
  base := left(btrim(regexp_replace(lower(v_name), '[^a-z0-9]+', '-', 'g'), '-'), 30);
  if length(base) < 2 then base := 'company'; end if;
  if p_test then base := left('vc-free-' || base, 34); end if;
  v_slug := base;
  while exists (select 1 from tenant where tenant.slug = v_slug) loop n := n + 1; v_slug := base || '-' || n; end loop;
  insert into tenant (slug, name, own_domain, billed_to, country, settings)
    values (v_slug, v_name, v_host, 'nobody', cc, jsonb_build_object('free_check', true, 'unreviewed', true) || case when per.id is null then '{}'::jsonb else jsonb_build_object('signup', per.id) end)
    returning id into t;
  insert into tracker_state (tenant_id, config) values (t, '{}'::jsonb) on conflict do nothing;
  insert into source (tenant_id, kind, config) values (t, 'website', jsonb_build_object('domain', v_host, 'respect_robots', true, 'include_subdomains', false, 'extra_domains', '[]'::jsonb));
  insert into entity (tenant_id, kind, relation, name, slug, status, attributes) values (t, 'organisation', 'own', v_name, v_slug, 'active', '{"category": "all"}'::jsonb) on conflict do nothing;
  -- the limits, in the same record a paid plan's limits live in. No questions, no deep lines: answer tracking has nothing to run on.
  insert into entitlement (tenant_id, markets, lines, product_pages, questions_week, deep_lines, deep_answers_month, cost_ceiling_usd, source, note)
    values (t, 1, null, 0, 0, 0, 0, s.free_cost_stop_usd, 'free_check', 'A free check: read once, inside fixed limits. Billed to nobody.')
    on conflict (tenant_id) do update set markets = 1, lines = null, product_pages = 0, questions_week = 0, deep_lines = 0, deep_answers_month = 0,
      cost_ceiling_usd = excluded.cost_ceiling_usd, source = 'free_check', note = excluded.note, set_at = now();
  lim := jsonb_build_object('pages', s.free_pages, 'searches', s.free_searches, 'rows', s.free_rows, 'cost_stop_usd', s.free_cost_stop_usd, 'keep_days', s.free_keep_days,
                            'products', s.free_products, 'outside_pages', s.free_outside_pages);
  insert into free_check (tenant_id, person_id, host, test, limits, chain, start_after, stages)
    values (t, per.id, v_host, p_test, lim, ch, v_start, jsonb_build_array(
      jsonb_build_object('key', 'scan', 'label', 'Reading your website', 'state', 'waiting'),
      jsonb_build_object('key', 'facts', 'label', 'Finding the facts it states', 'state', 'waiting'),
      jsonb_build_object('key', 'check', 'label', 'Checking each fact against its source, and for contradictions', 'state', 'waiting'),
      jsonb_build_object('key', 'setup', 'label', 'Working out what you sell and the problems your customers have', 'state', 'waiting'),
      jsonb_build_object('key', 'forums', 'label', 'Looking for forum conversations in your field', 'state', 'waiting'),
      jsonb_build_object('key', 'outside', 'label', 'Finding other websites that describe what you sell, and comparing them', 'state', 'waiting'),
      jsonb_build_object('key', 'finish', 'label', 'Putting the results together', 'state', 'waiting')))
    returning * into fc;
  foreach k in array array['scan', 'facts', 'check', 'setup', 'forums', 'outside', 'finish'] loop
    insert into job (tenant_id, kind, args, chain, run_after, max_attempts) values (t, 'free.' || k, '{}'::jsonb, ch, v_start, 2);
  end loop;
  if per.id is not null then update signup_person set tenant_id = t where id = per.id; end if;
  return jsonb_build_object('ok', true, 'tenant', t, 'slug', v_slug, 'check', fc.id, 'start_after', v_start, 'queued', v_start > now() + interval '1 minute');
end $$;
revoke all on function free_check_create(uuid, text, text, boolean, text) from public, anon, authenticated;
grant execute on function free_check_create(uuid, text, text, boolean, text) to service_role;

-- How a proposal becomes settings, for both callers. A person accepting passes 'accepted'. A free check passes
-- 'unreviewed': the same settings are written, the step is marked as reviewed by nobody, and nothing more is queued.
CREATE OR REPLACE FUNCTION public.use_setup(p_tenant uuid, p_step text, p_proposal jsonb, p_state text, p_by uuid, p_word text)
 RETURNS text
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
declare w text := btrim(coalesce(p_word, '')); st setup_step; cfg jsonb;
        fams text[]; topics text[]; words text[]; rq text[]; names jsonb := '[]'; brands text[] := '{}'; n jsonb; al text[]; care text; x text; e text;
        made integer := 0; sl text; nm text;
begin
  if p_state not in ('accepted', 'unreviewed') then raise exception 'no such state'; end if;
  select * into st from setup_step where tenant_id = p_tenant and step = p_step for update;
  if not found or st.state not in ('proposed', 'accepted', 'unreviewed') then raise exception 'there is nothing proposed for this step yet'; end if;
  insert into tracker_state (tenant_id, config) values (p_tenant, '{}') on conflict do nothing;
  select config into cfg from tracker_state where tenant_id = p_tenant for update;

  if p_step = 'profile' then
    if length(btrim(coalesce(p_proposal->>'describes', ''))) not between 20 and 400 then raise exception 'describe the company in 20 to 400 characters'; end if;
    fams := clean_list(p_proposal->'families', 10, 30); topics := clean_list(p_proposal->'topics', 16, 60);
    words := clean_list(p_proposal->'filter_words', 60, 40); rq := clean_list(p_proposal->'topics', 10, 60);
    if cardinality(fams) < 1 or cardinality(topics) < 3 or cardinality(words) < 8 then
      raise exception 'keep at least one product family, three topics and eight filter words';
    end if;
    for n in select * from jsonb_array_elements(case when jsonb_typeof(p_proposal->'names') = 'array' then p_proposal->'names' else '[]'::jsonb end) limit 80 loop
      nm := left(btrim(coalesce(n->>'name', '')), 60); al := clean_list(n->'aliases', 8, 60);
      if length(nm) >= 2 then
        names := names || jsonb_build_object('name', nm, 'kind', case when n->>'kind' = 'own_brand' then 'own_brand' else 'own_product' end, 'aliases', to_jsonb(case when cardinality(al) > 0 then al else array[nm] end));
        if n->>'kind' = 'own_brand' then brands := brands || nm; end if;
      end if;
    end loop;
    -- the filter: one pattern from the words. A short word must stand alone; a space also matches a hyphen or nothing.
    care := '';
    foreach x in array words loop
      e := replace(regexp_replace(lower(x), '([^a-z0-9 ])', '\\\1', 'g'), ' ', '[ -]?');
      if length(x) < 5 then e := '\b' || e || '\b'; end if;
      care := care || case when care = '' then '' else '|' end || e;
    end loop;
    select coalesce(array_agg(regexp_replace(lower(f), '[^a-z0-9]+', '_', 'g')), '{}') into fams from unnest(fams) f;
    cfg := cfg || jsonb_build_object('families', to_jsonb(fams || array['other', 'none']), 'entities', names, 'brand_terms', to_jsonb(brands), 'site_topics', to_jsonb(topics), 'care_terms', care,
                 'filter_words', to_jsonb(words), 'open_months', coalesce(cfg->'open_months', '12'::jsonb),
                 'community_patterns', coalesce(cfg->'community_patterns', '["^(forum|forums|community|talk|discuss|boards?)\\.", "/(forum|forums|community|threads?|topic|discussion|talk)/", "reddit\\.com/r/", "quora\\.com/"]'::jsonb),
                 'reddit', coalesce(cfg->'reddit', '{}'::jsonb) || jsonb_build_object('queries', to_jsonb(brands || (select coalesce(array_agg('"' || t || '"'), '{}') from unnest(rq) t))),
                 'themes_note', 'Proposed from the company''s own documents and accepted in set-up.');
    update tenant set describes = left(btrim(p_proposal->>'describes'), 400),
           region = case when btrim(coalesce(p_proposal->>'region', '')) <> '' then left(btrim(p_proposal->>'region'), 80) else region end where id = p_tenant;
    update tracker_state set config = cfg, updated_at = now() where tenant_id = p_tenant;

  elsif p_step = 'pain_points' then
    for n in select * from jsonb_array_elements(case when jsonb_typeof(p_proposal->'items') = 'array' then p_proposal->'items' else '[]'::jsonb end) limit 40 loop
      nm := left(btrim(coalesce(n->>'name', '')), 120);
      sl := left(btrim(regexp_replace(lower(nm), '[^a-z0-9]+', '-', 'g'), '-'), 60);
      if length(nm) >= 8 and not exists (select 1 from pain_point where tenant_id = p_tenant and slug = sl) then
        insert into pain_point (tenant_id, slug, name, description, status) values (p_tenant, sl, nm, left(btrim(coalesce(n->>'description', '')), 400), 'active');
        made := made + 1;
      end if;
    end loop;
    if made = 0 and not exists (select 1 from pain_point where tenant_id = p_tenant and status = 'active') then raise exception 'keep at least one pain point'; end if;

  elsif p_step = 'places' then
    for n in select * from jsonb_array_elements(case when jsonb_typeof(p_proposal->'hosts') = 'array' then p_proposal->'hosts' else '[]'::jsonb end) limit 60 loop
      nm := lower(btrim(coalesce(n->>'host', '')));
      if nm ~ '^[a-z0-9.-]+\.[a-z]{2,}$' and exists (select 1 from jsonb_array_elements(st.proposal->'hosts') h where h->>'host' = nm) then   -- only places the search really found
        insert into tracker_source (tenant_id, host, name, status, site_search, meta)
        values (p_tenant, nm, left(coalesce(n->>'name', nm), 80), 'unread', true, jsonb_build_object('found_in_setup', coalesce((n->>'found')::int, 0)))
        on conflict (tenant_id, host) do nothing;
        made := made + 1;
      end if;
    end loop;
    al := clean_list(p_proposal->'subreddits', 30, 40);
    if cardinality(al) > 0 then
      cfg := cfg || jsonb_build_object('reddit', coalesce(cfg->'reddit', '{}'::jsonb) || jsonb_build_object('subreddits',
               (select to_jsonb(array_agg(distinct s)) from (select jsonb_array_elements_text(coalesce(cfg->'reddit'->'subreddits', '[]'::jsonb)) s union select unnest(al)) u)));
      update tracker_state set config = cfg, updated_at = now() where tenant_id = p_tenant;
    end if;
  else
    raise exception 'this step needs no acceptance';
  end if;

  update setup_step set state = p_state, proposal = case when p_step = 'places' then proposal else p_proposal end, decided_by = p_by, on_word_of = w, decided_at = now()
   where tenant_id = p_tenant and step = p_step;
  -- the next step is written without being asked, where it costs cents and needs no searches
  if p_state <> 'accepted' then
    null;                                  -- a free check runs its own stages in its own order
  elsif p_step = 'profile' and not exists (select 1 from setup_step where tenant_id = p_tenant and step = 'pain_points' and state in ('proposed', 'accepted', 'working')) then
    insert into setup_step (tenant_id, step, state) values (p_tenant, 'pain_points', 'working') on conflict (tenant_id, step) do update set state = 'working';
    insert into job (tenant_id, kind, args) values (p_tenant, 'onboard.pain_points', '{}');
  elsif p_step = 'pain_points' then
    insert into setup_step (tenant_id, step, state) values (p_tenant, 'searches', 'working') on conflict (tenant_id, step) do update set state = 'working';
    insert into job (tenant_id, kind, args) values (p_tenant, 'onboard.searches', '{}');
  end if;
  return case when p_step = 'profile' then 'accepted' else made || ' added' end;
end $function$;

revoke all on function use_setup(uuid, text, jsonb, text, uuid, text) from public, anon, authenticated;
grant execute on function use_setup(uuid, text, jsonb, text, uuid, text) to service_role;

create or replace function accept_setup(p_tenant uuid, p_step text, p_proposal jsonb, p_on_word_of text default '')
returns text language plpgsql security definer set search_path = public as $$
declare role text := setup_role(p_tenant); w text := btrim(coalesce(p_on_word_of, ''));
begin
  if auth.uid() is null or role is null then raise exception 'only an admin at the company, or its agency, can accept set-up'; end if;
  if role = 'agency' and w = '' then raise exception 'say on whose word at the company you are accepting this'; end if;
  return use_setup(p_tenant, p_step, p_proposal, 'accepted', auth.uid(), w);
end $$;

-- The System page's list of free checks. Operators only.
create or replace function free_checks() returns jsonb
language plpgsql stable security definer set search_path = public as $$
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  return coalesce((select jsonb_agg(x order by x->>'queued_at' desc) from (
    select jsonb_build_object('id', f.id, 'company', t.name, 'slug', t.slug, 'host', f.host, 'test', f.test, 'state', f.state, 'stop_reason', f.stop_reason,
             'stage', (select s->>'label' from jsonb_array_elements(f.stages) s where s->>'state' = 'working' limit 1),
             'cost', free_check_cost(f.tenant_id), 'stop', (f.limits->>'cost_stop_usd')::numeric, 'counts', f.counts,
             'queued_at', f.queued_at, 'start_after', f.start_after, 'finished_at', f.finished_at, 'visits', f.visits, 'seen_at', f.seen_at,
             'keep_until', f.keep_until, 'subscribed_at', f.subscribed_at) x
    from free_check f join tenant t on t.id = f.tenant_id order by f.queued_at desc limit 200) q), '[]'::jsonb);
end $$;
revoke all on function free_checks() from public, anon;
grant execute on function free_checks() to authenticated;

-- A fault found while measuring: a website re-scan copies what its reading steps spent into the spend table, so
-- that the day's cap sees it, and those steps have already recorded the same money in job_run. cost_line counted
-- both. The copies are left out here. ($0.54 had been counted twice, on Lisclare, on 28 December 2026.)
create or replace view cost_line with (security_invoker = true) as
  select tenant_id, step, spent_usd::numeric(10, 5) as usd, ran_at as at, 'run'::text as recorded from job_run where spent_usd <> 0
  union all
  select tenant_id, step, usd, at, 'call' from spend where step is distinct from 'truth.rescan';
