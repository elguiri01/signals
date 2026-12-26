-- 20261226100000_sources.sql -- where a company's knowledge comes from, and how far each source has been read.
-- Adrian, 2026-12-26: Sources is the first item in the dashboard. It holds the website and how it is read (domain,
-- robots.txt, subdomains, secondary domains), connected drives, uploads and YouTube channels, and shows reading and
-- analysing progress by source type. Drives, uploads and YouTube reading are not built: a row here records the
-- wish and the settings, and `state` says honestly what happens to it.

create table source (
  id         uuid primary key default gen_random_uuid(),
  tenant_id  uuid not null references tenant (id) on delete cascade,
  kind       text not null check (kind in ('website', 'youtube', 'google_drive', 'onedrive', 'dropbox', 'upload')),
  label      text not null default '',
  -- website: {domain, respect_robots, include_subdomains, extra_domains: []}   youtube: {channel_url}
  config     jsonb not null default '{}',
  last_run_at   timestamptz,
  last_problems jsonb not null default '[]',
  created_at timestamptz not null default now(),
  check (kind <> 'website' or (config ->> 'domain') ~ '^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$'),
  check (kind <> 'youtube' or (config ->> 'channel_url') ~ '^https://(www\.)?youtube\.com/(@[A-Za-z0-9._-]+|channel/[A-Za-z0-9_-]+|c/[A-Za-z0-9._-]+|user/[A-Za-z0-9._-]+)/?$')
);
create unique index source_one_website on source (tenant_id) where kind = 'website';
create unique index source_youtube_once on source (tenant_id, (config ->> 'channel_url')) where kind = 'youtube';
alter table source enable row level security;
create policy source_read  on source for select using (tenant_id in (select my_tenants()));
create policy source_write on source for all    using (can_write(tenant_id)) with check (can_write(tenant_id));

-- When a document was last read for facts. Null means read but not analysed yet.
alter table document add column analysed_at timestamptz;
update document set analysed_at = now();      -- every document held on this date has been through extraction

-- Reading and analysing progress by source type, for the people who may see the company's documents.
-- A document's type is worked out from what it is: a web address means it came from the website.
create function source_status(p_tenant uuid) returns table (kind text, documents bigint, analysed bigint, facts bigint, last_read timestamptz)
language sql stable security invoker set search_path = public as $$
  with d as (
    select id, analysed_at, fetched_at,
           case when d.kind = 'page' then 'website_pages'
                when d.kind = 'pdf' and url is not null then 'website_documents'
                when d.kind = 'pdf' then 'supplied_documents'
                else 'notes' end as k
    from document d where tenant_id = p_tenant and gone_at is null)
  select k, count(*), count(analysed_at),
         (select count(distinct s.fact_id) from fact_source s join fact f on f.id = s.fact_id where f.status <> 'retired' and s.document_id in (select id from d d2 where d2.k = d.k)),
         max(fetched_at)
  from d group by k
$$;
revoke execute on function source_status(uuid) from public, anon;
grant  execute on function source_status(uuid) to authenticated;
