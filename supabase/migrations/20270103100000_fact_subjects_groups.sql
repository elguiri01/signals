-- The facts filter, sorted: the company, then what it sells, then the other names the reader found in documents
-- (accessories, parts, names nobody has reviewed), so the last do not bury the first.
create or replace function fact_subjects(t uuid, p_verified boolean) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then coalesce((select jsonb_agg(jsonb_build_object('id', x.id, 'name', x.name, 'n', x.n, 'grp', x.grp) order by x.grp, lower(x.name))
    from (select e.id, e.name, count(*) n,
                 case when e.kind = 'organisation' then 'a_company' when e.kind = 'product' and e.relation in ('own','supplied') and e.status = 'active' then 'b_sold' else 'c_other' end grp
          from fact f join entity e on e.id = f.entity_id
          where f.tenant_id = t and ((p_verified and f.status in ('verified','accepted')) or (not p_verified and f.status = 'draft'))
          group by e.id, e.name, e.kind, e.relation, e.status) x), '[]'::jsonb) end
$$;
