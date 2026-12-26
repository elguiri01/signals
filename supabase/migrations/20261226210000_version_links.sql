-- 20261226210000_version_links.sql -- the version pairs carry each document's web address, so a reviewer can open both.
drop function version_pairs(uuid);
create function version_pairs(p_tenant uuid)
returns table (id uuid, why text, similarity numeric, older_id uuid, older_title text, older_type text, older_date timestamptz, older_read timestamptz, older_facts bigint, older_only bigint, older_url text,
               newer_id uuid, newer_title text, newer_type text, newer_date timestamptz, newer_read timestamptz, newer_facts bigint, newer_url text)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  select v.id, v.why, v.similarity, o.id, o.title, o.doc_type, coalesce(o.source_modified_at, o.source_created_at), o.fetched_at,
         (select count(distinct s.fact_id) from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired' where s.document_id = o.id),
         (select count(*) from fact f where f.tenant_id = p_tenant and f.status in ('draft', 'accepted')
            and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id = o.id)
            and not exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id is distinct from o.id)),
         o.url,
         w.id, w.title, w.doc_type, coalesce(w.source_modified_at, w.source_created_at), w.fetched_at,
         (select count(distinct s.fact_id) from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired' where s.document_id = w.id),
         w.url
  from document_version v join document o on o.id = v.older_id join document w on w.id = v.newer_id
  where v.tenant_id = p_tenant and v.status = 'open' and o.gone_at is null and w.gone_at is null
  order by v.similarity desc nulls last, o.title;
end $$;
revoke execute on function version_pairs(uuid) from public, anon;
grant  execute on function version_pairs(uuid) to authenticated;
