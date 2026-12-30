-- The free check's results, and what happens when the person subscribes. signup/README.md sections 3 and 4.
--
-- HIDDEN ROWS NEVER REACH THE BROWSER. A person on a free check is not a member of the company, so none of its
-- tables answers them. Everything they see comes from free_check_mine(), which returns, for each kind of result,
-- the true count and at most `rows` rows. The blurred rows on the page are placeholders drawn by the page itself.

alter table signup_settings add column if not exists free_emails boolean not null default false;      -- the two notification emails. Ships off.
alter table email_copy drop constraint email_copy_step_check;
alter table email_copy add constraint email_copy_step_check check (step in ('confirm', 'problem', 'offer', 'results_first', 'results_done'));

-- Which facts count. "Checked against its source": our reading of the fact against the passage it was taken from
-- agreed. "Not yet checked": no such reading has been made. A fact whose reading failed is set aside and is in
-- neither count: it is most likely our own misreading, and showing it would put words in the company's mouth.
create or replace function free_fact_state(f fact) returns text language sql immutable as $$
  select case when f.status = 'retired' then 'retired' when f.check_result in ('ok', 'relabelled') then 'checked' when f.checked_at is null then 'unchecked' else 'aside' end;
$$;

create or replace function free_check_results(t uuid, n integer) returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare out jsonb := '{}'::jsonb; k text; cnt integer; rws jsonb;
        measured text[] := array['price','safe_working_load','max_user_weight','min_user_weight','user_height','length_overall','width_overall','height_min','height_max','platform_length',
                                 'platform_width','product_weight','heaviest_part_weight','side_rail_height','clearance_under','lift_range','turning_circle','warranty','lifespan','standard',
                                 'ip_rating','capacity','power','noise_level','energy_use','speed','lead_time','wash_temperature','inspection_interval','service_interval'];
begin
  n := greatest(0, least(coalesce(n, 3), 10));
  -- facts, in two lists. The best: one from each product before a second from any, a figure before a description.
  foreach k in array array['checked', 'unchecked'] loop
    select count(*) into cnt from fact f where f.tenant_id = t and free_fact_state(f) = k;
    select coalesce(jsonb_agg(jsonb_build_object('statement', x.statement, 'about', x.name, 'page', x.title, 'url', x.url, 'quote', x.quote) order by x.rk, x.fig desc, x.org, x.id), '[]'::jsonb) into rws
      from (select f.id, f.statement, e.name, d.title, d.url, s.quote, (f.attribute = any(measured) or f.value_num is not null)::int as fig, (e.kind = 'organisation')::int as org,
                   row_number() over (partition by f.entity_id order by (f.attribute = any(measured) or f.value_num is not null) desc, length(f.statement), f.id) as rk
              from fact f join entity e on e.id = f.entity_id
              left join lateral (select s.document_id, s.quote from fact_source s where s.fact_id = f.id and s.document_id is not null order by length(s.quote) desc limit 1) s on true
              left join document d on d.id = s.document_id
             where f.tenant_id = t and free_fact_state(f) = k
             order by rk, fig desc, org, f.id limit n) x;
    out := out || jsonb_build_object('facts_' || k, jsonb_build_object('count', cnt, 'rows', rws));
  end loop;

  -- other websites that describe what the company sells: the ones AI answers cite most, first
  select count(*) into cnt from external_source s where s.tenant_id = t and s.status <> 'ignored';
  select coalesce(jsonb_agg(jsonb_build_object('site', x.domain, 'cited_in_ai_answers', x.ai_citations, 'found_in_searches', x.search_hits, 'links_to_you', x.links, 'pages', x.pages)
                            order by x.ai_citations desc, x.search_hits desc, x.links desc, x.domain), '[]'::jsonb) into rws
    from (select s.domain, s.ai_citations, s.search_hits, s.links, (select count(*) from external_page p where p.source_id = s.id) as pages
            from external_source s where s.tenant_id = t and s.status <> 'ignored' order by s.ai_citations desc, s.search_hits desc, s.links desc, s.domain limit n) x;
  out := out || jsonb_build_object('outside_sources', jsonb_build_object('count', cnt, 'rows', rws));

  -- contradictions inside the company's own material: safety and fit first, then a figure, then wording
  select count(*) into cnt from fact_conflict k2 where k2.tenant_id = t and k2.resolved_at is null;
  select coalesce(jsonb_agg(x.r order by x.pr, x.fig desc, x.id), '[]'::jsonb) into rws
    from (select k2.id, coalesce(q.priority, 3) as pr, (fa.attribute = any(measured) or fa.value_num is not null)::int as fig,
                 jsonb_build_object('what', k2.note, 'about', e.name,
                   'one', jsonb_build_object('statement', fa.statement, 'page', da.title, 'url', da.url),
                   'other', jsonb_build_object('statement', fb.statement, 'page', dbb.title, 'url', dbb.url)) as r
            from fact_conflict k2 join fact fa on fa.id = k2.fact_a join fact fb on fb.id = k2.fact_b left join entity e on e.id = fa.entity_id left join question q on q.id = k2.question_id
            left join lateral (select d.title, d.url from fact_source s join document d on d.id = s.document_id where s.fact_id = fa.id limit 1) da on true
            left join lateral (select d.title, d.url from fact_source s join document d on d.id = s.document_id where s.fact_id = fb.id limit 1) dbb on true
           where k2.tenant_id = t and k2.resolved_at is null order by pr, fig desc, k2.id limit n) x;
  out := out || jsonb_build_object('contradictions_inside', jsonb_build_object('count', cnt, 'rows', rws));

  -- contradictions between the company's material and other sites
  select count(*) into cnt from external_conflict k3 where k3.tenant_id = t and k3.status = 'open';
  select coalesce(jsonb_agg(x.r order by x.fig desc, x.cited desc, x.id), '[]'::jsonb) into rws
    from (select k3.id, (f.attribute = any(measured) or f.value_num is not null)::int as fig, s.ai_citations as cited,
                 jsonb_build_object('what', k3.note, 'about', e.name, 'you_say', f.statement, 'they_say', k3.their_statement, 'their_words', k3.their_quote, 'site', s.domain, 'url', p.url) as r
            from external_conflict k3 join external_page p on p.id = k3.page_id join external_source s on s.id = p.source_id join fact f on f.id = k3.fact_id left join entity e on e.id = f.entity_id
           where k3.tenant_id = t and k3.status = 'open' order by fig desc, cited desc, k3.id limit n) x;
  out := out || jsonb_build_object('contradictions_outside', jsonb_build_object('count', cnt, 'rows', rws));

  -- forum conversations in the company's field: the most relevant first
  select count(*) into cnt from thread h where h.tenant_id = t and h.label in ('brand_mention', 'product_question', 'problem_question');
  select coalesce(jsonb_agg(jsonb_build_object('title', x.title, 'where', x.host, 'url', x.url, 'about', x.about, 'last_post', x.last_post) order by x.score desc nulls last, x.last_post desc nulls last, x.id), '[]'::jsonb) into rws
    from (select h.id, h.title, h.host, h.url, coalesce(nullif(h.question, ''), nullif(h.pain_note, ''), nullif(h.reason, ''), '') as about, h.last_post, h.score
            from thread h where h.tenant_id = t and h.label in ('brand_mention', 'product_question', 'problem_question')
           order by h.score desc nulls last, h.last_post desc nulls last, h.id limit n) x;
  out := out || jsonb_build_object('conversations', jsonb_build_object('count', cnt, 'rows', rws));

  -- pain points: the ones conversations were found for, first
  select count(*) into cnt from pain_point p where p.tenant_id = t and p.status = 'active' and p.merged_into is null;
  select coalesce(jsonb_agg(jsonb_build_object('name', x.name, 'description', x.description, 'conversations', x.heard) order by x.heard desc, x.name), '[]'::jsonb) into rws
    from (select p.name, p.description, (select count(*) from thread h where h.pain_point_id = p.id) as heard
            from pain_point p where p.tenant_id = t and p.status = 'active' and p.merged_into is null order by 3 desc, p.name limit n) x;
  out := out || jsonb_build_object('pain_points', jsonb_build_object('count', cnt, 'rows', rws));
  return out;
end $$;
revoke all on function free_check_results(uuid, integer) from public, anon, authenticated;
grant execute on function free_check_results(uuid, integer) to service_role;

-- Everything a person on a free check can see, in one answer. Signing in from the emailed link is what confirms
-- the address, so the first call is also what starts the check: nothing is spent before it.
create or replace function free_check_mine() returns jsonb
language plpgsql security definer set search_path = public as $$
declare v_email text; per signup_person; fc free_check; t tenant; made jsonb; res jsonb;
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
  return jsonb_build_object('state', fc.state, 'company', t.name, 'website', fc.host, 'waiting_until', case when fc.state = 'queued' and fc.start_after > now() + interval '2 minutes' then fc.start_after end,
    'stages', (select jsonb_agg(jsonb_build_object('key', s->>'key', 'label', s->>'label', 'state', s->>'state') order by o) from jsonb_array_elements(fc.stages) with ordinality x(s, o)),
    'stopped_early', fc.state = 'stopped', 'finished', fc.state in ('done', 'stopped', 'failed'),
    'rows', (fc.limits->>'rows')::integer, 'pages', (fc.limits->>'pages')::integer, 'pages_read', (select count(*) from document d where d.tenant_id = fc.tenant_id and d.kind = 'page'),
    'keep_days', (fc.limits->>'keep_days')::integer, 'keep_until', fc.keep_until,
    'paid_open', (select signup_paid_open from signup_settings) or exists (select 1 from signup_settings s where lower(per.email) = any(select lower(x) from unnest(s.test_addresses) x)),
    'results', res);
end $$;
revoke all on function free_check_mine() from public, anon;
grant execute on function free_check_mine() to authenticated;

-- The subscribe button: a ticket for the same Checkout the sign-up page's paid choice uses.
create or replace function free_check_subscribe() returns uuid
language plpgsql security definer set search_path = public as $$
declare v_email text; per signup_person; fc free_check; op uuid; s signup_settings;
begin
  select lower(u.email) into v_email from auth.users u where u.id = auth.uid() and u.email_confirmed_at is not null;
  select * into per from signup_person where lower(email) = v_email for update;
  select * into fc from free_check where person_id = per.id;
  if fc.id is null then raise exception 'there is no free check for this address'; end if;
  if fc.subscribed_at is not null then raise exception 'this company has already subscribed'; end if;
  select * into s from signup_settings;
  if not s.signup_paid_open and not (lower(per.email) = any(select lower(x) from unnest(s.test_addresses) x)) then raise exception 'Subscribing is not open yet. We will write to you when it is.'; end if;
  select id into op from signup_checkout where person_id = per.id and state in ('started', 'sent') and created_at > now() - interval '30 minutes' order by created_at desc limit 1;
  if op is null then insert into signup_checkout (person_id) values (per.id) returning id into op; end if;
  return op;
end $$;
revoke all on function free_check_subscribe() from public, anon;
grant execute on function free_check_subscribe() to authenticated;

-- A ticket for a person whose company is a free check is still a ticket to pay with.
create or replace function signup_checkout_ticket(p_op uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object('op', k.id, 'person', p.id, 'email', p.email, 'company', p.company, 'has_company', p.tenant_id is not null and not is_free_check(p.tenant_id), 'free_check', p.tenant_id is not null and is_free_check(p.tenant_id),
                            'customer', (select max(x.stripe_customer_id) from signup_checkout x where x.person_id = p.id),
                            'session_url', k.session_url, 'session_expires', k.session_expires, 'setup_fee', (select setup_fee_on from billing_settings))
    from signup_checkout k join signup_person p on p.id = k.person_id where k.id = p_op and k.created_at > now() - interval '30 minutes'
$$;

-- Payment. Three cases for the person the subscription names: no company yet (the paid choice: make one), a free
-- check (it becomes the account: nothing is read twice), or a company already paid for (only the record is updated).
create or replace function signup_paid(p_event text, p_type text, p_sub jsonb) returns jsonb
language plpgsql security definer set search_path = public as $$
declare per signup_person; pid text := p_sub->'metadata'->>'vc_signup'; st text := p_sub->>'status'; sid text := p_sub->>'id'; cus text := p_sub->>'customer';
        t uuid; pay uuid; base text; v_slug text; n integer := 0; made boolean := false; became boolean := false; out text; v_host text;
begin
  if pid is null or pid !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then raise exception 'not a sign-up'; end if;
  if coalesce((p_sub->>'livemode')::boolean, false) and not (select live_mode from billing_settings) then raise exception 'sandbox only: a live subscription was refused'; end if;
  select * into per from signup_person where id = pid::uuid for update;             -- one at a time for this person
  if per.id is null then return jsonb_build_object('result', 'refused', 'why', 'no such sign-up'); end if;
  if per.tenant_id is null or is_free_check(per.tenant_id) then
    if st not in ('active', 'trialing') then return jsonb_build_object('result', 'not paid yet'); end if;      -- nothing is created and nothing is spent before the payment succeeds
    if cus is null or not exists (select 1 from signup_checkout k where k.person_id = per.id and k.stripe_customer_id = cus) then
      return jsonb_build_object('result', 'refused', 'why', 'the Stripe customer is not the one this sign-up was sent to Checkout with');
    end if;
    if per.tenant_id is null then
      base := left(trim(both '-' from regexp_replace(lower(coalesce(per.company, per.website, 'company')), '[^a-z0-9]+', '-', 'g')), 30);
      if length(base) < 2 then base := 'company'; end if;
      v_slug := base;
      while exists (select 1 from tenant where tenant.slug = v_slug) loop n := n + 1; v_slug := base || '-' || n; end loop;
      v_host := site_host(per.website);
      insert into tenant (slug, name, own_domain, billed_to, country, settings) values (v_slug, per.company, coalesce(v_host, ''), 'company', coalesce(per.country, 'GB'), jsonb_build_object('signup', per.id, 'unreviewed', true)) returning id into t;
      insert into tracker_state (tenant_id, config) values (t, '{}'::jsonb) on conflict do nothing;
      if v_host is not null then
        insert into source (tenant_id, kind, config) values (t, 'website', jsonb_build_object('domain', v_host, 'respect_robots', true, 'include_subdomains', false, 'extra_domains', '[]'::jsonb));
        insert into job (tenant_id, kind, args) values (t, 'truth.rescan', '{}'::jsonb);                       -- the first reading of the website
      end if;
      update signup_person set tenant_id = t where id = per.id;
      made := true;
    else
      -- The free check becomes the account. Its pages, facts and conversations stay as they are; the limits become
      -- the plan's (billing_apply, below); what was held back is released; the proposals are offered for review.
      t := per.tenant_id;
      update tenant set billed_to = 'company', settings = (settings - 'free_check') || jsonb_build_object('was_free_check', true) where id = t;
      update free_check set subscribed_at = now() where tenant_id = t;
      update search_query set active = true, meta = meta - 'held' where tenant_id = t and meta->>'held' = 'free_check';
      update setup_step set state = case when step = 'searches' then 'accepted' else 'proposed' end, on_word_of = '', decided_at = null where tenant_id = t and state = 'unreviewed';
      delete from job where tenant_id = t and kind like 'free.%' and state = 'queued';                          -- stages not yet started: the plan's own jobs do that work now
      insert into job (tenant_id, kind, args) values (t, 'truth.rescan', '{}'::jsonb);                         -- the rest of the website. A page already held and unchanged is not read again
      became := true;
    end if;
    insert into billing_payer (kind, tenant_id, stripe_customer_id, livemode) values ('company', t, cus, coalesce((p_sub->>'livemode')::boolean, false)) returning id into pay;
    insert into billing_subscription (tenant_id, payer_id, stripe_subscription_id, status) values (t, pay, sid, 'incomplete');
    insert into invite (tenant_id, email, display_name, is_admin, can_answer, can_verify, can_engage, can_approve) values (t, per.email, coalesce(per.name, ''), true, true, true, true, true);
    update signup_checkout set state = 'paid' where person_id = per.id and stripe_customer_id = cus;
  end if;
  out := billing_apply(p_event, p_type, p_sub);
  select * into per from signup_person where id = per.id;
  return jsonb_build_object('result', out, 'made', made, 'became', became, 'tenant', per.tenant_id, 'email', per.email, 'send_link', per.signin_sent_at is null and not became);
end $$;
revoke all on function signup_paid(text, text, jsonb) from public, anon, authenticated;
grant execute on function signup_paid(text, text, jsonb) to service_role;

-- The page is told whether the two notification emails are on, with the rest.
create or replace function free_check_people(p_tenant uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object('email', p.email, 'name', p.name, 'emails_on', (select free_emails from signup_settings), 'test', f.test, 'notified', f.notified)
    from free_check f left join signup_person p on p.id = f.person_id where f.tenant_id = p_tenant;
$$;
revoke all on function free_check_people(uuid) from public, anon, authenticated;
grant execute on function free_check_people(uuid) to service_role;
