-- Every fact the software extracts is checked a second time against the passage it came from: right product, right
-- measure, right value. A fact that fails goes back to unverified with the reason, and the policy will not accept it
-- again until a person confirms or corrects it. tools/verify_facts.py writes these columns.
alter table fact
  add column check_result text check (check_result in ('ok', 'relabelled', 'unclear', 'wrong_measure', 'wrong_value', 'wrong_product', 'not_stated')),
  add column check_note   text not null default '',
  add column checked_at   timestamptz;
create index fact_check on fact (tenant_id, check_result) where check_result not in ('ok', 'relabelled', 'unclear');

CREATE OR REPLACE FUNCTION public.apply_policy(p_tenant uuid)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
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
                        (select 1 from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id and d.kind in ('pdf', 'upload'))
                      then 'website' else 'document' end
    from fact f
    where f.tenant_id = p_tenant and f.status in ('draft', 'accepted') and f.kind is not null and f.kind <> 'external'
      and not exists (select 1 from fact_conflict k where k.tenant_id = p_tenant and k.resolved_at is null and f.id in (k.fact_a, k.fact_b))
      and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id is not null)
      and coalesce(f.check_result, 'ok') in ('ok', 'relabelled', 'unclear')       -- our own check of the fact against its passage did not fail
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
end $function$;
