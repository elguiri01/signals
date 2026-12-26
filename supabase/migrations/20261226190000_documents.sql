-- 20261226190000_documents.sql -- document management under Sources (Adrian, 2026-12-26).
-- A list of every document in the knowledge base with its type, the dates the document itself carries where
-- known, the date we read it, and the products it is about. And a list of pairs where we look to be holding
-- an older and a newer version of the same document, so a reviewer can retire the old one.

alter table document
  add column doc_type text,                     -- web page, PDF, Word document, text file, video transcript, call notes, review notes
  add column source_created_at  timestamptz,    -- from the document's own metadata, where it has any
  add column source_modified_at timestamptz,    -- from its metadata, or the website's sitemap for a page
  add column replaced_by uuid references document (id) on delete set null;

update document set doc_type = case
  when kind = 'page' then 'Web page'
  when kind = 'pdf'  then 'PDF'
  when kind = 'note' and title ilike '%call%' then 'Call notes'
  when kind = 'note' then 'Review notes'
  else 'PDF' end;

-- A pair that looks like two versions of one document. Written by tools/versions.py; decided by a reviewer.
create table document_version (
  id         uuid primary key default gen_random_uuid(),
  tenant_id  uuid not null references tenant (id) on delete cascade,
  older_id   uuid not null references document (id) on delete cascade,
  newer_id   uuid not null references document (id) on delete cascade,
  why        text not null,                     -- what made us think so, in words a reviewer can check
  similarity numeric,                           -- share of the older text also found in the newer, 0 to 1
  status     text not null default 'open' check (status in ('open', 'retired', 'different')),
  decided_by uuid, decided_at timestamptz, on_word_of text not null default '',
  created_at timestamptz not null default now(),
  unique (older_id, newer_id), check (older_id <> newer_id)
);
alter table document_version enable row level security;
create policy document_version_read on document_version for select using (tenant_id in (select my_tenants()));
-- No write policy: decided only through decide_version().

-- Who may review documents: a company admin, a member allowed to verify, or the agency where the company allows it.
create function can_review(t uuid) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from member m where m.tenant_id = t and m.user_id = auth.uid() and (m.is_admin or m.can_verify))
      or (is_agency_person(t, auth.uid()) and (select agency_may_confirm from tenant where id = t))
$$;

-- Retire the older document, or say the two are different documents.
-- Retiring keeps the old text (so it can be brought back) but takes it out of the knowledge base, and retires
-- every unconfirmed fact that rests only on it. A fact a person confirmed is left standing.
create function decide_version(p_pair uuid, p_retire boolean) returns integer language plpgsql security definer set search_path = public as $$
declare v document_version; n integer := 0;
begin
  select * into v from document_version where id = p_pair for update;
  if not found or not can_review(v.tenant_id) then
    raise exception 'you are not allowed to review documents for this company';
  end if;
  if v.status <> 'open' then
    raise exception 'that pair has already been decided';
  end if;
  if p_retire then
    update fact f set status = 'retired' where f.tenant_id = v.tenant_id and f.status in ('draft', 'accepted')
      and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id = v.older_id)
      and not exists (select 1 from fact_source s left join document d on d.id = s.document_id
                      where s.fact_id = f.id and s.document_id is distinct from v.older_id and (s.document_id is null or d.gone_at is null));
    get diagnostics n = row_count;
    update document set gone_at = now(), replaced_by = v.newer_id where id = v.older_id;
    update document_version set status = 'different', decided_by = auth.uid(), decided_at = now()
      where status = 'open' and id <> v.id and (older_id = v.older_id or newer_id = v.older_id);     -- other open pairs naming the retired one fall away
  end if;
  update document_version set status = case when p_retire then 'retired' else 'different' end, decided_by = auth.uid(), decided_at = now() where id = v.id;
  return n;
end $$;
revoke execute on function decide_version(uuid, boolean) from public, anon;
grant  execute on function decide_version(uuid, boolean) to authenticated;

-- Bring a retired document back. Its retired facts are not revived automatically: the next analysis run re-reads it.
create function restore_document(p_doc uuid) returns void language plpgsql security definer set search_path = public as $$
declare d document;
begin
  select * into d from document where id = p_doc for update;
  if not found or not can_review(d.tenant_id) then
    raise exception 'you are not allowed to review documents for this company';
  end if;
  if d.gone_at is null or d.body = '' then
    raise exception 'that document cannot be brought back';
  end if;
  update document set gone_at = null, replaced_by = null, analysed_at = null where id = d.id;
  update document_version set status = 'open', decided_by = null, decided_at = null where older_id = d.id and status = 'retired';
end $$;
revoke execute on function restore_document(uuid) from public, anon;
grant  execute on function restore_document(uuid) to authenticated;

-- The document list. One membership check, then plain counting (row-level checks per fact are too slow).
create function document_list(p_tenant uuid, p_type text default null, p_search text default null, p_retired boolean default false,
                              p_limit integer default 50, p_offset integer default 0)
returns table (id uuid, title text, doc_type text, origin text, url text, source_created_at timestamptz, source_modified_at timestamptz,
               read_at timestamptz, analysed_at timestamptz, gone_at timestamptz, replaced_by_title text, facts bigint, products text[], total bigint)
language plpgsql stable security definer set search_path = public as $$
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
         case when d.kind = 'upload' then 'Uploaded' when d.url is not null then 'Website' else 'Supplied' end,
         d.url, d.source_created_at, d.source_modified_at, d.fetched_at, d.analysed_at, d.gone_at,
         (select r.title from document r where r.id = d.replaced_by),
         (select count(distinct s.fact_id) from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired' where s.document_id = d.id),
         (select array_agg(x.name order by x.n desc) from (
            select e.name, count(*) as n from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired'
              join entity e on e.id = f.entity_id and e.kind = 'product'
            where s.document_id = d.id group by e.name order by count(*) desc limit 4) x),
         d.total
  from d order by d.title, d.id;
end $$;
revoke execute on function document_list(uuid, text, text, boolean, integer, integer) from public, anon;
grant  execute on function document_list(uuid, text, text, boolean, integer, integer) to authenticated;

-- The open pairs, with what a reviewer needs to judge them.
create function version_pairs(p_tenant uuid)
returns table (id uuid, why text, similarity numeric, older_id uuid, older_title text, older_type text, older_date timestamptz, older_read timestamptz, older_facts bigint, older_only bigint,
               newer_id uuid, newer_title text, newer_type text, newer_date timestamptz, newer_read timestamptz, newer_facts bigint)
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
         w.id, w.title, w.doc_type, coalesce(w.source_modified_at, w.source_created_at), w.fetched_at,
         (select count(distinct s.fact_id) from fact_source s join fact f on f.id = s.fact_id and f.status <> 'retired' where s.document_id = w.id)
  from document_version v join document o on o.id = v.older_id join document w on w.id = v.newer_id
  where v.tenant_id = p_tenant and v.status = 'open' and o.gone_at is null and w.gone_at is null
  order by v.similarity desc nulls last, o.title;
end $$;
revoke execute on function version_pairs(uuid) from public, anon;
grant  execute on function version_pairs(uuid) to authenticated;

-- A document arriving without a type gets the obvious one for its kind; loaders that know better set it.
create function document_default_type() returns trigger language plpgsql as $$
begin
  if new.doc_type is null then
    new.doc_type := case when new.kind = 'page' then 'Web page' when new.kind = 'note' then 'Notes' else 'PDF' end;
  end if;
  return new;
end $$;
create trigger document_default_type before insert on document for each row execute function document_default_type();
