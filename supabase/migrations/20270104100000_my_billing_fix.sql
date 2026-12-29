-- my_billing: two of its variables had the names of columns it reads, which the database refuses as ambiguous.
-- What a signed-in person may see of their company's billing. Never a cost figure.
create or replace function my_billing(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare c tenant; st jsonb; u uuid := auth.uid(); adm boolean; agy boolean; pays boolean;
begin
  if u is null or p_tenant not in (select my_tenants()) then raise exception 'not your company'; end if;
  select * into c from tenant where id = p_tenant;
  adm := exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = u and m.is_admin);
  agy := is_agency_person(p_tenant, u);
  pays := (c.billed_to = 'company' and adm) or (c.billed_to = 'agency' and agy);
  st := company_standing(p_tenant);
  if c.billed_to = 'nobody' then
    return jsonb_build_object('billed_to', 'nobody', 'payer', false, 'limits', st->'limits', 'use', st->'use');
  end if;
  if not pays then
    return jsonb_build_object('billed_to', c.billed_to, 'payer', false, 'runs', st->'runs');
  end if;
  return jsonb_build_object('billed_to', c.billed_to, 'payer', true, 'runs', st->'runs', 'why', st->'why', 'state', st->'state', 'grace_until', st->'grace_until', 'ends_on', st->'ends_on',
    'period_end', st->'period_end', 'upgrades', st->'upgrades', 'items', st->'items', 'limits', st->'limits', 'use', st->'use', 'confirmed', (st->>'read_at') is not null);
end $$;
revoke all on function my_billing(uuid) from public, anon;
grant execute on function my_billing(uuid) to authenticated;

