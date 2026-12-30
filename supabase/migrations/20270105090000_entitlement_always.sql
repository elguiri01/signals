-- Every company always has a record of what it may hold. The nightly self-test wipes the test company's rows and
-- took its entitlement with them; and a company made after 29 December had none. Put back any that are missing,
-- and make one whenever a company is made: no count limits, the base cost ceiling, as for a company billed to nobody.
insert into entitlement (tenant_id, cost_ceiling_usd, source, note)
select id, (select ceiling_base_usd from billing_settings), 'operator', 'Billed to nobody. No count limits; set by the operator.' from tenant
on conflict do nothing;

create or replace function tenant_gets_entitlement() returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into entitlement (tenant_id, cost_ceiling_usd, source, note)
  values (new.id, (select ceiling_base_usd from billing_settings), 'operator', 'Billed to nobody. No count limits; set by the operator.') on conflict do nothing;
  return new;
end $$;
drop trigger if exists tenant_entitlement on tenant;
create trigger tenant_entitlement after insert on tenant for each row execute function tenant_gets_entitlement();
