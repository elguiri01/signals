-- Two foundations in one change, because the second runs on the first.
--
-- 1. A JOB QUEUE. Until now work was started by cron lines and shell scripts: a step that failed printed a line in a
--    log nobody read, spend was written once at the end of a run (so a run that died lost its record), and a search
--    provider's task ids lived only in memory (so a crash after paying lost the results). Here every piece of work is
--    a row with a state, attempts and an error; every paid call is a row in spend the moment it returns; and every
--    task handed to a provider is a row before we wait for it. tools/jobs.py is the worker.
--
-- 2. THE FORUM TRACKER'S OWN TABLES. It lived in a folder per client with a file database, three hand-edited settings
--    files and a copy step into this database. Everything it knows now lives here, per company: every conversation it
--    has found (not only the listed ones), every search and what it found, the sources register, the settings, the
--    alerts, the posting rules of each forum, and what was learned from a person's marks. tools/forum.py runs it.

-- ------------------------------------------------------------------ jobs

create table job (
  id           bigint generated always as identity primary key,
  tenant_id    uuid references tenant (id) on delete cascade,
  kind         text not null,
  args         jsonb not null default '{}',
  state        text not null default 'queued' check (state in ('queued', 'running', 'done', 'failed', 'cancelled')),
  chain        uuid,                                   -- jobs sharing a chain run one at a time, in the order queued
  attempts     integer not null default 0,
  max_attempts integer not null default 3,
  run_after    timestamptz not null default now(),
  started_at   timestamptz,
  heartbeat_at timestamptz,                            -- a running job that stops beating is taken to have died
  finished_at  timestamptz,
  n            integer,
  summary      text not null default '',
  error        text not null default '',
  problems     jsonb not null default '[]',
  schedule_id  bigint,
  requested_by uuid,
  created_at   timestamptz not null default now()
);
create index job_claim on job (run_after) where state = 'queued';
create index job_recent on job (tenant_id, created_at desc);
create index job_chain on job (chain) where state in ('queued', 'running');

create table job_schedule (
  id          bigint generated always as identity primary key,
  tenant_id   uuid not null references tenant (id) on delete cascade,
  name        text not null,
  steps       jsonb not null,                          -- [{"kind": ..., "args": {...}}], queued as one chain
  at_hours    integer[] not null,                      -- hours of the day, UTC
  weekday     integer check (weekday between 0 and 6), -- 0 Sunday; null means every day
  enabled     boolean not null default true,
  note        text not null default '',
  last_queued timestamptz,
  unique (tenant_id, name)
);

-- One row per paid call, written when the call returns. job_run stays as the older tools' end-of-run record; the two
-- never hold the same money, and cost_line reads both.
create table spend (
  id        bigint generated always as identity primary key,
  tenant_id uuid references tenant (id) on delete set null,
  job_id    bigint references job (id) on delete set null,
  step      text not null,
  provider  text not null,
  what      text not null default '',
  units     integer not null default 1,
  usd       numeric(10, 5) not null,
  at        timestamptz not null default now()
);
create index spend_tenant on spend (tenant_id, at);

create view cost_line with (security_invoker = true) as
  select tenant_id, step, spent_usd::numeric(10, 5) as usd, ran_at as at, 'run'::text as recorded from job_run where spent_usd <> 0
  union all
  select tenant_id, step, usd, at, 'call' from spend;

-- A task handed to an outside provider that answers later. The row is written, and committed, before we wait.
create table provider_task (
  id           bigint generated always as identity primary key,
  tenant_id    uuid not null references tenant (id) on delete cascade,
  job_id       bigint references job (id) on delete set null,
  provider     text not null,
  task_id      text not null,
  purpose      text not null,
  tag          text not null,
  meta         jsonb not null default '{}',
  state        text not null default 'posted' check (state in ('posted', 'collected', 'empty', 'failed')),
  cost         numeric(10, 5),
  error        text not null default '',
  posted_at    timestamptz not null default now(),
  collected_at timestamptz,
  unique (provider, task_id)
);
create index provider_task_open on provider_task (tenant_id, purpose) where state = 'posted';

alter table job enable row level security;
alter table job_schedule enable row level security;
alter table spend enable row level security;
alter table provider_task enable row level security;
create policy job_read on job for select using (tenant_id in (select my_tenants()));
create policy job_schedule_read on job_schedule for select using (tenant_id in (select my_tenants()));
create policy spend_read on spend for select using (tenant_id in (select my_tenants()));
grant select on job, job_schedule, spend, cost_line to authenticated;

-- What the people who run VeroContext see on the System page: what failed, what is waiting, what it cost.
create or replace function system_status() returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare out jsonb;
begin
  if not is_platform_admin() then
    raise exception 'only the people who run VeroContext can see this';
  end if;
  select jsonb_build_object(
    'counts', (select jsonb_build_object(
                 'queued', count(*) filter (where state = 'queued'),
                 'running', count(*) filter (where state = 'running'),
                 'failed_7d', count(*) filter (where state = 'failed' and finished_at > now() - interval '7 days'),
                 'done_24h', count(*) filter (where state = 'done' and finished_at > now() - interval '24 hours')) from job),
    'failed', (select coalesce(jsonb_agg(x order by x.finished_at desc), '[]') from (
                 select j.id, t.name as company, j.kind, j.attempts, j.error, j.finished_at from job j left join tenant t on t.id = j.tenant_id
                  where j.state = 'failed' and j.finished_at > now() - interval '7 days' order by j.finished_at desc limit 40) x),
    'recent', (select coalesce(jsonb_agg(x order by x.id desc), '[]') from (
                 select j.id, t.name as company, j.kind, j.state, j.attempts, j.n, j.summary, j.error, j.problems, j.created_at, j.started_at, j.finished_at, j.run_after,
                        (select coalesce(sum(s.usd), 0) from spend s where s.job_id = j.id) as usd
                   from job j left join tenant t on t.id = j.tenant_id order by j.id desc limit 60) x),
    'schedules', (select coalesce(jsonb_agg(x order by x.company, x.name), '[]') from (
                 select s.id, t.name as company, s.name, s.at_hours, s.weekday, s.enabled, s.note, s.last_queued, jsonb_array_length(s.steps) as steps
                   from job_schedule s join tenant t on t.id = s.tenant_id) x),
    'cost_by_day', (select coalesce(jsonb_agg(x order by x.day desc), '[]') from (
                 select (at at time zone 'utc')::date as day, round(sum(usd), 2) as usd from cost_line where at > now() - interval '14 days' group by 1) x),
    'cost_by_step', (select coalesce(jsonb_agg(x order by x.usd desc), '[]') from (
                 select t.name as company, c.step, round(sum(c.usd), 2) as usd, count(*) as lines from cost_line c left join tenant t on t.id = c.tenant_id
                  where c.at >= date_trunc('month', now()) group by 1, 2 having sum(c.usd) >= 0.005) x),
    'month_usd', (select coalesce(round(sum(usd), 2), 0) from cost_line where at >= date_trunc('month', now())),
    'waiting_on_provider', (select count(*) from provider_task where state = 'posted'),
    'oldest_waiting', (select min(posted_at) from provider_task where state = 'posted'),
    'unread_documents', (select count(*) from document where analysed_at is null and coalesce(body, '') <> '' and gone_at is null and replaced_by is null and fetched_at < now() - interval '1 day')
  ) into out;
  return out;
end $$;
grant execute on function system_status() to authenticated;

-- Queue a schedule's steps now, or try a failed job again. Platform admins only.
create or replace function system_run(p_schedule bigint default null, p_retry_job bigint default null) returns integer
language plpgsql security definer set search_path = public as $$
declare s job_schedule; ch uuid := gen_random_uuid(); st jsonb; k integer := 0;
begin
  if not is_platform_admin() then
    raise exception 'only the people who run VeroContext can do this';
  end if;
  if p_retry_job is not null then
    update job set state = 'queued', attempts = 0, run_after = now(), error = '', finished_at = null where id = p_retry_job and state in ('failed', 'cancelled');
    get diagnostics k = row_count;
    return k;
  end if;
  select * into s from job_schedule where id = p_schedule;
  if not found then
    raise exception 'no such schedule';
  end if;
  if exists (select 1 from job where schedule_id = s.id and state in ('queued', 'running')) then
    raise exception 'that schedule is already queued or running';
  end if;
  for st in select * from jsonb_array_elements(s.steps) loop
    insert into job (tenant_id, kind, args, chain, schedule_id, requested_by)
      values (s.tenant_id, st->>'kind', coalesce(st->'args', '{}'), ch, s.id, auth.uid());
    k := k + 1;
  end loop;
  return k;
end $$;
grant execute on function system_run(bigint, bigint) to authenticated;

-- --------------------------------------------------------------- tracker

alter table thread alter column community_id drop not null;          -- a conversation ruled off topic never gets a place on the list
alter table thread
  add column host            text not null default '',
  add column registered      boolean not null default false,
  add column snippet         text not null default '',
  add column serp_date       date,
  add column last_seen       date,
  add column fetched         boolean not null default false,
  add column basis           text not null default '',
  add column fetch_note      text not null default '',
  add column locked          boolean,                     -- the forum says it is closed; "closed" is what the list shows: locked or gone quiet
  add column label           text,
  add column family          text,
  add column uk              text,
  add column reason          text not null default '',
  add column score           integer,
  add column score_parts     jsonb,
  add column triaged_at      timestamptz,
  add column theme           text,                        -- a pain point's slug, 'new' or 'none', as the reader gave it
  add column new_theme       text not null default '',
  add column entities        jsonb not null default '[]',
  add column extracted_at    timestamptz,
  add column screen_reason   text not null default '',
  add column screen_why      text not null default '',
  add column screen_rule     text not null default '',
  add column screen_version  integer,
  add column screen_model    text not null default '',
  add column screened_at     timestamptz,
  add column follow_comments integer,
  add column follow_checked  timestamptz,
  add column follow_changed  timestamptz,
  add column follow_notified timestamptz;
create index thread_todo on thread (tenant_id) where not fetched or label is null or extracted_at is null;
create index thread_host on thread (tenant_id, host);

-- The places we know about, and what we may do there. One row per site, where community is one row per place on a site.
create table tracker_source (
  tenant_id   uuid not null references tenant (id) on delete cascade,
  host        text not null,
  name        text not null default '',
  audience    text not null default '',
  site_search boolean not null default false,
  status      text not null default 'unread',
  fetch_rule  text not null default '',                 -- 'never ...' where a site's terms or robots say we must not read it
  meta        jsonb not null default '{}',
  primary key (tenant_id, host)
);

-- The searches we keep: the questions buyers ask, and those written from the pain points. Searches inside a named
-- forum are made at run time from tracker_source and the settings, and are not stored here.
create table search_query (
  id         bigint generated always as identity primary key,
  tenant_id  uuid not null references tenant (id) on delete cascade,
  route      text not null check (route in ('bank', 'pain')),
  q          text not null,
  meta       jsonb not null default '{}',
  active     boolean not null default true,
  created_at timestamptz not null default now(),
  unique (tenant_id, route, q)
);

create table search_run (
  tenant_id    uuid not null references tenant (id) on delete cascade,
  run_date     date not null,
  route        text not null,
  query        text not null,
  ok           boolean not null,
  n_organic    integer,
  n_community  integer,
  own_position integer,
  has_aio      boolean,
  error        text,
  primary key (tenant_id, run_date, route, query)
);

create table thread_hit (
  tenant_id uuid not null references tenant (id) on delete cascade,
  run_date  date not null,
  route     text not null,
  query     text not null,
  meta      jsonb not null default '{}',
  thread_id uuid not null references thread (id) on delete cascade,
  position  integer,
  primary key (tenant_id, run_date, route, query, thread_id)
);
create index thread_hit_thread on thread_hit (thread_id);

create table tracker_alert (
  tenant_id uuid not null references tenant (id) on delete cascade,
  key       text not null,
  rule      text not null,
  thread_id uuid references thread (id) on delete cascade,
  subject   text not null default '',
  raised    date not null default current_date,
  digest    text not null default '',
  primary key (tenant_id, key)
);
create index tracker_alert_thread on tracker_alert (thread_id);

create table tracker_digest (
  tenant_id  uuid not null references tenant (id) on delete cascade,
  tag        text not null,
  body       text not null,
  created_at timestamptz not null default now(),
  primary key (tenant_id, tag)
);

-- Settings that were tenant.json and sources.json, and the version of what has been learned from marks and rules.
create table tracker_state (
  tenant_id       uuid primary key references tenant (id) on delete cascade,
  config          jsonb not null default '{}',
  learned_version integer not null default 1,
  updated_at      timestamptz not null default now()
);

-- A forum's own rules, read once and shared by every company: they do not change with who is reading them.
create table forum_rules (
  key           text primary key,
  place         text not null,
  status        text not null default 'not_read',
  how           text not null default '',
  sources       jsonb not null default '[]',
  tried         jsonb,
  read_on       date,
  text_hash     text,
  raw           text,
  summary       jsonb,
  summary_of    text,
  summarised_on date,
  override      jsonb
);

alter table mark add column reviewed_on date;
alter table relevance_rule
  add column from_threads uuid[] not null default '{}',
  add column would_remove_commented integer not null default 0;

alter table tracker_source enable row level security;
alter table search_query enable row level security;
alter table search_run enable row level security;
alter table thread_hit enable row level security;
alter table tracker_alert enable row level security;
alter table tracker_digest enable row level security;
alter table tracker_state enable row level security;
alter table forum_rules enable row level security;
create policy tracker_source_read on tracker_source for select using (tenant_id in (select my_tenants()));
create policy search_query_read on search_query for select using (tenant_id in (select my_tenants()));
create policy search_run_read on search_run for select using (tenant_id in (select my_tenants()));
create policy thread_hit_read on thread_hit for select using (tenant_id in (select my_tenants()));
create policy tracker_alert_read on tracker_alert for select using (tenant_id in (select my_tenants()));
create policy tracker_digest_read on tracker_digest for select using (tenant_id in (select my_tenants()));
create policy tracker_state_read on tracker_state for select using (tenant_id in (select my_tenants()));
grant select on tracker_source, search_query, search_run, thread_hit, tracker_alert, tracker_digest, tracker_state to authenticated;

-- A mark, or a decision on a rule, changes what the screen has learned: it reads every unmarked conversation again.
create or replace function bump_learned() returns trigger
language plpgsql security definer set search_path = public as $$
declare t uuid := coalesce(new.tenant_id, old.tenant_id);
begin
  insert into tracker_state (tenant_id) values (t)
    on conflict (tenant_id) do update set learned_version = tracker_state.learned_version + 1, updated_at = now();
  return null;
end $$;
create trigger mark_changes_what_is_learned after insert or delete or update of status, reason, note on mark
  for each row execute function bump_learned();
create trigger rule_changes_what_is_learned after update of status on relevance_rule
  for each row execute function bump_learned();

-- A person at the company, or its agency on their word, accepts or rejects a rule the review proposed.
create or replace function decide_rule(p_rule uuid, p_accept boolean) returns void
language plpgsql security definer set search_path = public as $$
declare r relevance_rule;
begin
  select * into r from relevance_rule where id = p_rule;
  if not found or not can_write(r.tenant_id) then
    raise exception 'only the company''s admin or its agency can decide a rule';
  end if;
  update relevance_rule set status = case when p_accept then 'active' else 'rejected' end::review_status, decided_by = auth.uid(), decided_at = now() where id = p_rule;
end $$;
grant execute on function decide_rule(uuid, boolean) to authenticated;
