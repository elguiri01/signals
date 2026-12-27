-- COMPANY KNOWLEDGE. The fact reader is written for products: from an About page stating eleven things about a company
-- it kept between none and four. A second reader now reads the pages where a company speaks about itself
-- (tools/company.py) and files what it finds against the company, under measures of its own (co_what, co_service ...).
-- company_read remembers which version of a document that reader has seen, so a daily run costs nothing until a page changes.
create table company_read (
  tenant_id   uuid not null references tenant(id) on delete cascade,
  document_id uuid not null references document(id) on delete cascade,
  content_hash text not null,
  n_facts     integer not null default 0,
  read_at     timestamptz not null default now(),
  primary key (document_id)
);
alter table company_read enable row level security;
create policy company_read_read on company_read for select using (tenant_id in (select my_tenants()));
revoke all on company_read from anon, authenticated;
grant select on company_read to authenticated;

-- CONFIRM A WHOLE DOCUMENT. Hundreds of facts wait for a person one at a time. Someone who knows a document is right
-- can now say so once. Left out, and said so: a fact in an open contradiction, and a fact our own check found a problem with.
create function unverified_by_document(p_tenant uuid) returns table (document_id uuid, title text, kind text, url text, waiting bigint, held_back bigint)
language sql stable security definer set search_path = public as $$
  select d.id, d.title, d.kind::text, d.url,
         count(distinct f.id) filter (where coalesce(f.check_result, 'ok') in ('ok', 'relabelled', 'unclear')),
         count(distinct f.id) filter (where coalesce(f.check_result, 'ok') not in ('ok', 'relabelled', 'unclear'))
    from fact f join fact_source s on s.fact_id = f.id join document d on d.id = s.document_id
   where f.tenant_id = p_tenant and p_tenant in (select my_tenants()) and f.status = 'draft' and d.gone_at is null
   group by d.id, d.title, d.kind, d.url order by 5 desc, d.title limit 200
$$;

create function confirm_document(p_document uuid, p_on_word_of text default '') returns jsonb
language plpgsql security definer set search_path = public as $$
declare d document; u uuid := auth.uid(); role text; w text := btrim(coalesce(p_on_word_of, '')); r record; res text; n_ok integer := 0; n_part integer := 0; n_held integer := 0;
begin
  select * into d from document where id = p_document;
  if not found then raise exception 'that document does not exist'; end if;
  role := may_act(d.tenant_id, u, 'verify');
  if u is null or role is null then raise exception 'you are not allowed to confirm facts for this company'; end if;
  if role = 'agency' and w = '' then raise exception 'say on whose word you are confirming this'; end if;
  select count(distinct f.id) into n_held from fact f join fact_source s on s.fact_id = f.id
   where s.document_id = d.id and f.tenant_id = d.tenant_id and f.status = 'draft' and coalesce(f.check_result, 'ok') not in ('ok', 'relabelled', 'unclear');
  for r in select distinct f.id from fact f join fact_source s on s.fact_id = f.id
            where s.document_id = d.id and f.tenant_id = d.tenant_id and f.status = 'draft'
              and coalesce(f.check_result, 'ok') in ('ok', 'relabelled', 'unclear')
              and not exists (select 1 from fact_conflict k where k.tenant_id = d.tenant_id and k.resolved_at is null and f.id in (k.fact_a, k.fact_b))
              and not exists (select 1 from fact_confirmation fc where fc.fact_id = f.id and fc.user_id = u) loop
    res := confirm_fact(r.id, w);
    if res = 'verified' then n_ok := n_ok + 1; else n_part := n_part + 1; end if;
  end loop;
  return jsonb_build_object('verified', n_ok, 'need_another_person', n_part, 'held_back', n_held);
end $$;
revoke all on function unverified_by_document(uuid), confirm_document(uuid, text) from public, anon;
grant execute on function unverified_by_document(uuid), confirm_document(uuid, text) to authenticated;
