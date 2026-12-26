-- 20261226160000_uploads.sql -- documents a company sends us directly, and the rules for ones we should not touch.
--
-- The path: the browser puts the file in a private storage bucket and records an `upload` row. A worker on our
-- own machine (tools/uploads.py) fetches it, reads its text in an isolated process, and screens the name and the
-- text BEFORE anything goes to a language model. A file that trips the screen is HELD: its text is discarded, and
-- only its name and the reason are kept. The company's admin decides: read it after all, or never. The agency can
-- see the list but cannot release a held file. Removing an upload removes its text and retires the facts that
-- rest only on it. Facts drawn only from uploads are marked internal until a person at the company says otherwise.

alter table fact add column internal boolean not null default false;   -- not for publication: drawn only from private documents

create table upload (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant (id) on delete cascade,
  name         text not null check (length(name) between 1 and 200),
  storage_path text not null unique,
  bytes        bigint not null check (bytes between 1 and 41943040),
  -- received: waiting to be read.   held: tripped the screen, waiting for the admin.   released: admin said read it.
  -- read: text held, waiting for analysis.   analysed: facts drawn.   failed: could not be read.   removed.
  status       text not null default 'received' check (status in ('received', 'held', 'released', 'read', 'analysed', 'failed', 'removed')),
  reason       text not null default '',
  document_id  uuid,
  uploaded_by  uuid default auth.uid(),
  decided_by   uuid,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  check (storage_path like tenant_id::text || '/' || id::text || '/%'),
  unique (tenant_id, id)
);
create index upload_todo on upload (status) where status in ('received', 'released', 'removed', 'read');
alter table upload enable row level security;
create policy upload_read on upload for select using (tenant_id in (select my_tenants()));
create policy upload_add  on upload for insert with check (can_write(tenant_id) and status = 'received' and uploaded_by = auth.uid() and document_id is null and reason = '');
-- No update or delete policy: an upload changes only through the two functions below and the worker.

alter table document add column upload_id uuid references upload (id) on delete set null;

-- The admin's decision on a held file. Company admins only: not the agency, not an ordinary user.
create function decide_upload(p_upload uuid, p_read boolean) returns void language plpgsql security definer set search_path = public as $$
declare u upload;
begin
  select * into u from upload where id = p_upload for update;
  if not found or not exists (select 1 from member m where m.tenant_id = u.tenant_id and m.user_id = auth.uid() and m.is_admin) then
    raise exception 'only an admin at the company can decide on a held file';
  end if;
  if u.status <> 'held' then
    raise exception 'that file is not waiting for a decision';
  end if;
  update upload set status = case when p_read then 'released' else 'removed' end, decided_by = auth.uid(), updated_at = now() where id = u.id;
end $$;
revoke execute on function decide_upload(uuid, boolean) from public, anon;
grant  execute on function decide_upload(uuid, boolean) to authenticated;

-- Remove an upload: its text goes, and every unconfirmed fact that rests only on it is retired.
-- A fact a person confirmed is left standing; it is theirs.
create function remove_upload(p_upload uuid) returns integer language plpgsql security definer set search_path = public as $$
declare u upload; n integer := 0;
begin
  select * into u from upload where id = p_upload for update;
  if not found or (auth.uid() is not null and not can_write(u.tenant_id)) then
    raise exception 'you are not allowed to remove this file';
  end if;
  if u.status = 'removed' then
    return 0;
  end if;
  if u.document_id is not null then
    update fact f set status = 'retired' where f.tenant_id = u.tenant_id and f.status in ('draft', 'accepted')
      and exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id = u.document_id)
      and not exists (select 1 from fact_source s where s.fact_id = f.id and s.document_id is distinct from u.document_id);
    get diagnostics n = row_count;
    update document set gone_at = now(), body = '' where id = u.document_id;
  end if;
  update upload set status = 'removed', decided_by = coalesce(auth.uid(), decided_by), updated_at = now() where id = u.id;
  return n;
end $$;
revoke execute on function remove_upload(uuid) from public, anon;
grant  execute on function remove_upload(uuid) to authenticated;

-- The private bucket. Nobody reads from it in the browser; only the worker does, with the service key.
insert into storage.buckets (id, name, public, file_size_limit) values ('uploads', 'uploads', false, 41943040) on conflict (id) do nothing;
create policy uploads_put on storage.objects for insert to authenticated
  with check (bucket_id = 'uploads' and (storage.foldername(name))[1] ~ '^[0-9a-f-]{36}$' and can_write(((storage.foldername(name))[1])::uuid));

-- A specification resting on an uploaded document rests on a document, not on the website alone.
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
                        (select 1 from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id and d.kind in ('pdf', 'upload'))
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


-- Uploads are their own source type on the Sources page.
create or replace function source_status(p_tenant uuid) returns table (kind text, documents bigint, analysed bigint, facts bigint, last_read timestamptz)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  with d as (
    select doc.id, doc.analysed_at, doc.fetched_at,
           case when doc.kind = 'upload' then 'uploads'
                when doc.kind = 'page' then 'website_pages'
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
