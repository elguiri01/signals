-- Documents: a video transcript comes from YouTube, not from the website. Otherwise the function is as it was.
CREATE OR REPLACE FUNCTION public.document_list(p_tenant uuid, p_type text DEFAULT NULL::text, p_search text DEFAULT NULL::text, p_retired boolean DEFAULT false, p_limit integer DEFAULT 50, p_offset integer DEFAULT 0)
 RETURNS TABLE(id uuid, title text, doc_type text, origin text, url text, source_created_at timestamp with time zone, source_modified_at timestamp with time zone, read_at timestamp with time zone, analysed_at timestamp with time zone, gone_at timestamp with time zone, replaced_by_title text, facts bigint, products text[], total bigint)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  with d as (
    select doc.*, count(*) over () as total from document doc
    where doc.tenant_id = p_tenant and (doc.gone_at is not null) = p_retired and (not p_retired or doc.replaced_by is not null or doc.body <> '')
      and (p_type is null or doc.doc_type = p_type)
      and (p_search is null or doc.title ilike '%' || p_search || '%' or doc.url ilike '%' || p_search || '%')
    order by doc.title, doc.id limit least(greatest(p_limit, 1), 200) offset greatest(p_offset, 0))
  select d.id, d.title, d.doc_type,
         case when d.kind::text = 'upload' then 'Uploaded' when d.kind::text = 'video' then 'YouTube' when d.url is not null then 'Website' else 'Supplied' end,
         d.url, d.source_created_at, d.source_modified_at, d.fetched_at, d.analysed_at, d.gone_at,
         (select r.title from document r where r.id = d.replaced_by),
         (select count(distinct s.fact_id) from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired' where s.document_id = d.id),
         (select array_agg(x.name order by x.n desc) from (
            select e.name, count(*) as n from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired'
              join entity e on e.id = f.entity_id and e.kind = 'product'
            where s.document_id = d.id group by e.name order by count(*) desc limit 4) x),
         d.total
  from d order by d.title, d.id;
end $function$;
