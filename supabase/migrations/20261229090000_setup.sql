-- SET-UP: the forum tracker's settings, generated from what the company's own documents say, then accepted by a person.
-- For the first company every one of these was written by hand: the description, the product families, the names to
-- listen for, the filter words, the pain points, the searches, and the list of forums. Now each is a step. A job
-- writes a proposal from the knowledge base (tools/onboard.py); a person edits and accepts it; only then does it
-- become a setting. Nothing a job proposes changes how the tracker behaves until someone accepts it.
-- Country is per company: it sets where searches are run from and which country the sorting asks about.
alter table tenant add column country text not null default 'GB' check (country ~ '^[A-Z]{2}$');

create table setup_step (
  tenant_id   uuid not null references tenant(id) on delete cascade,
  step        text not null check (step in ('profile', 'pain_points', 'searches', 'places')),
  state       text not null default 'waiting' check (state in ('waiting', 'working', 'proposed', 'accepted')),
  proposal    jsonb not null default '{}',
  note        text not null default '',
  built_at    timestamptz,
  decided_by  uuid,
  on_word_of  text not null default '',
  decided_at  timestamptz,
  primary key (tenant_id, step)
);
alter table setup_step enable row level security;
create policy setup_step_read on setup_step for select using (tenant_id in (select my_tenants()));
revoke all on setup_step from anon, authenticated;
grant select on setup_step to authenticated;

-- Who may run set-up: an admin at the company, or its agency (which must say on whose word when it accepts).
create function setup_role(t uuid) returns text language sql stable security definer set search_path = public as $$
  select case when exists (select 1 from member m where m.tenant_id = t and m.user_id = auth.uid() and m.is_admin) then 'member'
              when is_agency_person(t, auth.uid()) then 'agency' end
$$;

create function clean_list(j jsonb, most integer, longest integer) returns text[] language sql immutable as $$
  select coalesce(array_agg(distinct x), '{}') from (
    select left(btrim(regexp_replace(v, '\s+', ' ', 'g')), longest) x from jsonb_array_elements_text(case when jsonb_typeof(j) = 'array' then j else '[]'::jsonb end) v
     where length(btrim(v)) >= 2 limit most) s
$$;

-- Ask for a step to be written (or written again). 'places' runs paid searches, so it is only ever started by a person.
create function start_setup(p_tenant uuid, p_step text) returns text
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
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'tracker.search', '{"routes": ["pain"]}', ch::text);
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'tracker.read', '{}', ch::text);
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'tracker.label', '{}', ch::text);
    insert into job (tenant_id, kind, args, chain) values (p_tenant, 'onboard.places', '{}', ch::text);
  else
    insert into job (tenant_id, kind, args) values (p_tenant, 'onboard.' || p_step, '{}');
  end if;
  return 'started';
end $$;

create function set_country(p_tenant uuid, p_country text) returns text
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null or setup_role(p_tenant) is null then raise exception 'only an admin at the company, or its agency, can change this'; end if;
  if p_country not in ('GB', 'IE', 'US', 'CA', 'AU', 'NZ') then raise exception 'that country is not supported yet'; end if;
  update tenant set country = p_country where id = p_tenant;
  return p_country;
end $$;

-- A person accepts a step, with whatever they changed. Only now does anything become a setting.
create function accept_setup(p_tenant uuid, p_step text, p_proposal jsonb, p_on_word_of text default '') returns text
language plpgsql security definer set search_path = public as $$
declare role text := setup_role(p_tenant); w text := btrim(coalesce(p_on_word_of, '')); st setup_step; cfg jsonb;
        fams text[]; topics text[]; words text[]; rq text[]; names jsonb := '[]'; brands text[] := '{}'; n jsonb; al text[]; care text; x text; e text;
        made integer := 0; sl text; nm text;
begin
  if auth.uid() is null or role is null then raise exception 'only an admin at the company, or its agency, can accept set-up'; end if;
  if role = 'agency' and w = '' then raise exception 'say on whose word at the company you are accepting this'; end if;
  select * into st from setup_step where tenant_id = p_tenant and step = p_step for update;
  if not found or st.state not in ('proposed', 'accepted') then raise exception 'there is nothing proposed for this step yet'; end if;
  insert into tracker_state (tenant_id, config) values (p_tenant, '{}') on conflict do nothing;
  select config into cfg from tracker_state where tenant_id = p_tenant for update;

  if p_step = 'profile' then
    if length(btrim(coalesce(p_proposal->>'describes', ''))) not between 20 and 400 then raise exception 'describe the company in 20 to 400 characters'; end if;
    fams := clean_list(p_proposal->'families', 10, 30); topics := clean_list(p_proposal->'topics', 16, 60);
    words := clean_list(p_proposal->'filter_words', 60, 40); rq := clean_list(p_proposal->'topics', 10, 60);
    if cardinality(fams) < 1 or cardinality(topics) < 3 or cardinality(words) < 8 then
      raise exception 'keep at least one product family, three topics and eight filter words';
    end if;
    for n in select * from jsonb_array_elements(case when jsonb_typeof(p_proposal->'names') = 'array' then p_proposal->'names' else '[]'::jsonb end) limit 80 loop
      nm := left(btrim(coalesce(n->>'name', '')), 60); al := clean_list(n->'aliases', 8, 60);
      if length(nm) >= 2 then
        names := names || jsonb_build_object('name', nm, 'kind', case when n->>'kind' = 'own_brand' then 'own_brand' else 'own_product' end, 'aliases', to_jsonb(case when cardinality(al) > 0 then al else array[nm] end));
        if n->>'kind' = 'own_brand' then brands := brands || nm; end if;
      end if;
    end loop;
    -- the filter: one pattern from the words. A short word must stand alone; a space also matches a hyphen or nothing.
    care := '';
    foreach x in array words loop
      e := replace(regexp_replace(lower(x), '([^a-z0-9 ])', '\\\1', 'g'), ' ', '[ -]?');
      if length(x) < 5 then e := '\b' || e || '\b'; end if;
      care := care || case when care = '' then '' else '|' end || e;
    end loop;
    select coalesce(array_agg(regexp_replace(lower(f), '[^a-z0-9]+', '_', 'g')), '{}') into fams from unnest(fams) f;
    cfg := cfg || jsonb_build_object('families', to_jsonb(fams || array['other', 'none']), 'entities', names, 'brand_terms', to_jsonb(brands), 'site_topics', to_jsonb(topics), 'care_terms', care,
                 'filter_words', to_jsonb(words), 'open_months', coalesce(cfg->'open_months', '12'::jsonb),
                 'community_patterns', coalesce(cfg->'community_patterns', '["^(forum|forums|community|talk|discuss|boards?)\\.", "/(forum|forums|community|threads?|topic|discussion|talk)/", "reddit\\.com/r/", "quora\\.com/"]'::jsonb),
                 'reddit', coalesce(cfg->'reddit', '{}'::jsonb) || jsonb_build_object('queries', to_jsonb(brands || (select coalesce(array_agg('"' || t || '"'), '{}') from unnest(rq) t))),
                 'themes_note', 'Proposed from the company''s own documents and accepted in set-up.');
    update tenant set describes = left(btrim(p_proposal->>'describes'), 400),
           region = case when btrim(coalesce(p_proposal->>'region', '')) <> '' then left(btrim(p_proposal->>'region'), 80) else region end where id = p_tenant;
    update tracker_state set config = cfg, updated_at = now() where tenant_id = p_tenant;

  elsif p_step = 'pain_points' then
    for n in select * from jsonb_array_elements(case when jsonb_typeof(p_proposal->'items') = 'array' then p_proposal->'items' else '[]'::jsonb end) limit 40 loop
      nm := left(btrim(coalesce(n->>'name', '')), 120);
      sl := left(btrim(regexp_replace(lower(nm), '[^a-z0-9]+', '-', 'g'), '-'), 60);
      if length(nm) >= 8 and not exists (select 1 from pain_point where tenant_id = p_tenant and slug = sl) then
        insert into pain_point (tenant_id, slug, name, description, status) values (p_tenant, sl, nm, left(btrim(coalesce(n->>'description', '')), 400), 'active');
        made := made + 1;
      end if;
    end loop;
    if made = 0 and not exists (select 1 from pain_point where tenant_id = p_tenant and status = 'active') then raise exception 'keep at least one pain point'; end if;

  elsif p_step = 'places' then
    for n in select * from jsonb_array_elements(case when jsonb_typeof(p_proposal->'hosts') = 'array' then p_proposal->'hosts' else '[]'::jsonb end) limit 60 loop
      nm := lower(btrim(coalesce(n->>'host', '')));
      if nm ~ '^[a-z0-9.-]+\.[a-z]{2,}$' and exists (select 1 from jsonb_array_elements(st.proposal->'hosts') h where h->>'host' = nm) then   -- only places the search really found
        insert into tracker_source (tenant_id, host, name, status, site_search, meta)
        values (p_tenant, nm, left(coalesce(n->>'name', nm), 80), 'unread', true, jsonb_build_object('found_in_setup', coalesce((n->>'found')::int, 0)))
        on conflict (tenant_id, host) do nothing;
        made := made + 1;
      end if;
    end loop;
    al := clean_list(p_proposal->'subreddits', 30, 40);
    if cardinality(al) > 0 then
      cfg := cfg || jsonb_build_object('reddit', coalesce(cfg->'reddit', '{}'::jsonb) || jsonb_build_object('subreddits',
               (select to_jsonb(array_agg(distinct s)) from (select jsonb_array_elements_text(coalesce(cfg->'reddit'->'subreddits', '[]'::jsonb)) s union select unnest(al)) u)));
      update tracker_state set config = cfg, updated_at = now() where tenant_id = p_tenant;
    end if;
  else
    raise exception 'this step needs no acceptance';
  end if;

  update setup_step set state = 'accepted', proposal = case when p_step = 'places' then proposal else p_proposal end, decided_by = auth.uid(), on_word_of = w, decided_at = now()
   where tenant_id = p_tenant and step = p_step;
  -- the next step is written without being asked, where it costs cents and needs no searches
  if p_step = 'profile' and not exists (select 1 from setup_step where tenant_id = p_tenant and step = 'pain_points' and state in ('proposed', 'accepted', 'working')) then
    insert into setup_step (tenant_id, step, state) values (p_tenant, 'pain_points', 'working') on conflict (tenant_id, step) do update set state = 'working';
    insert into job (tenant_id, kind, args) values (p_tenant, 'onboard.pain_points', '{}');
  elsif p_step = 'pain_points' then
    insert into setup_step (tenant_id, step, state) values (p_tenant, 'searches', 'working') on conflict (tenant_id, step) do update set state = 'working';
    insert into job (tenant_id, kind, args) values (p_tenant, 'onboard.searches', '{}');
  end if;
  return case when p_step = 'profile' then 'accepted' else made || ' added' end;
end $$;

create function setup_status(p_tenant uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
    'country', t.country, 'region', t.region, 'describes', t.describes, 'may', setup_role(p_tenant) is not null,
    'facts', (select count(*) from fact f where f.tenant_id = t.id and f.status in ('accepted', 'verified')),
    'products', (select count(*) from entity e where e.tenant_id = t.id and e.kind = 'product' and e.status = 'active'),
    'pain_points', (select count(*) from pain_point p where p.tenant_id = t.id and p.status = 'active' and p.merged_into is null),
    'searches', (select count(*) from search_query q where q.tenant_id = t.id and q.active),
    'places', (select count(*) from tracker_source s where s.tenant_id = t.id and s.status <> 'excluded'),
    'working', exists (select 1 from job j where j.tenant_id = t.id and j.kind like 'onboard.%' and j.state in ('queued', 'running'))
               or exists (select 1 from setup_step s where s.tenant_id = t.id and s.step = 'places' and s.state = 'working'),
    'failed', (select left(j.error, 300) from job j where j.tenant_id = t.id and (j.kind like 'onboard.%') and j.state = 'failed' and j.created_at > now() - interval '2 days' order by j.id desc limit 1),
    'steps', (select coalesce(jsonb_object_agg(s.step, jsonb_build_object('state', s.state, 'proposal', s.proposal, 'note', s.note, 'built_at', s.built_at, 'decided_at', s.decided_at, 'on_word_of', s.on_word_of)), '{}')
                from setup_step s where s.tenant_id = t.id))
    from tenant t where t.id = p_tenant and p_tenant in (select my_tenants())
$$;
revoke all on function setup_role(uuid), start_setup(uuid, text), set_country(uuid, text), accept_setup(uuid, text, jsonb, text), setup_status(uuid) from public, anon;
grant execute on function setup_role(uuid), start_setup(uuid, text), set_country(uuid, text), accept_setup(uuid, text, jsonb, text), setup_status(uuid) to authenticated;
