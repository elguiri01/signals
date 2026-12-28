-- Item 7: a person rules on sentences the statement check has seen, so the check can be measured against a person.
create or replace function judge_next() returns jsonb language plpgsql security definer set search_path = public as $$
declare r jsonb; nxt jsonb;
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  -- disagreements between the judges first: they are where a ruling tells us most
  select jsonb_build_object('id', j.id, 'kind', j.kind, 'body', btrim(j.body), 'facts', j.facts, 'product', j.product, 'section', j.section, 'company', t.name)
    into nxt from judge_item j join tenant t on t.id = j.tenant_id
   where j.origin = 'written' and j.label is null
   order by (select count(distinct v.value->>'ok') from jsonb_each(j.verdicts) v) desc, md5(j.id::text) limit 1;
  select jsonb_build_object(
    'written', count(*) filter (where origin = 'written'),
    'ruled', count(*) filter (where origin = 'written' and label is not null),
    'stated', count(*) filter (where origin = 'written' and label),
    'planted', count(*) filter (where origin = 'planted'),
    'rows', coalesce(jsonb_agg(jsonb_build_object('label', label, 'reading', reading, 'verdicts', verdicts)) filter (where origin = 'written' and (label is not null or reading is not null)), '[]'::jsonb),
    'planted_rows', coalesce(jsonb_agg(verdicts) filter (where origin = 'planted'), '[]'::jsonb))
    into r from judge_item;
  return r || jsonb_build_object('next', nxt);
end $$;
create or replace function judge_rule(item uuid, stated boolean) returns void language plpgsql security definer set search_path = public as $$
begin
  if not is_platform_admin() then raise exception 'operators only'; end if;
  update judge_item set label = stated, label_by = auth.uid(), labelled_at = now() where id = item;
end $$;
revoke all on function judge_next() from public, anon; revoke all on function judge_rule(uuid, boolean) from public, anon;
grant execute on function judge_next() to authenticated; grant execute on function judge_rule(uuid, boolean) to authenticated;
