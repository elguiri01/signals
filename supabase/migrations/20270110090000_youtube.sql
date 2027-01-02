-- Reading a company's own YouTube transcripts (2 January 2027). The channel's owner signs in with Google and grants
-- access; we read the list of their public videos and each video's captions through the YouTube Data API. Nothing is
-- scraped. Ships off: youtube_settings.open is false, and no Google client is configured.

alter type doc_kind add value if not exists 'video';

create table youtube_settings (
  id             boolean primary key default true check (id),
  open           boolean not null default false,       -- the switch. Off: only test and fixture companies, and the operator, can connect
  units_day      integer not null default 8000,        -- of Google's 10,000 a day for the whole project; the rest is headroom
  videos_per_run integer not null default 10,          -- for one company in one run, so one large channel cannot take the day
  min_chars      integer not null default 200,         -- a transcript shorter than this says nothing worth reading
  recheck_days   integer not null default 30           -- a video with no captions is looked at again after this long
);
insert into youtube_settings default values;
alter table youtube_settings enable row level security;
revoke all on youtube_settings from anon, authenticated;

-- The permission a channel's owner gave. The refresh token is in the vault, encrypted; this row holds only its id.
create table source_grant (
  source_id      uuid primary key references source (id) on delete cascade,
  tenant_id      uuid not null references tenant (id) on delete cascade,
  provider       text not null default 'google' check (provider = 'google'),
  secret_id      uuid,
  channel_id     text not null,
  channel_title  text not null default '',
  uploads_list   text not null default '',
  scope          text not null default '',
  granted_by     uuid,
  granted_at     timestamptz not null default now(),
  revoked_at     timestamptz,                          -- the company disconnected
  revoke_done_at timestamptz,                          -- and Google was told, and the token destroyed
  last_ok_at     timestamptz,
  last_error     text not null default ''
);
alter table source_grant enable row level security;
revoke all on source_grant from anon, authenticated;

create or replace function source_grant_forget() returns trigger language plpgsql security definer set search_path = public, vault as $$
begin
  if old.secret_id is not null then delete from vault.secrets where id = old.secret_id; end if;
  return old;
end $$;
create trigger source_grant_forget before delete on source_grant for each row execute function source_grant_forget();

create table youtube_connect (
  state_hash text primary key,                         -- the one-time word that ties Google's answer to the person who asked
  source_id  uuid not null references source (id) on delete cascade,
  tenant_id  uuid not null references tenant (id) on delete cascade,
  user_id    uuid not null,
  created_at timestamptz not null default now(),
  used_at    timestamptz
);
alter table youtube_connect enable row level security;
revoke all on youtube_connect from anon, authenticated;

create table youtube_video (
  source_id       uuid not null references source (id) on delete cascade,
  video_id        text not null,
  tenant_id       uuid not null references tenant (id) on delete cascade,
  title           text not null default '',
  published_at    timestamptz,
  privacy         text not null default '',
  state           text not null default 'waiting' check (state in ('waiting', 'read', 'no_captions', 'held', 'too_short', 'failed', 'not_public', 'gone')),
  track_kind      text,                                -- standard (written by a person) or asr (made by YouTube from the sound)
  language        text,
  caption_updated text,
  document_id     uuid references document (id) on delete set null,
  checked_at      timestamptz,
  note            text not null default '',
  primary key (source_id, video_id)
);
create index youtube_video_todo on youtube_video (tenant_id, state, checked_at);
alter table youtube_video enable row level security;
revoke all on youtube_video from anon, authenticated;

create table youtube_quota (day date primary key, units integer not null default 0);
alter table youtube_quota enable row level security;
revoke all on youtube_quota from anon, authenticated;

-- Asked by a signed-in person who may change this company's sources. Gives a one-time word for the trip to Google.
create or replace function youtube_connect_begin(p_source uuid) returns text language plpgsql security definer set search_path = public as $$
declare s source; t tenant; w text := encode(gen_random_bytes(32), 'hex');
begin
  select * into s from source where id = p_source and kind = 'youtube';
  if s.id is null or auth.uid() is null or not can_write(s.tenant_id) then raise exception 'You cannot connect a channel for this company.'; end if;
  select * into t from tenant where id = s.tenant_id;
  if not (select open from youtube_settings) and t.kind not in ('test', 'fixture') and not is_platform_admin() then raise exception 'Reading YouTube transcripts is not open yet.'; end if;
  delete from youtube_connect where created_at < now() - interval '1 day';
  insert into youtube_connect (state_hash, source_id, tenant_id, user_id) values (encode(sha256(convert_to(w, 'UTF8')), 'hex'), s.id, s.tenant_id, auth.uid());
  return w;
end $$;

-- The worker's two questions. The word is good for ten minutes and for one finish.
create or replace function youtube_connect_ticket(p_state text) returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object('source', k.source_id, 'channel_url', s.config->>'channel_url')
    from youtube_connect k join source s on s.id = k.source_id
   where k.state_hash = encode(sha256(convert_to(p_state, 'UTF8')), 'hex') and k.used_at is null and k.created_at > now() - interval '10 minutes'
$$;

create or replace function youtube_connect_finish(p_state text, p_refresh text, p_channel_id text, p_channel_title text, p_uploads text, p_scope text) returns jsonb
language plpgsql security definer set search_path = public, vault as $$
declare k youtube_connect; g source_grant; sid uuid;
begin
  select * into k from youtube_connect where state_hash = encode(sha256(convert_to(p_state, 'UTF8')), 'hex') and used_at is null and created_at > now() - interval '10 minutes' for update;
  if k.source_id is null then return jsonb_build_object('ok', false, 'why', 'expired'); end if;
  if coalesce(p_refresh, '') = '' or coalesce(p_channel_id, '') = '' then return jsonb_build_object('ok', false, 'why', 'incomplete'); end if;
  update youtube_connect set used_at = now() where state_hash = k.state_hash;
  select * into g from source_grant where source_id = k.source_id;
  if g.secret_id is not null then delete from vault.secrets where id = g.secret_id; end if;
  sid := vault.create_secret(p_refresh, 'youtube-' || k.source_id::text || '-' || extract(epoch from now())::bigint::text);
  insert into source_grant (source_id, tenant_id, secret_id, channel_id, channel_title, uploads_list, scope, granted_by)
    values (k.source_id, k.tenant_id, sid, p_channel_id, left(coalesce(p_channel_title, ''), 200), coalesce(p_uploads, ''), left(coalesce(p_scope, ''), 300), k.user_id)
  on conflict (source_id) do update set secret_id = excluded.secret_id, channel_id = excluded.channel_id, channel_title = excluded.channel_title, uploads_list = excluded.uploads_list,
    scope = excluded.scope, granted_by = excluded.granted_by, granted_at = now(), revoked_at = null, revoke_done_at = null, last_error = '';
  if not exists (select 1 from job where tenant_id = k.tenant_id and kind = 'youtube.read' and state in ('queued', 'running')) then
    insert into job (tenant_id, kind, args, max_attempts, requested_by) values (k.tenant_id, 'youtube.read', '{}'::jsonb, 2, k.user_id);
  end if;
  return jsonb_build_object('ok', true, 'tenant', k.tenant_id);
end $$;

create or replace function youtube_disconnect(p_source uuid) returns boolean language plpgsql security definer set search_path = public as $$
declare s source;
begin
  select * into s from source where id = p_source and kind = 'youtube';
  if s.id is null or auth.uid() is null or not can_write(s.tenant_id) then raise exception 'You cannot change this company''s sources.'; end if;
  update source_grant set revoked_at = now() where source_id = p_source and revoked_at is null;
  return found;
end $$;

-- What the Sources screen shows for each channel. Never the token, never who at Google.
create or replace function youtube_status(p_tenant uuid) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare d date := (now() at time zone 'utc')::date;
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) and not is_platform_admin() then return '[]'::jsonb; end if;
  return coalesce((select jsonb_agg(jsonb_build_object('source', s.id, 'channel_url', s.config->>'channel_url',
      'connected', g.source_id is not null and g.revoked_at is null, 'channel_title', g.channel_title, 'granted_at', g.granted_at, 'last_ok_at', g.last_ok_at, 'problem', nullif(g.last_error, ''),
      'videos', (select count(*) from youtube_video v where v.source_id = s.id and v.state <> 'gone'),
      'read', (select count(*) from youtube_video v where v.source_id = s.id and v.state = 'read'),
      'waiting', (select count(*) from youtube_video v where v.source_id = s.id and v.state = 'waiting'),
      'no_captions', (select count(*) from youtube_video v where v.source_id = s.id and v.state = 'no_captions'),
      'not_public', (select count(*) from youtube_video v where v.source_id = s.id and v.state = 'not_public'),
      'held', (select count(*) from youtube_video v where v.source_id = s.id and v.state = 'held'),
      'other', (select count(*) from youtube_video v where v.source_id = s.id and v.state in ('too_short', 'failed')),
      'made_by_youtube', (select count(*) from youtube_video v where v.source_id = s.id and v.state = 'read' and v.track_kind = 'asr'),
      'day_used_up', coalesce((select q.units from youtube_quota q where q.day = d), 0) + 251 > (select units_day from youtube_settings),
      'can_connect', (select open from youtube_settings) or (select kind in ('test', 'fixture') from tenant where id = p_tenant) or is_platform_admin()) order by s.created_at)
    from source s left join source_grant g on g.source_id = s.id where s.tenant_id = p_tenant and s.kind = 'youtube'), '[]'::jsonb);
end $$;

-- Sources: video transcripts are their own line.
create or replace function source_status(p_tenant uuid)
returns table(kind text, documents bigint, analysed bigint, facts bigint, last_read timestamptz)
language plpgsql stable security definer set search_path = public as $$
begin
  if auth.uid() is not null and p_tenant not in (select my_tenants()) then
    return;
  end if;
  return query
  with d as (
    select doc.id, doc.analysed_at, doc.fetched_at,
           case when doc.kind::text = 'upload' then 'uploads'
                when doc.kind::text = 'video' then 'youtube'
                when doc.kind::text = 'page' then 'website_pages'
                when doc.kind::text = 'pdf' and doc.url is not null then 'website_documents'
                when doc.kind::text = 'pdf' then 'supplied_documents'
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

revoke all on function youtube_connect_begin(uuid), youtube_connect_ticket(text), youtube_connect_finish(text, text, text, text, text, text), youtube_disconnect(uuid), youtube_status(uuid), source_grant_forget() from public, anon, authenticated;
grant execute on function youtube_connect_begin(uuid), youtube_disconnect(uuid), youtube_status(uuid) to authenticated;
grant execute on function youtube_connect_ticket(text), youtube_connect_finish(text, text, text, text, text, text) to service_role;
