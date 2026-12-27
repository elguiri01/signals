-- Set-up, two corrections found before first use. job.chain is a uuid, so the places chain could not be queued.
-- And a step whose job failed stayed 'being written' for ever: it now reads as not started when no job is working on it.
create or replace function start_setup(p_tenant uuid, p_step text) returns text
language plpgsql security definer set search_path = public as $$
declare ch uuid := gen_random_uuid(); ctry text;
begin
  if auth.uid() is null or setup_role(p_tenant) is null then raise exception 'only an admin at the company, or its agency, can run set-up'; end if;
  if p_step not in ('profile', 'pain_points', 'searches', 'places') then raise exception 'no such step'; end if;
  if exists (select 1 from job where tenant_id = p_tenant and kind like 'onboard.%' and state in ('queued', 'running')) then return 'already working'; end if;
  if p_step in ('pain_points', 'searches', 'places') and not exists (select 1 from setup_step where tenant_id = p_tenant and step = 'profile' and state = 'accepted') then
    raise exception 'accept the company profile first';
  end if;
  if p_step = 'places' and not exists (select 1 from search_query where tenant_id = p_tenant and route = 'pain' and active) then
    raise exception 'the searches have not been written yet';
  end if;
  insert into setup_step (tenant_id, step, state) values (p_tenant, p_step, 'working')
    on conflict (tenant_id, step) do update set state = 'working', note = '';
  if p_step = 'places' then
    insert into job (tenant_id, kind, args, chain, requested_by) values (p_tenant, 'tracker.search', '{"routes": ["pain"]}', ch, auth.uid());
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'tracker.read', '{}', ch);
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'tracker.label', '{}', ch);
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'onboard.places', '{}', ch);
  else
    insert into job (tenant_id, kind, args, requested_by) values (p_tenant, 'onboard.' || p_step, '{}', auth.uid());
  end if;
  return 'started';
end $$;

create or replace function setup_status(p_tenant uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
    'country', t.country, 'region', t.region, 'describes', t.describes, 'may', setup_role(p_tenant) is not null,
    'facts', (select count(*) from fact f where f.tenant_id = t.id and f.status in ('accepted', 'verified')),
    'products', (select count(*) from entity e where e.tenant_id = t.id and e.kind = 'product' and e.status = 'active'),
    'pain_points', (select count(*) from pain_point p where p.tenant_id = t.id and p.status = 'active' and p.merged_into is null),
    'searches', (select count(*) from search_query q where q.tenant_id = t.id and q.active),
    'places', (select count(*) from tracker_source s where s.tenant_id = t.id and s.status <> 'excluded'),
    'working', exists (select 1 from job j where j.tenant_id = t.id and j.kind like 'onboard.%' and j.state in ('queued', 'running')),
    'failed', (select left(j.error, 300) from job j where j.tenant_id = t.id and (j.kind like 'onboard.%') and j.state = 'failed' and j.created_at > now() - interval '2 days' order by j.id desc limit 1),
    'steps', (select coalesce(jsonb_object_agg(s.step, jsonb_build_object('state', case when s.state = 'working' and not exists (select 1 from job j where j.tenant_id = s.tenant_id and j.kind = 'onboard.' || s.step and j.state in ('queued', 'running')) then 'waiting' else s.state end, 'proposal', s.proposal, 'note', s.note, 'built_at', s.built_at, 'decided_at', s.decided_at, 'on_word_of', s.on_word_of)), '{}')
                from setup_step s where s.tenant_id = t.id))
    from tenant t where t.id = p_tenant and p_tenant in (select my_tenants())
$$;
