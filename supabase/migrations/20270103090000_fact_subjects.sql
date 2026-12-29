-- The filter on the facts tabs listed every entity of every kind (sizes, colours, parts, unreviewed names), most of
-- which have no fact. It now lists only what has facts on that tab, with how many.
create or replace function fact_subjects(t uuid, p_verified boolean) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then coalesce((select jsonb_agg(jsonb_build_object('id', x.id, 'name', x.name, 'n', x.n) order by (x.kind <> 'organisation'), lower(x.name))
    from (select e.id, e.name, e.kind::text kind, count(*) n from fact f join entity e on e.id = f.entity_id
          where f.tenant_id = t and ((p_verified and f.status in ('verified','accepted')) or (not p_verified and f.status = 'draft'))
          group by e.id, e.name, e.kind) x), '[]'::jsonb) end
$$;
revoke all on function fact_subjects(uuid, boolean) from public, anon;
grant execute on function fact_subjects(uuid, boolean) to authenticated;
