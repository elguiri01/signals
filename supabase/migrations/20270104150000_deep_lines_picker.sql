-- The picker on the Set-up page: which lines are followed in depth, up to what the plan holds, and adding to the
-- plan when one more is wanted. See billing/README.md, "What a plan holds, and upgrades".
--
-- A deep line is a choice with a history. Unticking a line stops it and keeps the row: a trend needs the same
-- questions asked over time, so what was gathered is never deleted.
create table if not exists deep_line (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references tenant(id),
  line text not null,
  market text not null,
  chosen_by uuid, chosen_at timestamptz not null default now(),
  starts_on date not null default current_date,       -- a swap starts at the next monthly full run
  stopped_by uuid, stopped_at timestamptz
);
create unique index if not exists deep_line_one_open on deep_line (tenant_id, line, market) where stopped_at is null;
alter table deep_line enable row level security;
revoke all on deep_line from anon, authenticated;

create or replace function limit_deep_lines() returns trigger language plpgsql security definer set search_path = public as $$
declare lim integer; n integer;
begin
  select coalesce(deep_lines, 0) into lim from entitlement where tenant_id = new.tenant_id;
  select count(*) into n from deep_line where tenant_id = new.tenant_id and stopped_at is null;
  if n >= coalesce(lim, 0) then
    raise exception 'Your plan follows % line% in depth and % already chosen. Untick one, or add deep answer tracking for another line.', coalesce(lim, 0), case when coalesce(lim, 0) = 1 then '' else 's' end, case when n = 1 then '1 is' else n || ' are' end;
  end if;
  return new;
end $$;
drop trigger if exists deep_line_limit on deep_line;
create trigger deep_line_limit before insert on deep_line for each row execute function limit_deep_lines();

create or replace function company_use(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
    'markets', 1,
    'lines', (select count(*) from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) f
               where s.tenant_id = t and f not in ('other', 'none')),
    'product_pages', (select count(*) from article where tenant_id = t and slug like 'ctx-product-%' and approved_version is not null),
    'questions_week', (select count(*) from answer_question q where q.tenant_id = t and q.retired_at is null
                        and q.cohort = (select max(cohort) from answer_question where tenant_id = t)),
    'deep_lines', (select count(*) from deep_line where tenant_id = t and stopped_at is null))
$$;
revoke all on function company_use(uuid) from public, anon, authenticated;

-- What the picker shows. Any member of the company may look; `may` says whether this person may tick, and `pays`
-- whether they are the one who could add to the plan. No cost figure of ours is here.
create or replace function line_picker(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; st jsonb; u uuid := auth.uid(); pays boolean;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  st := company_standing(p_tenant);
  pays := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin)) or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  return jsonb_build_object(
    'lines', (select coalesce(jsonb_agg(jsonb_build_object('key', f.k, 'deep', d.id is not null, 'starts_on', d.starts_on, 'was', (select max(x.stopped_at) from deep_line x where x.tenant_id = p_tenant and x.line = f.k and x.stopped_at is not null)) order by f.n), '[]'::jsonb)
                from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) with ordinality f(k, n)
                left join deep_line d on d.tenant_id = p_tenant and d.line = f.k and d.stopped_at is null
               where s.tenant_id = p_tenant and f.k not in ('other', 'none')),
    'limit', coalesce((st->'limits'->>'deep_lines')::int, 0), 'used', (st->'use'->>'deep_lines')::int, 'answers_month', coalesce((st->'limits'->>'deep_answers_month')::int, 0),
    'may', setup_role(p_tenant) is not null, 'billed_to', c.billed_to, 'pays', pays, 'can_buy', pays and coalesce((st->>'upgrades')::boolean, false), 'market', c.country);
end $$;
revoke all on function line_picker(uuid) from public, anon;
grant execute on function line_picker(uuid) to authenticated;

create or replace function set_deep_line(p_tenant uuid, p_line text, p_on boolean) returns jsonb language plpgsql security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); swapped boolean;
begin
  if setup_role(p_tenant) is null then raise exception 'only an admin of this company, or its agency, can choose the lines'; end if;
  select * into c from tenant where id = p_tenant;
  if not exists (select 1 from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) f
                  where s.tenant_id = p_tenant and f = p_line and f not in ('other', 'none')) then
    raise exception 'that is not one of this company''s lines';
  end if;
  if p_on then
    if exists (select 1 from deep_line where tenant_id = p_tenant and line = p_line and market = coalesce(c.country, '') and stopped_at is null) then return line_picker(p_tenant); end if;
    swapped := exists (select 1 from deep_line where tenant_id = p_tenant and stopped_at >= date_trunc('month', now()));
    insert into deep_line (tenant_id, line, market, chosen_by, starts_on)
    values (p_tenant, p_line, coalesce(c.country, ''), u, case when swapped then (date_trunc('month', now()) + interval '1 month')::date else current_date end);
  else
    update deep_line set stopped_at = now(), stopped_by = u where tenant_id = p_tenant and line = p_line and stopped_at is null;
  end if;
  return line_picker(p_tenant);
end $$;
revoke all on function set_deep_line(uuid, text, boolean) from public, anon;
grant execute on function set_deep_line(uuid, text, boolean) to authenticated;

-- Adding to the plan. Called as the signed-in person: the database decides whether they are the payer and whether
-- the plan can be added to now. The amount is never worked out here; it comes from Stripe's preview.
create or replace function billing_upgrade_begin(p_tenant uuid, p_key text, p_add integer) returns uuid language plpgsql security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); ok boolean; b billing_subscription; st jsonb; op uuid;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  ok := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin)) or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if not ok then raise exception 'billing for this company is not yours to change'; end if;
  if p_key not in ('vc_deep_line', 'vc_deep_line_3') then raise exception 'that cannot be added from here'; end if;
  if p_add is null or p_add < 1 or p_add > 10 then raise exception 'that is not a number we can add'; end if;
  st := company_standing(p_tenant);
  if not coalesce((st->>'upgrades')::boolean, false) then raise exception 'the plan cannot be added to just now: the subscription must be active, paid up and not set to end'; end if;
  select * into b from billing_subscription where tenant_id = p_tenant;
  insert into billing_operation (kind, tenant_id, payer_id, record_id, started_by, detail)
  values ('upgrade', p_tenant, b.payer_id, b.id, u, jsonb_build_object('key', p_key, 'add', p_add, 'proration_date', floor(extract(epoch from now()))::bigint)) returning id into op;
  return op;
end $$;
revoke all on function billing_upgrade_begin(uuid, text, integer) from public, anon;
grant execute on function billing_upgrade_begin(uuid, text, integer) to authenticated;

-- The worker reads an upgrade back AS THE PERSON who started it, at preview and again at confirm.
create or replace function billing_upgrade_mine(p_op uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare o billing_operation; b billing_subscription; st jsonb;
begin
  select * into o from billing_operation where id = p_op and kind = 'upgrade' and started_by = auth.uid() and state = 'started' and created_at > now() - interval '30 minutes';
  if o.id is null then return null; end if;
  st := company_standing(o.tenant_id);
  if not coalesce((st->>'upgrades')::boolean, false) then return null; end if;
  select * into b from billing_subscription where id = o.record_id;
  return jsonb_build_object('op', o.id, 'subscription', b.stripe_subscription_id, 'key', o.detail->>'key', 'add', (o.detail->>'add')::int, 'proration_date', (o.detail->>'proration_date')::bigint);
end $$;
revoke all on function billing_upgrade_mine(uuid) from public, anon;
grant execute on function billing_upgrade_mine(uuid) to authenticated;

create or replace function billing_upgrade_done(p_op uuid, p_state text, p_note text) returns void language sql security definer set search_path = public as $$
  update billing_operation set state = p_state, detail = detail || jsonb_build_object('note', coalesce(p_note, '')) where id = p_op and kind = 'upgrade' and state = 'started'
$$;
revoke all on function billing_upgrade_done(uuid, text, text) from public, anon, authenticated;
grant execute on function billing_upgrade_done(uuid, text, text) to service_role;
