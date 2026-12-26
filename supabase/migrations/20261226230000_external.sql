-- 20261226230000_external.sql -- External sources: other websites that describe a company's products.
-- Found three ways by tools/external.py (cited in AI answers, linking to the company's pages, ranking for a product
-- name) and a fourth by hand. They are kept apart from the company's own documents and are never its facts.

alter table tenant add column external_runs_per_month integer not null default 2 check (external_runs_per_month between 0 and 100);   -- set by the plan

create table external_source (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant (id) on delete cascade,
  domain       text not null check (domain ~ '^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?\.[a-z]{2,24}$'),
  -- found: waiting for someone to look.   tracked: we follow it.   ignored: not relevant.
  status       text not null default 'found' check (status in ('found', 'tracked', 'ignored')),
  by_hand      boolean not null default false,
  ai_citations integer not null default 0,      -- times an AI answer cited it, last run
  links        integer not null default 0,      -- its pages that link to the company's site
  search_hits  integer not null default 0,      -- product searches it ranked for, last run
  added_by     uuid,
  decided_by   uuid,
  first_seen   timestamptz not null default now(),
  last_seen    timestamptz not null default now(),
  unique (tenant_id, domain)
);
create table external_page (
  id         uuid primary key default gen_random_uuid(),
  tenant_id  uuid not null references tenant (id) on delete cascade,
  source_id  uuid not null references external_source (id) on delete cascade,
  url        text not null check (url ~ '^https?://' and length(url) <= 2000),
  title      text not null default '',
  entity_id  uuid references entity (id) on delete set null,      -- the product it is about, where we can tell
  found_by   text[] not null default '{}',                        -- ai, link, search, hand
  links_to   text,                                                -- the company page it links to
  first_seen timestamptz not null default now(),
  last_seen  timestamptz not null default now(),
  unique (tenant_id, url)
);
create index external_page_source on external_page (source_id);
create table external_run (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid not null references tenant (id) on delete cascade,
  status       text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  step         text not null default '',                           -- what it is doing now, in plain words
  requested_by uuid,                                               -- null: started by us, not counted against the plan
  requested_at timestamptz not null default now(),
  started_at   timestamptz,
  finished_at  timestamptz,
  counts       jsonb not null default '{}',
  spent_usd    numeric not null default 0,
  problems     jsonb not null default '[]'
);
create unique index external_run_one on external_run (tenant_id) where status in ('queued', 'running');
alter table external_source enable row level security;
alter table external_page   enable row level security;
alter table external_run    enable row level security;
create policy external_source_read on external_source for select using (tenant_id in (select my_tenants()));
create policy external_page_read   on external_page   for select using (tenant_id in (select my_tenants()));
create policy external_run_read    on external_run    for select using (tenant_id in (select my_tenants()));

-- The top of the screen: is a search running, when was the last, how many refreshes are left this month.
create function external_status(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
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
    'ignored', (select count(*) from external_source where tenant_id = p_tenant and status = 'ignored'));
end $$;

create function request_external_refresh(p_tenant uuid) returns uuid language plpgsql security definer set search_path = public as $$
declare cap integer; used integer; rid uuid;
begin
  if auth.uid() is null or not can_write(p_tenant) then
    raise exception 'only the company''s admin or its agency can start a new search';
  end if;
  perform 1 from tenant where id = p_tenant for update;
  if exists (select 1 from external_run where tenant_id = p_tenant and status in ('queued', 'running')) then
    raise exception 'a search is already under way';
  end if;
  select external_runs_per_month into cap from tenant where id = p_tenant;
  select count(*) into used from external_run where tenant_id = p_tenant and requested_by is not null and status <> 'failed' and requested_at >= date_trunc('month', now());
  if used >= cap then
    raise exception 'this month''s refreshes are used up (% of %)', used, cap;
  end if;
  insert into external_run (tenant_id, requested_by) values (p_tenant, auth.uid()) returning id into rid;
  return rid;
end $$;

create function external_list(p_tenant uuid, p_status text default 'found')
returns table (id uuid, domain text, status text, by_hand boolean, ai_citations integer, links integer, search_hits integer, first_seen timestamptz, last_seen timestamptz, pages bigint, products text[], sample jsonb)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  select s.id, s.domain, s.status, s.by_hand, s.ai_citations, s.links, s.search_hits, s.first_seen, s.last_seen,
         (select count(*) from external_page p where p.source_id = s.id),
         (select coalesce(array_agg(x.name), '{}') from (select e.name from external_page p join entity e on e.id = p.entity_id where p.source_id = s.id group by e.name order by count(*) desc, e.name limit 6) x),
         (select coalesce(jsonb_agg(jsonb_build_object('url', y.url, 'title', y.title, 'found_by', y.found_by, 'product', y.name)), '[]')
            from (select p.url, p.title, p.found_by, e.name from external_page p left join entity e on e.id = p.entity_id where p.source_id = s.id
                  order by ('ai' = any (p.found_by)) desc, (p.entity_id is not null) desc, p.url limit 8) y)
  from external_source s
  where s.tenant_id = p_tenant and s.status = p_status
  order by s.ai_citations desc, (s.search_hits + s.links) desc, s.domain
  limit 300;
end $$;

create function set_external_source(p_source uuid, p_status text) returns void language plpgsql security definer set search_path = public as $$
declare s external_source;
begin
  select * into s from external_source where id = p_source for update;
  if not found or auth.uid() is null or not can_write(s.tenant_id) then
    raise exception 'only the company''s admin or its agency can decide on an outside source';
  end if;
  if p_status not in ('found', 'tracked', 'ignored') then
    raise exception 'unknown choice';
  end if;
  update external_source set status = p_status, decided_by = auth.uid() where id = s.id;
end $$;

-- By hand: a domain, or the address of one page on it.
create function add_external_source(p_tenant uuid, p_where text) returns uuid language plpgsql security definer set search_path = public as $$
declare w text := lower(btrim(p_where)); host text; sid uuid; own text;
begin
  if auth.uid() is null or not can_write(p_tenant) then
    raise exception 'only the company''s admin or its agency can add an outside source';
  end if;
  host := regexp_replace(regexp_replace(regexp_replace(w, '^https?://', ''), '[/?#].*$', ''), '^www\.', '');
  if host !~ '^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?\.[a-z]{2,24}$' then
    raise exception 'that does not look like a website address';
  end if;
  select lower(regexp_replace(coalesce(config->>'domain', ''), '^www\.', '')) into own from source where tenant_id = p_tenant and kind = 'website' limit 1;
  if own is not null and own <> '' and (host = own or host like '%.' || own) then
    raise exception 'that is the company''s own website, which is set up under Sources';
  end if;
  insert into external_source (tenant_id, domain, status, by_hand, added_by, decided_by) values (p_tenant, host, 'tracked', true, auth.uid(), auth.uid())
    on conflict (tenant_id, domain) do update set status = 'tracked', by_hand = true, decided_by = auth.uid() returning id into sid;
  if w ~ '^https?://[^/]+/.+' then
    insert into external_page (tenant_id, source_id, url, found_by) values (p_tenant, sid, btrim(p_where), '{hand}') on conflict (tenant_id, url) do nothing;
  end if;
  return sid;
end $$;

revoke execute on function external_status(uuid), request_external_refresh(uuid), external_list(uuid, text), set_external_source(uuid, text), add_external_source(uuid, text) from public, anon;
grant  execute on function external_status(uuid), request_external_refresh(uuid), external_list(uuid, text), set_external_source(uuid, text), add_external_source(uuid, text) to authenticated;
