-- 20261227090000_external_conflicts.sql -- Reading the outside sites a company follows, and where they disagree with it.
-- tools/external.py reads the pages and proposes the differences. A person decides each one: the outside site is
-- wrong (the company or its agency asks the site to correct it), the company's own fact is wrong, or it is no real difference.

alter table external_page
  add column body         text,
  add column fetched_at   timestamptz,
  add column read_problem text not null default '',
  add column compared_at  timestamptz;

create table external_conflict (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null references tenant (id) on delete cascade,
  page_id         uuid not null references external_page (id) on delete cascade,
  fact_id         uuid not null references fact (id) on delete cascade,
  their_statement text not null check (length(their_statement) between 1 and 600),
  their_quote     text not null check (length(their_quote) between 1 and 900),      -- word for word from the page
  note            text not null default '',
  -- open.   theirs_wrong: the outside site should be corrected.   ours_wrong: our fact should be.   not_conflict.
  status          text not null default 'open' check (status in ('open', 'theirs_wrong', 'ours_wrong', 'not_conflict')),
  on_word_of      text not null default '',
  decided_by      uuid,
  decided_at      timestamptz,
  created_at      timestamptz not null default now(),
  unique (page_id, fact_id)
);
create index external_conflict_open on external_conflict (tenant_id, status);
alter table external_conflict enable row level security;
create policy external_conflict_read on external_conflict for select using (tenant_id in (select my_tenants()));

create function external_conflicts(p_tenant uuid, p_status text default 'open')
returns table (id uuid, status text, product text, note text, our_statement text, our_status text, our_sources text, our_quote text,
               their_domain text, their_url text, their_title text, their_statement text, their_quote text, their_read timestamptz,
               on_word_of text, decided_at timestamptz, created_at timestamptz)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  select k.id, k.status, e.name, k.note, f.statement, f.status::text,
         (select string_agg(distinct d.title, '; ') from fact_source s join document d on d.id = s.document_id where s.fact_id = f.id),
         (select s.quote from fact_source s where s.fact_id = f.id and s.quote is not null order by s.id limit 1),
         x.domain, p.url, p.title, k.their_statement, k.their_quote, p.fetched_at, k.on_word_of, k.decided_at, k.created_at
  from external_conflict k join fact f on f.id = k.fact_id left join entity e on e.id = f.entity_id
       join external_page p on p.id = k.page_id join external_source x on x.id = p.source_id
  where k.tenant_id = p_tenant and x.status = 'tracked' and f.status <> 'retired'
    and case when p_status = 'open' then k.status = 'open' else k.status <> 'open' end
  order by k.decided_at desc nulls last, e.name, k.created_at
  limit 300;
end $$;

create function decide_external_conflict(p_conflict uuid, p_choice text, p_on_word_of text default '') returns void
language plpgsql security definer set search_path = public as $$
declare k external_conflict; w text := btrim(coalesce(p_on_word_of, '')); staff boolean;
begin
  select * into k from external_conflict where id = p_conflict for update;
  if not found or auth.uid() is null or not can_review(k.tenant_id) then
    raise exception 'you are not allowed to decide this';
  end if;
  if p_choice not in ('open', 'theirs_wrong', 'ours_wrong', 'not_conflict') then
    raise exception 'unknown choice';
  end if;
  staff := exists (select 1 from member m where m.tenant_id = k.tenant_id and m.user_id = auth.uid());
  if not staff and p_choice in ('theirs_wrong', 'ours_wrong') and w = '' then
    raise exception 'say on whose word at the company you are recording this';
  end if;
  update external_conflict set status = p_choice, on_word_of = case when p_choice = 'open' or staff then '' else left(w, 300) end,
         decided_by = case when p_choice = 'open' then null else auth.uid() end, decided_at = case when p_choice = 'open' then null else now() end
  where id = k.id;
end $$;

create or replace function external_status(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare cap integer; used integer; r external_run; l external_run;
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return null;
  end if;
  select external_runs_per_month into cap from tenant where id = p_tenant;
  select count(*) into used from external_run where tenant_id = p_tenant and requested_by is not null and status <> 'failed' and requested_at >= date_trunc('month', now());
  select * into r from external_run where tenant_id = p_tenant and status in ('queued', 'running');
  select * into l from external_run where tenant_id = p_tenant and status in ('done', 'failed') order by finished_at desc nulls last limit 1;
  return jsonb_build_object(
    'running', case when r.id is null then null else jsonb_build_object('status', r.status, 'step', r.step, 'requested_at', r.requested_at) end,
    'last', case when l.id is null then null else jsonb_build_object('status', l.status, 'finished_at', l.finished_at, 'counts', l.counts, 'problems', l.problems) end,
    'allowed', cap, 'used', used, 'may_refresh', can_write(p_tenant),
    'found',   (select count(*) from external_source where tenant_id = p_tenant and status = 'found'),
    'tracked', (select count(*) from external_source where tenant_id = p_tenant and status = 'tracked'),
    'ignored', (select count(*) from external_source where tenant_id = p_tenant and status = 'ignored'),
    'pages',   (select jsonb_build_object('waiting', count(*) filter (where p.compared_at is null and p.read_problem = ''), 'read', count(*) filter (where p.fetched_at is not null),
                                          'not_read', count(*) filter (where p.read_problem <> ''), 'compared', count(*) filter (where p.compared_at is not null and p.fetched_at is not null))
                from external_page p join external_source s on s.id = p.source_id where s.tenant_id = p_tenant and s.status = 'tracked'),
    'differences', (select count(*) from external_conflict k join external_page p on p.id = k.page_id join external_source s on s.id = p.source_id where k.tenant_id = p_tenant and k.status = 'open' and s.status = 'tracked'));
end $$;

revoke execute on function external_conflicts(uuid, text), decide_external_conflict(uuid, text, text) from public, anon;
grant  execute on function external_conflicts(uuid, text), decide_external_conflict(uuid, text, text) to authenticated;
-- The page text is for the worker; the app shows the quote and links to the page. A column cannot be taken away
-- while the whole table is granted, so the table grant goes and the other columns are granted by name.
revoke select on external_page from authenticated, anon;
grant select (id, tenant_id, source_id, url, title, entity_id, found_by, links_to, first_seen, last_seen, fetched_at, read_problem, compared_at) on external_page to authenticated;
