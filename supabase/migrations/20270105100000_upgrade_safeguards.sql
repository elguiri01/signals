-- Adding to a plan must be unmistakable, and provable afterwards. Four safeguards on the database side:
--   1. What the payer was shown (Stripe's two amounts) is stored when it is shown. Confirming must send the same
--      amounts back with an explicit acknowledgement, or it is refused.
--   2. An offer lasts ten minutes, not thirty.
--   3. After an add-on is bought, another cannot be started for the same company for two minutes. A second
--      purchase is then a decision, not a run of clicks.
--   4. Every purchase is kept with who confirmed it, when, and what they were shown, and listed on Billing. A
--      payment that did not go through stays on the page with Stripe's invoice link until it is settled or a day old.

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
  if exists (select 1 from billing_operation o where o.tenant_id = p_tenant and o.kind = 'upgrade' and o.state = 'done' and (o.detail->>'confirmed_at')::timestamptz > now() - interval '2 minutes') then
    raise exception 'an add-on was bought a moment ago: wait two minutes before adding another';
  end if;
  select * into b from billing_subscription where tenant_id = p_tenant;
  update billing_operation set state = 'failed', detail = detail || '{"note": "replaced by a newer offer"}'::jsonb where tenant_id = p_tenant and kind = 'upgrade' and state = 'started';   -- one open offer at a time
  insert into billing_operation (kind, tenant_id, payer_id, record_id, started_by, detail)
  values ('upgrade', p_tenant, b.payer_id, b.id, u, jsonb_build_object('key', p_key, 'add', p_add, 'proration_date', floor(extract(epoch from now()))::bigint)) returning id into op;
  return op;
end $$;
revoke all on function billing_upgrade_begin(uuid, text, integer) from public, anon;
grant execute on function billing_upgrade_begin(uuid, text, integer) to authenticated;

create or replace function billing_upgrade_shown(p_op uuid, p_due bigint, p_monthly bigint, p_currency text, p_for text) returns void language sql security definer set search_path = public as $$
  update billing_operation set detail = detail || jsonb_build_object('shown_due', p_due, 'shown_monthly', p_monthly, 'currency', p_currency, 'shown_at', now(), 'for', left(coalesce(p_for, ''), 80))
   where id = p_op and kind = 'upgrade' and state = 'started'
$$;
revoke all on function billing_upgrade_shown(uuid, bigint, bigint, text, text) from public, anon, authenticated;
grant execute on function billing_upgrade_shown(uuid, bigint, bigint, text, text) to service_role;

create or replace function billing_upgrade_mine(p_op uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare o billing_operation; b billing_subscription; st jsonb;
begin
  select * into o from billing_operation where id = p_op and kind = 'upgrade' and started_by = auth.uid() and state = 'started' and created_at > now() - interval '10 minutes';
  if o.id is null then return null; end if;
  st := company_standing(o.tenant_id);
  if not coalesce((st->>'upgrades')::boolean, false) then return null; end if;
  select * into b from billing_subscription where id = o.record_id;
  return jsonb_build_object('op', o.id, 'subscription', b.stripe_subscription_id, 'key', o.detail->>'key', 'add', (o.detail->>'add')::int, 'proration_date', (o.detail->>'proration_date')::bigint,
                            'shown_due', (o.detail->>'shown_due')::bigint, 'shown_monthly', (o.detail->>'shown_monthly')::bigint);
end $$;
revoke all on function billing_upgrade_mine(uuid) from public, anon;
grant execute on function billing_upgrade_mine(uuid) to authenticated;

create or replace function billing_upgrade_close(p_op uuid, p_state text, p_extra jsonb) returns void language sql security definer set search_path = public as $$
  update billing_operation set state = p_state, detail = detail || coalesce(p_extra, '{}'::jsonb) || jsonb_build_object('confirmed_at', now()) where id = p_op and kind = 'upgrade' and state = 'started'
$$;
revoke all on function billing_upgrade_close(uuid, text, jsonb) from public, anon, authenticated;
grant execute on function billing_upgrade_close(uuid, text, jsonb) to service_role;

-- The picker also says when the next payment is, and keeps an unpaid add-on in view.
create or replace function line_picker(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; st jsonb; u uuid := auth.uid(); pays boolean; unpaid jsonb;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  st := company_standing(p_tenant);
  pays := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin)) or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if pays then
    select jsonb_build_object('at', o.detail->>'confirmed_at', 'pay_url', o.detail->>'pay_url', 'for', o.detail->>'for') into unpaid from billing_operation o
     where o.tenant_id = p_tenant and o.kind = 'upgrade' and o.state = 'failed' and o.detail ? 'pay_url' and (o.detail->>'confirmed_at')::timestamptz > now() - interval '23 hours'
       and not exists (select 1 from billing_subscription b where b.tenant_id = p_tenant and b.updated_at > (o.detail->>'confirmed_at')::timestamptz and (b.items->>'vc_deep_line')::int > coalesce((o.detail->>'had')::int, 0))
       and not exists (select 1 from billing_operation n where n.tenant_id = p_tenant and n.kind = 'upgrade' and n.state = 'done' and n.created_at > o.created_at)
     order by o.created_at desc limit 1;
  end if;
  return jsonb_build_object(
    'lines', (select coalesce(jsonb_agg(jsonb_build_object('key', f.k, 'deep', d.id is not null, 'starts_on', d.starts_on, 'was', (select max(x.stopped_at) from deep_line x where x.tenant_id = p_tenant and x.line = f.k and x.stopped_at is not null)) order by f.n), '[]'::jsonb)
                from tracker_state s, jsonb_array_elements_text(case when jsonb_typeof(s.config->'families') = 'array' then s.config->'families' else '[]'::jsonb end) with ordinality f(k, n)
                left join deep_line d on d.tenant_id = p_tenant and d.line = f.k and d.stopped_at is null
               where s.tenant_id = p_tenant and f.k not in ('other', 'none')),
    'limit', coalesce((st->'limits'->>'deep_lines')::int, 0), 'used', (st->'use'->>'deep_lines')::int, 'answers_month', coalesce((st->'limits'->>'deep_answers_month')::int, 0),
    'may', setup_role(p_tenant) is not null, 'billed_to', c.billed_to, 'pays', pays, 'can_buy', pays and coalesce((st->>'upgrades')::boolean, false), 'market', c.country,
    'period_end', case when pays then st->'period_end' end, 'unpaid', unpaid);
end $$;
revoke all on function line_picker(uuid) from public, anon;
grant execute on function line_picker(uuid) to authenticated;

-- What was added to a plan, by whom and when, for the payer's Billing page.
create or replace function billing_changes(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); pays boolean;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  pays := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin)) or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if not pays then return '[]'::jsonb; end if;
  return (select coalesce(jsonb_agg(jsonb_build_object('at', coalesce(o.detail->>'confirmed_at', o.created_at::text), 'by', (select email from auth.users where id = o.started_by), 'key', o.detail->>'key', 'add', o.detail->>'add',
                 'for', o.detail->>'for', 'monthly', o.detail->>'shown_monthly', 'due', o.detail->>'shown_due', 'currency', o.detail->>'currency', 'paid', o.state = 'done') order by o.created_at desc), '[]'::jsonb)
            from billing_operation o where o.tenant_id = p_tenant and o.kind = 'upgrade' and (o.state = 'done' or (o.state = 'failed' and o.detail ? 'pay_url')));
end $$;
revoke all on function billing_changes(uuid) from public, anon;
grant execute on function billing_changes(uuid) to authenticated;
