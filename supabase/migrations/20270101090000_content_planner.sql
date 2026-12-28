-- Content Planner: which guidance pages a company should have (usage groupings, how-to, comparisons, fitment),
-- chosen by the cluster rules first worked out on Lisclare's hoist slings and profiling beds.
create table if not exists content_cluster (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references tenant(id) on delete cascade,
  slug text not null, name text not null,
  head_term text not null default '',          -- the phrase buyers search for the category, disambiguated
  head_volume int, head_cpc numeric,
  topics text[] not null default '{}',         -- prompt-tracking topics that belong to this cluster
  created_at timestamptz not null default now(),
  unique (tenant_id, slug));
create table if not exists content_group (
  tenant_id uuid not null references tenant(id) on delete cascade,
  entity_id uuid not null references entity(id) on delete cascade,
  cluster_id uuid not null references content_cluster(id) on delete cascade,
  type text not null default '',               -- the usage grouping, as a buyer would say it; empty when the product stands alone
  primary key (tenant_id, entity_id));
create table if not exists content_plan (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references tenant(id) on delete cascade,
  cluster_id uuid not null references content_cluster(id) on delete cascade,
  kind text not null check (kind in ('pillar','type','howto','tool','comparison','fitment','safety')),
  slug text not null, title text not null,
  owns text not null default '',               -- the one search this page is the answer to
  volume int, cpc numeric,
  intent text not null default 'unchecked' check (intent in ('unchecked','ok','wrong')),
  intent_note text not null default '',
  products uuid[] not null default '{}',
  questions jsonb not null default '[]',       -- what people are heard asking, that the page must answer
  heard int not null default 0,                -- conversations behind those questions
  facts int not null default 0,                -- facts in use for the products on the page
  exists_url text,                             -- a page on the company's site that already owns this
  why text not null default '',
  score numeric not null default 0,
  status text not null default 'proposed' check (status in ('proposed','accepted','rejected','exists','drafted')),
  reason text not null default '', on_word_of text not null default '',
  decided_by uuid, decided_at timestamptz,
  article_id uuid,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  unique (tenant_id, cluster_id, slug));
alter table content_cluster enable row level security;
alter table content_group enable row level security;
alter table content_plan enable row level security;

create or replace function content_planner(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then coalesce((select jsonb_agg(jsonb_build_object(
    'id', k.id, 'name', k.name, 'head_term', k.head_term, 'head_volume', k.head_volume, 'topics', k.topics,
    'products', (select count(*) from content_group g where g.cluster_id = k.id),
    'types', (select coalesce(jsonb_agg(jsonb_build_object('type', x.type, 'n', x.n) order by x.n desc), '[]'::jsonb) from (select g.type, count(*) n from content_group g where g.cluster_id = k.id and g.type <> '' group by 1) x),
    'asked', (select count(*) from answer_run r join answer_question q on q.id = r.question_id where r.tenant_id = t and q.kind = 'category' and q.retired_at is null and r.answer <> '' and r.engine <> 'claude_off' and q.topic = any(k.topics)),
    'named', (select count(*) from answer_run r join answer_question q on q.id = r.question_id where r.tenant_id = t and q.kind = 'category' and q.retired_at is null and r.named and r.engine <> 'claude_off' and q.topic = any(k.topics)),
    'pages', (select coalesce(jsonb_agg(jsonb_build_object('id', p.id, 'kind', p.kind, 'title', p.title, 'owns', p.owns, 'volume', p.volume, 'cpc', p.cpc, 'intent', p.intent, 'intent_note', p.intent_note,
        'products', (select coalesce(jsonb_agg(e.name order by e.name), '[]'::jsonb) from entity e where e.id = any(p.products)), 'questions', p.questions, 'heard', p.heard, 'facts', p.facts,
        'exists_url', p.exists_url, 'why', p.why, 'score', p.score, 'status', p.status, 'reason', p.reason, 'decided_at', p.decided_at) order by p.score desc), '[]'::jsonb)
      from content_plan p where p.cluster_id = k.id)) order by (select count(*) from content_group g where g.cluster_id = k.id) desc)
    from content_cluster k where k.tenant_id = t), '[]'::jsonb) end
$$;
revoke all on function content_planner(uuid) from public, anon;
grant execute on function content_planner(uuid) to authenticated;

create or replace function plan_decide(p_page uuid, p_choice text, p_text text default '', p_on_word_of text default '') returns text
language plpgsql security definer set search_path = public as $$
declare p content_plan; who text; txt text := btrim(coalesce(p_text, '')); w text := btrim(coalesce(p_on_word_of, ''));
begin
  select * into p from content_plan where id = p_page for update;
  if not found then raise exception 'that page was not found'; end if;
  who := case when exists (select 1 from member m where m.tenant_id = p.tenant_id and m.user_id = auth.uid()) then 'member'
              when is_agency_person(p.tenant_id, auth.uid()) then 'agency' end;
  if who is null then raise exception 'only someone at the company, or its agency, can decide this'; end if;
  if who = 'agency' and p_choice <> 'reset' and w = '' then raise exception 'say on whose word at the company you are recording this'; end if;
  if p.status in ('exists','drafted') then raise exception 'this page is already on the site or already written'; end if;
  if p_choice = 'accept' then
    update content_plan set status = 'accepted', reason = left(txt, 300), on_word_of = w, decided_by = auth.uid(), decided_at = now(), updated_at = now() where id = p.id;
  elsif p_choice = 'reject' then
    if length(txt) < 5 then raise exception 'say why this page is not wanted'; end if;
    update content_plan set status = 'rejected', reason = left(txt, 300), on_word_of = w, decided_by = auth.uid(), decided_at = now(), updated_at = now() where id = p.id;
  elsif p_choice = 'reset' then
    update content_plan set status = 'proposed', reason = '', on_word_of = '', decided_by = null, decided_at = null, updated_at = now() where id = p.id;
  else raise exception 'unknown choice';
  end if;
  return p_choice;
end $$;
revoke all on function plan_decide(uuid, text, text, text) from public, anon;
grant execute on function plan_decide(uuid, text, text, text) to authenticated;
