-- Billing, step 1 and 2 of billing/README.md: who pays, the billing records, what each company is entitled to, and
-- the one function every limit is read from. No Stripe yet: every record here can be set by hand, and is in the tests.
--
-- Shape. The brief says both "one billing record per payer" and, in its decisions table, "one Stripe customer per
-- agency, and one subscription per company under it". The table wins: a payer holds the Stripe customer, and each
-- company holds its own subscription, because each company has its own add-ons.
--
-- Nothing here is readable or writable by a signed-in person directly. People read through my_billing() and the
-- operator through billing_overview(); the workers write as the service. A company never sees a cost figure.

-- 1. Who is billed. Only the service may change it: a company admin can update their own company's row, so without
-- this guard an admin could set their company to "nobody".
alter table tenant add column if not exists billed_to text not null default 'nobody';
alter table tenant drop constraint if exists tenant_billed_to_check;
alter table tenant add constraint tenant_billed_to_check check (billed_to in ('company', 'agency', 'nobody') and (billed_to <> 'agency' or agency_id is not null));

create or replace function guard_billed_to() returns trigger language plpgsql as $$
begin
  if new.billed_to is distinct from old.billed_to and auth.uid() is not null then
    raise exception 'who is billed is set by VeroContext, not from inside the account';
  end if;
  return new;
end $$;
drop trigger if exists tenant_guard_billed_to on tenant;
create trigger tenant_guard_billed_to before update of billed_to on tenant for each row execute function guard_billed_to();

-- 2. Settings: every number the brief gives, in one row, so none is a constant in code.
create table if not exists billing_settings (
  id boolean primary key default true check (id),
  grace_days integer not null default 7,              -- days a company keeps running after a payment first fails
  stale_days integer not null default 2,              -- our copy of a subscription is stale when not read from Stripe for this long
  warn_at numeric not null default 0.8,               -- share of the cost ceiling at which the operator is told
  base_markets integer not null default 1,
  base_lines integer not null default 12,
  base_product_pages integer not null default 150,
  base_questions_week integer not null default 75,
  deep_answers_month integer not null default 800,    -- answers a month for each deep line
  ceiling_base_usd numeric not null default 110,      -- direct cost ceiling for the month: a warning, never a stop
  ceiling_deep_line_usd numeric not null default 40,
  ceiling_market_usd numeric not null default 90,
  setup_fee_on boolean not null default false,
  updated_at timestamptz not null default now()
);
insert into billing_settings (id) values (true) on conflict do nothing;

-- 3. The payer: a company that pays for itself, or an agency. Holds the Stripe customer.
create table if not exists billing_payer (
  id uuid primary key default gen_random_uuid(),
  kind text not null check (kind in ('company', 'agency')),
  tenant_id uuid unique references tenant(id),
  agency_id uuid unique references agency(id),
  stripe_customer_id text unique,
  livemode boolean not null default false,
  link_token text unique,                             -- for a checkout link we send: unguessable, shows this payer's checkout only
  created_at timestamptz not null default now(),
  check ((kind = 'company' and tenant_id is not null and agency_id is null) or (kind = 'agency' and agency_id is not null and tenant_id is null))
);

-- 4. One subscription per company, as Stripe last reported it. items is lookup key -> quantity.
create table if not exists billing_subscription (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null unique references tenant(id),
  payer_id uuid not null references billing_payer(id),
  stripe_subscription_id text unique,
  status text not null default 'none' check (status in ('none', 'incomplete', 'incomplete_expired', 'trialing', 'active', 'past_due', 'unpaid', 'canceled', 'paused')),
  items jsonb not null default '{}',
  current_period_end timestamptz,
  cancel_at timestamptz,                              -- set to end on this date
  first_failed_at timestamptz,                        -- when the payment now being retried first failed
  livemode boolean not null default false,
  read_at timestamptz,                                -- when this was last read from Stripe
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 5. What a company may hold. null means no limit. Written from the subscription's items, or by the operator for
-- a company billed to nobody.
create table if not exists entitlement (
  tenant_id uuid primary key references tenant(id),
  markets integer, lines integer, product_pages integer, questions_week integer,
  deep_lines integer not null default 0,
  deep_answers_month integer not null default 0,
  cost_ceiling_usd numeric,
  source text not null default 'operator' check (source in ('operator', 'subscription')),
  note text not null default '',
  set_at timestamptz not null default now()
);

-- 6. What the operator has been told about a company's cost this month, so each thing is said once.
create table if not exists billing_notice (
  tenant_id uuid not null references tenant(id),
  month date not null,
  level text not null check (level in ('warn', 'over', 'stale')),
  told_at timestamptz not null default now(),
  primary key (tenant_id, month, level)
);

do $$ declare t text; begin
  foreach t in array array['billing_settings', 'billing_payer', 'billing_subscription', 'entitlement', 'billing_notice'] loop
    execute format('alter table %I enable row level security', t);
    execute format('revoke all on %I from anon, authenticated', t);
  end loop;
end $$;

-- Every company that exists today is billed to nobody and keeps exactly what it has: no count limits. The cost
-- ceiling is the base plan's, because it is only ever a signal to the operator.
insert into entitlement (tenant_id, cost_ceiling_usd, source, note)
select id, (select ceiling_base_usd from billing_settings), 'operator', 'Billed to nobody. No count limits; set by the operator.' from tenant
on conflict do nothing;

-- What a subscription's items entitle a company to.
create or replace function entitlement_for_items(p_items jsonb) returns entitlement language sql stable set search_path = public as $$
  select null::uuid, s.base_markets + m.q, s.base_lines, s.base_product_pages, s.base_questions_week, d.q,
         case when d.q > 0 then s.deep_answers_month else 0 end,
         s.ceiling_base_usd + s.ceiling_deep_line_usd * d.q + s.ceiling_market_usd * m.q, 'subscription', '', now()
    from billing_settings s,
         lateral (select coalesce((p_items->>'vc_market')::int, 0) q) m,
         lateral (select coalesce((p_items->>'vc_deep_line')::int, 0) + 3 * coalesce((p_items->>'vc_deep_line_3')::int, 0) q) d
$$;

-- Store them for a company whose subscription has just been read.
create or replace function apply_entitlement(p_tenant uuid) returns void language plpgsql security definer set search_path = public as $$
declare e entitlement; it jsonb;
begin
  select items into it from billing_subscription where tenant_id = p_tenant;
  if it is null then return; end if;
  e := entitlement_for_items(it);
  insert into entitlement (tenant_id, markets, lines, product_pages, questions_week, deep_lines, deep_answers_month, cost_ceiling_usd, source, note, set_at)
  values (p_tenant, e.markets, e.lines, e.product_pages, e.questions_week, e.deep_lines, e.deep_answers_month, e.cost_ceiling_usd, 'subscription', '', now())
  on conflict (tenant_id) do update set markets = excluded.markets, lines = excluded.lines, product_pages = excluded.product_pages, questions_week = excluded.questions_week,
    deep_lines = excluded.deep_lines, deep_answers_month = excluded.deep_answers_month, cost_ceiling_usd = excluded.cost_ceiling_usd, source = 'subscription', note = '', set_at = now();
end $$;

-- What a company holds now, counted the way the limits count it.
create or replace function company_use(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
    'markets', 1,
    'lines', (select count(*) from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) f
               where s.tenant_id = t and f not in ('other', 'none')),
    'product_pages', (select count(*) from article where tenant_id = t and slug like 'ctx-product-%' and approved_version is not null),
    'questions_week', (select count(*) from answer_question q where q.tenant_id = t and q.retired_at is null
                        and q.cohort = (select max(cohort) from answer_question where tenant_id = t)),
    'deep_lines', 0)
$$;

-- THE one place. Whether a company's paid work may run, and why not, read from our own records only: nothing
-- here, and nothing that calls it, asks Stripe. The job runner, the older workers and the pages all read this.
create or replace function company_standing(t uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; s billing_settings; b billing_subscription; e entitlement; runs boolean := true; why text := ''; state text := 'free';
        stale boolean := false; grace timestamptz; upgrades boolean := false; cost numeric; lvl text := 'ok';
begin
  select * into c from tenant where id = t;
  if not found then return jsonb_build_object('runs', false, 'why', 'no such company', 'state', 'none'); end if;
  select * into s from billing_settings;
  select * into e from entitlement where tenant_id = t;
  if c.billed_to <> 'nobody' then
    select * into b from billing_subscription where tenant_id = t;
    if b.id is null or b.status in ('none', 'incomplete') then
      runs := false; state := 'not_started'; why := 'the first payment has not been completed, so nothing has been started';
    else
      stale := b.read_at is null or b.read_at < now() - make_interval(days => s.stale_days);
      if b.status in ('active', 'trialing') then
        state := case when b.cancel_at is not null then 'ending' else 'active' end; upgrades := b.cancel_at is null;
        if b.cancel_at is not null and b.cancel_at < now() and not stale then
          runs := false; state := 'ended'; why := 'the subscription ended on ' || to_char(b.cancel_at, 'FMDD Month YYYY');
        end if;
      elsif b.status = 'past_due' then
        grace := coalesce(b.first_failed_at, b.updated_at) + make_interval(days => s.grace_days); state := 'retrying';
        if now() > grace and not stale then
          runs := false; state := 'overdue'; why := 'a payment failed on ' || to_char(coalesce(b.first_failed_at, b.updated_at), 'FMDD Month') || ' and has not been put right';
        end if;
      else
        runs := false; state := case when b.status = 'unpaid' then 'overdue' else 'ended' end;
        why := case when b.status = 'unpaid' then 'payment has not been made' when b.status = 'paused' then 'the subscription is paused' else 'the subscription has ended' end;
      end if;
    end if;
  end if;
  select coalesce(sum(usd), 0) into cost from cost_line where tenant_id = t and at >= date_trunc('month', now());
  if e.cost_ceiling_usd is not null and e.cost_ceiling_usd > 0 then
    lvl := case when cost > e.cost_ceiling_usd then 'over' when cost >= e.cost_ceiling_usd * s.warn_at then 'warn' else 'ok' end;
  end if;
  return jsonb_build_object('billed_to', c.billed_to, 'runs', runs, 'why', why, 'state', state, 'status', coalesce(b.status, ''), 'stale', stale and c.billed_to <> 'nobody' and b.id is not null,
    'grace_until', grace, 'ends_on', b.cancel_at, 'period_end', b.current_period_end, 'upgrades', upgrades and runs, 'read_at', b.read_at, 'items', coalesce(b.items, '{}'::jsonb),
    'limits', jsonb_build_object('markets', e.markets, 'lines', e.lines, 'product_pages', e.product_pages, 'questions_week', e.questions_week, 'deep_lines', coalesce(e.deep_lines, 0), 'deep_answers_month', coalesce(e.deep_answers_month, 0)),
    'limits_from', coalesce(e.source, 'none'), 'use', company_use(t),
    'month_cost', round(cost, 2), 'ceiling', e.cost_ceiling_usd, 'cost_level', lvl);
end $$;
revoke all on function company_standing(uuid) from public, anon, authenticated;
revoke all on function company_use(uuid) from public, anon, authenticated;
revoke all on function apply_entitlement(uuid) from public, anon, authenticated;
revoke all on function entitlement_for_items(jsonb) from public, anon, authenticated;

-- Count limits bite when the thing is made, whoever makes it. Only an increase is refused: a company that already
-- holds more than it pays for keeps what it has, and nothing is deleted.
create or replace function limit_lines() returns trigger language plpgsql security definer set search_path = public as $$
declare lim integer; n integer; was integer := 0;
begin
  select lines into lim from entitlement where tenant_id = new.tenant_id;
  if lim is null then return new; end if;
  select count(*) into n from jsonb_array_elements_text(case when jsonb_typeof(new.config->'families') = 'array' then new.config->'families' else '[]'::jsonb end) f where f not in ('other', 'none');
  if tg_op = 'UPDATE' then
    select count(*) into was from jsonb_array_elements_text(case when jsonb_typeof(old.config->'families') = 'array' then old.config->'families' else '[]'::jsonb end) f where f not in ('other', 'none');
  end if;
  if n > lim and n > was then
    raise exception 'Your plan holds % lines and this would make %. Join two lines into one, or ask us about the larger plan.', lim, n;
  end if;
  return new;
end $$;
drop trigger if exists tracker_state_limit_lines on tracker_state;
create trigger tracker_state_limit_lines before insert or update of config on tracker_state for each row execute function limit_lines();

create or replace function limit_product_pages() returns trigger language plpgsql security definer set search_path = public as $$
declare lim integer; n integer;
begin
  if new.slug not like 'ctx-product-%' or new.approved_version is null or old.approved_version is not null then return new; end if;
  select product_pages into lim from entitlement where tenant_id = new.tenant_id;
  if lim is null then return new; end if;
  select count(*) into n from article where tenant_id = new.tenant_id and slug like 'ctx-product-%' and approved_version is not null and id <> new.id;
  if n >= lim then
    raise exception 'Your plan holds % approved product pages and you have %. Ask us about the larger plan to approve more.', lim, n;
  end if;
  return new;
end $$;
drop trigger if exists article_limit_product_pages on article;
create trigger article_limit_product_pages before update of approved_version on article for each row execute function limit_product_pages();

create or replace function limit_questions() returns trigger language plpgsql security definer set search_path = public as $$
declare lim integer; n integer;
begin
  select questions_week into lim from entitlement where tenant_id = new.tenant_id;
  if lim is null then return new; end if;
  select count(*) into n from answer_question where tenant_id = new.tenant_id and retired_at is null and cohort = new.cohort;
  if n >= lim then
    raise exception 'Your plan tracks % questions a week and the set already has %. Drop a question to add another, or add deep answer tracking for a line.', lim, n;
  end if;
  return new;
end $$;
drop trigger if exists answer_question_limit on answer_question;
create trigger answer_question_limit before insert on answer_question for each row execute function limit_questions();

-- What a signed-in person may see of their company's billing. Never a cost figure.
create or replace function my_billing(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; st jsonb; u uuid := auth.uid(); is_admin boolean; is_agency boolean; payer boolean;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  is_admin := exists (select 1 from member where tenant_id = p_tenant and user_id = u and is_admin);
  is_agency := is_agency_person(p_tenant, u);
  payer := (c.billed_to = 'company' and is_admin) or (c.billed_to = 'agency' and is_agency);
  st := company_standing(p_tenant);
  if c.billed_to = 'nobody' then
    return jsonb_build_object('billed_to', 'nobody', 'payer', false, 'limits', st->'limits', 'use', st->'use');
  end if;
  if not payer then
    return jsonb_build_object('billed_to', c.billed_to, 'payer', false, 'runs', st->'runs');
  end if;
  return jsonb_build_object('billed_to', c.billed_to, 'payer', true, 'runs', st->'runs', 'why', st->'why', 'state', st->'state', 'grace_until', st->'grace_until', 'ends_on', st->'ends_on',
    'period_end', st->'period_end', 'upgrades', st->'upgrades', 'items', st->'items', 'limits', st->'limits', 'use', st->'use', 'confirmed', (st->>'read_at') is not null);
end $$;
revoke all on function my_billing(uuid) from public, anon;
grant execute on function my_billing(uuid) to authenticated;

-- The operator's view: every company's state, limits, use and this month's direct cost against its ceiling.
create or replace function billing_overview() returns jsonb language plpgsql stable security definer set search_path = public as $$
declare rows jsonb;
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  select coalesce(jsonb_agg(x.st || jsonb_build_object('tenant_id', x.id, 'name', x.name, 'slug', x.slug, 'payer', x.payer,
           'top_steps', (select coalesce(jsonb_agg(jsonb_build_object('step', z.step, 'usd', z.usd) order by z.usd desc), '[]'::jsonb)
                           from (select step, round(sum(usd), 2) usd from cost_line where tenant_id = x.id and at >= date_trunc('month', now()) group by 1 order by 2 desc limit 3) z))
         order by (x.st->>'cost_level' = 'over') desc, (x.st->>'runs')::boolean, x.name), '[]'::jsonb) into rows
    from (select t.id, t.name, t.slug, company_standing(t.id) st,
                 case t.billed_to when 'agency' then (select name from agency where id = t.agency_id) when 'company' then t.name else '' end payer
            from tenant t) x;
  return jsonb_build_object('companies', rows,
    'paying', (select count(*) from jsonb_array_elements(rows) r where r->>'billed_to' <> 'nobody' and (r->>'runs')::boolean),
    'free', (select count(*) from jsonb_array_elements(rows) r where r->>'billed_to' = 'nobody'),
    'overdue', (select count(*) from jsonb_array_elements(rows) r where r->>'state' in ('overdue', 'retrying')),
    'stopped', (select count(*) from jsonb_array_elements(rows) r where not (r->>'runs')::boolean),
    'settings', (select to_jsonb(s) - 'id' from billing_settings s));
end $$;
revoke all on function billing_overview() from public, anon;
grant execute on function billing_overview() to authenticated;
