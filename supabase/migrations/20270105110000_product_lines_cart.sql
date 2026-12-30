-- Adding product lines to a subscription becomes a cart: the payer says how many, sees Stripe's price for that
-- many, and pays once. Choosing WHICH product lines are followed is a separate step afterwards and never buys
-- anything. And the words: always "product lines", never "lines".
--
-- A cart of n is priced as packs of three (vc_deep_line_3) and the rest singly (vc_deep_line). It cannot hold
-- more than the company has product lines not yet covered: nobody can buy what they could not use.

create or replace function billing_upgrade_begin(p_tenant uuid, p_key text, p_add integer) returns uuid language plpgsql security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); ok boolean; b billing_subscription; st jsonb; op uuid; room integer;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  ok := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin)) or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if not ok then raise exception 'billing for this company is not yours to change'; end if;
  if p_key <> 'deep_lines' then raise exception 'that cannot be added from here'; end if;
  st := company_standing(p_tenant);
  if not coalesce((st->>'upgrades')::boolean, false) then raise exception 'the plan cannot be added to just now: the subscription must be active, paid up and not set to end'; end if;
  room := (st->'use'->>'lines')::int - coalesce((st->'limits'->>'deep_lines')::int, 0);
  if p_add is null or p_add < 1 then raise exception 'that is not a number we can add'; end if;
  if p_add > room then raise exception 'too many: % of your product lines are not yet followed in depth, so that is the most you can add', greatest(room, 0); end if;
  if exists (select 1 from billing_operation o where o.tenant_id = p_tenant and o.kind = 'upgrade' and o.state = 'done' and (o.detail->>'confirmed_at')::timestamptz > now() - interval '2 minutes') then
    raise exception 'an add-on was bought a moment ago: wait two minutes before adding another';
  end if;
  select * into b from billing_subscription where tenant_id = p_tenant;
  update billing_operation set state = 'failed', detail = detail || '{"note": "replaced by a newer offer"}'::jsonb where tenant_id = p_tenant and kind = 'upgrade' and state = 'started';
  insert into billing_operation (kind, tenant_id, payer_id, record_id, started_by, detail)
  values ('upgrade', p_tenant, b.payer_id, b.id, u, jsonb_build_object('key', 'deep_lines', 'add', p_add, 'packs', p_add / 3, 'singles', p_add % 3, 'had_limit', coalesce((st->'limits'->>'deep_lines')::int, 0),
          'proration_date', floor(extract(epoch from now()))::bigint)) returning id into op;
  return op;
end $$;
revoke all on function billing_upgrade_begin(uuid, text, integer) from public, anon;
grant execute on function billing_upgrade_begin(uuid, text, integer) to authenticated;

create or replace function billing_upgrade_mine(p_op uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare o billing_operation; b billing_subscription; st jsonb;
begin
  select * into o from billing_operation where id = p_op and kind = 'upgrade' and started_by = auth.uid() and state = 'started' and created_at > now() - interval '10 minutes';
  if o.id is null then return null; end if;
  st := company_standing(o.tenant_id);
  if not coalesce((st->>'upgrades')::boolean, false) then return null; end if;
  select * into b from billing_subscription where id = o.record_id;
  return jsonb_build_object('op', o.id, 'subscription', b.stripe_subscription_id, 'add', (o.detail->>'add')::int, 'packs', coalesce((o.detail->>'packs')::int, 0), 'singles', coalesce((o.detail->>'singles')::int, 0),
                            'proration_date', (o.detail->>'proration_date')::bigint, 'shown_due', (o.detail->>'shown_due')::bigint, 'shown_monthly', (o.detail->>'shown_monthly')::bigint);
end $$;
revoke all on function billing_upgrade_mine(uuid) from public, anon;
grant execute on function billing_upgrade_mine(uuid) to authenticated;

create or replace function line_picker(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; st jsonb; u uuid := auth.uid(); pays boolean; unpaid jsonb; lim integer;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  st := company_standing(p_tenant); lim := coalesce((st->'limits'->>'deep_lines')::int, 0);
  pays := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin)) or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if pays then
    select jsonb_build_object('at', o.detail->>'confirmed_at', 'pay_url', o.detail->>'pay_url', 'for', o.detail->>'for') into unpaid from billing_operation o
     where o.tenant_id = p_tenant and o.kind = 'upgrade' and o.state = 'failed' and o.detail ? 'pay_url' and (o.detail->>'confirmed_at')::timestamptz > now() - interval '23 hours'
       and lim <= coalesce((o.detail->>'had_limit')::int, lim)
       and not exists (select 1 from billing_operation n where n.tenant_id = p_tenant and n.kind = 'upgrade' and n.state = 'done' and n.created_at > o.created_at)
     order by o.created_at desc limit 1;
  end if;
  return jsonb_build_object(
    'lines', (select coalesce(jsonb_agg(jsonb_build_object('key', f.k, 'deep', d.id is not null, 'starts_on', d.starts_on, 'was', (select max(x.stopped_at) from deep_line x where x.tenant_id = p_tenant and x.line = f.k and x.stopped_at is not null)) order by f.n), '[]'::jsonb)
                from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) with ordinality f(k, n)
                left join deep_line d on d.tenant_id = p_tenant and d.line = f.k and d.stopped_at is null
               where s.tenant_id = p_tenant and f.k not in ('other', 'none')),
    'limit', lim, 'used', (st->'use'->>'deep_lines')::int, 'answers_month', coalesce((st->'limits'->>'deep_answers_month')::int, 0),
    'room', greatest((st->'use'->>'lines')::int - lim, 0),
    'may', setup_role(p_tenant) is not null, 'billed_to', c.billed_to, 'pays', pays, 'can_buy', pays and coalesce((st->>'upgrades')::boolean, false), 'market', c.country,
    'period_end', case when pays then st->'period_end' end, 'unpaid', unpaid);
end $$;
revoke all on function line_picker(uuid) from public, anon;
grant execute on function line_picker(uuid) to authenticated;

-- The words.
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
    raise exception 'Your plan holds % product lines and this would make %. Join two product lines into one, or ask us about the larger plan.', lim, n;
  end if;
  return new;
end $$;

create or replace function limit_deep_lines() returns trigger language plpgsql security definer set search_path = public as $$
declare lim integer; n integer;
begin
  select coalesce(deep_lines, 0) into lim from entitlement where tenant_id = new.tenant_id;
  select count(*) into n from deep_line where tenant_id = new.tenant_id and stopped_at is null;
  if n >= coalesce(lim, 0) then
    raise exception 'Your plan follows % product line% in depth and % already chosen. Untick one, or add product lines to your subscription.', coalesce(lim, 0), case when coalesce(lim, 0) = 1 then '' else 's' end, case when n = 1 then '1 is' else n || ' are' end;
  end if;
  return new;
end $$;

create or replace function set_deep_line(p_tenant uuid, p_line text, p_on boolean) returns jsonb language plpgsql security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); swapped boolean;
begin
  if setup_role(p_tenant) is null then raise exception 'only an admin of this company, or its agency, can choose the product lines'; end if;
  select * into c from tenant where id = p_tenant;
  if not exists (select 1 from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) f
                  where s.tenant_id = p_tenant and f = p_line and f not in ('other', 'none')) then
    raise exception 'that is not one of this company''s product lines';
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
