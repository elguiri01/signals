-- THE WATCH. Things that have quietly stopped: a document nobody read, an upload stuck part-way, a website not looked
-- at for weeks, a schedule that did not run. tools/watch.py looks every hour, keeps one row per thing found, tells the
-- operator once when it first appears, and clears the row when the thing is put right. Shown on the System page.
create table watch_item (
  id         bigint generated always as identity primary key,
  tenant_id  uuid references tenant(id) on delete cascade,
  key        text not null,
  title      text not null,
  detail     text not null default '',
  first_seen timestamptz not null default now(),
  last_seen  timestamptz not null default now(),
  alerted_at timestamptz,
  cleared_at timestamptz
);
create unique index watch_item_open on watch_item (coalesce(tenant_id::text, ''), key) where cleared_at is null;
alter table watch_item enable row level security;
revoke all on watch_item from anon, authenticated;

-- THE RE-SCAN. A company's website is read again on a schedule (tools/rescan.py). What each scan found is kept on the
-- source; a page that has changed is marked, read again, and the facts it no longer states go back to a person.
alter table source add column last_result jsonb not null default '{}';
alter table document add column changed_at timestamptz, add column missing_scans integer not null default 0;

create function system_watch() returns jsonb language sql stable security definer set search_path = public as $$
  select case when is_platform_admin() then jsonb_build_object(
    'open', (select coalesce(jsonb_agg(jsonb_build_object('id', w.id, 'company', coalesce(t.name, 'The whole system'), 'title', w.title, 'detail', w.detail, 'since', w.first_seen, 'seen', w.last_seen) order by w.first_seen), '[]')
               from watch_item w left join tenant t on t.id = w.tenant_id where w.cleared_at is null),
    'cleared', (select coalesce(jsonb_agg(x), '[]') from (select jsonb_build_object('company', coalesce(t.name, 'The whole system'), 'title', w.title, 'since', w.first_seen, 'cleared', w.cleared_at) x
               from watch_item w left join tenant t on t.id = w.tenant_id where w.cleared_at > now() - interval '14 days' order by w.cleared_at desc limit 30) s),
    'last_look', (select max(finished_at) from job where kind = 'system.watch' and state = 'done'),
    'sites', (select coalesce(jsonb_agg(jsonb_build_object('company', t.name, 'domain', s.config->>'domain', 'last_scan', s.last_run_at, 'result', s.last_result, 'problems', s.last_problems) order by t.name), '[]')
               from source s join tenant t on t.id = s.tenant_id where s.kind = 'website'))
  end
$$;
revoke all on function system_watch() from public, anon;
grant execute on function system_watch() to authenticated;
