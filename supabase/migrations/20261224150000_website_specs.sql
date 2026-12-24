-- 20261224150000_website_specs.sql -- Adrian, 2026-12-24, "middle path".
-- A specification stated only on the company's own website is accepted too, where the policy accepts
-- specifications, but is marked as resting on the website alone. When a manufacturer document later disagrees
-- it becomes a contradiction like any other, and a contradiction always needs a person.
alter table fact add column accepted_on text check (accepted_on in ('document', 'website'));

create or replace function apply_policy(p_tenant uuid) returns jsonb language plpgsql security definer set search_path = public as $$
declare c tenant; n_in integer; n_out integer;
begin
  if auth.uid() is not null and not can_write(p_tenant) then
    raise exception 'only the company''s admin or its agency can apply the verification policy';
  end if;
  select * into c from tenant where id = p_tenant;
  if not found then
    raise exception 'no such company';
  end if;
  perform set_config('vc.policy', 'on', true);
  create temporary table if not exists _takes (fact_id uuid primary key, basis text) on commit drop;
  truncate _takes;
  insert into _takes
    select f.id, case when f.kind = 'specification' and not exists
                        (select 1 from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id and d.kind = 'pdf')
                      then 'website' else 'document' end
    from fact f
    where f.tenant_id = p_tenant and f.status in ('draft', 'accepted') and f.kind is not null and f.kind <> 'external'
      and not exists (select 1 from fact_conflict k where k.tenant_id = p_tenant and k.resolved_at is null and f.id in (k.fact_a, k.fact_b))
      and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id is not null)
      and ( (f.kind = 'company_statement' and c.accept_statements)
         or (f.kind = 'specification' and c.accept_specifications)
         or (f.kind = 'other' and c.accept_other) );
  update fact f set status = 'accepted', accepted_at = coalesce(f.accepted_at, now()), accepted_on = t.basis
    from _takes t where t.fact_id = f.id and (f.status = 'draft' or f.accepted_on is distinct from t.basis);
  get diagnostics n_in = row_count;
  update fact f set status = 'draft', accepted_at = null, accepted_on = null where f.tenant_id = p_tenant and f.status = 'accepted' and f.id not in (select fact_id from _takes);
  get diagnostics n_out = row_count;
  perform set_config('vc.policy', '', true);
  return jsonb_build_object('accepted', n_in, 'returned_to_unverified', n_out);
end $$;
