-- 20261226140000_source_status_fast.sql -- source_status took 12.7 s as a signed-in person, over the 8 s limit, so
-- the Sources page showed "could not be loaded". Row-level checks ran once per fact and per source row. Now the
-- function checks once that the caller may see this company, then counts with those checks out of the way.
create or replace function source_status(p_tenant uuid) returns table (kind text, documents bigint, analysed bigint, facts bigint, last_read timestamptz)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  with d as (
    select doc.id, doc.analysed_at, doc.fetched_at,
           case when doc.kind = 'page' then 'website_pages'
                when doc.kind = 'pdf' and doc.url is not null then 'website_documents'
                when doc.kind = 'pdf' then 'supplied_documents'
                else 'notes' end as k
    from document doc where doc.tenant_id = p_tenant and doc.gone_at is null),
  f as (
    select d.k, count(distinct s.fact_id) as n
    from d join fact_source s on s.document_id = d.id and s.tenant_id = p_tenant
           join fact on fact.id = s.fact_id and fact.status <> 'retired'
    group by d.k)
  select d.k, count(*), count(d.analysed_at), coalesce(max(f.n), 0), max(d.fetched_at)
  from d left join f on f.k = d.k group by d.k;
end $$;
revoke execute on function source_status(uuid) from public, anon;
grant  execute on function source_status(uuid) to authenticated;
