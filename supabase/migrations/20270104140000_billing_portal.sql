-- Billing, step 4 (first part): opening Stripe's hosted customer portal for the signed-in payer. As with Checkout,
-- the database decides AS THE CALLER whether they may act for this payer, and hands back a short-lived ticket.
create or replace function billing_portal_begin(p_tenant uuid) returns uuid language plpgsql security definer set search_path = public as $$
declare c tenant; u uuid := auth.uid(); ok boolean; b billing_subscription; cus text; op uuid;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  ok := (c.billed_to = 'company' and exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin))
     or (c.billed_to = 'agency' and is_agency_person(p_tenant, u));
  if not ok then raise exception 'billing for this company is not yours to change'; end if;
  select * into b from billing_subscription where tenant_id = p_tenant;
  select stripe_customer_id into cus from billing_payer where id = b.payer_id;
  if b.id is null or cus is null then raise exception 'there is nothing at Stripe to manage yet'; end if;
  insert into billing_operation (kind, tenant_id, payer_id, record_id, started_by) values ('portal', p_tenant, b.payer_id, b.id, u) returning id into op;
  return op;
end $$;
revoke all on function billing_portal_begin(uuid) from public, anon;
grant execute on function billing_portal_begin(uuid) to authenticated;

-- The ticket is good once, for five minutes.
create or replace function billing_portal_ticket(p_op uuid) returns jsonb language plpgsql security definer set search_path = public as $$
declare o billing_operation; cus text;
begin
  update billing_operation set state = 'done' where id = p_op and kind = 'portal' and state = 'started' and created_at > now() - interval '5 minutes' returning * into o;
  if o.id is null then return null; end if;
  select stripe_customer_id into cus from billing_payer where id = o.payer_id;
  return jsonb_build_object('op', o.id, 'customer', cus, 'configuration', (select portal_configuration from billing_settings));
end $$;
revoke all on function billing_portal_ticket(uuid) from public, anon, authenticated;
grant execute on function billing_portal_ticket(uuid) to service_role;
