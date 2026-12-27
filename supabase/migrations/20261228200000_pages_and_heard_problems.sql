-- PAGES THAT FOLLOW THEIR FACTS, WITH SIGN-OFF.
-- Until now a context page was a draft rewritten on every build, and a page a person had signed off was frozen and
-- simply flagged "stale" for ever. Now a page has two copies. body_md is the working copy: it is rebuilt whenever a
-- fact behind it, or a customer problem on it, changes. approved_md is the copy a person signed off: it never changes
-- by itself, it is what the downloads give, and each approval is kept in article_version. The screen shows when the
-- two differ and what changed. Nothing here puts a page on the public web: "placed" records that the company has put
-- a version on its own website, so we can say when that copy has fallen behind.
alter table article
  add column approved_md       text,
  add column approved_version  integer,
  add column approved_at       timestamptz,
  add column approved_agency   uuid,                         -- an agency person, acting on the company's word
  add column approved_word     text not null default '',
  add column approved_fact_ids uuid[] not null default '{}', -- the facts the approved copy rests on
  add column placed_version    integer,                      -- the version the company says is on its website
  add column placed_at         timestamptz,
  add column placed_by         uuid,
  add column dirty_at          timestamptz,                  -- something behind the page changed; it waits to be rebuilt
  add column dirty_why         text not null default '',
  add column built_at          timestamptz;
update article set built_at = updated_at where slug like 'ctx-%';
alter table article drop constraint article_check;
alter table article add constraint article_check check (status not in ('approved', 'published') or approved_by is not null or approved_agency is not null);
create index article_entity on article (tenant_id, entity_id);

create table article_version (
  id              uuid primary key default gen_random_uuid(),
  tenant_id       uuid not null references tenant(id) on delete cascade,
  article_id      uuid not null references article(id) on delete cascade,
  version         integer not null,
  body_md         text not null,
  fact_ids        uuid[] not null default '{}',
  approved_by     uuid,
  approved_agency uuid,
  on_word_of      text not null default '',
  approved_at     timestamptz not null default now()
);
create index article_version_a on article_version (article_id, approved_at desc);
alter table article_version enable row level security;
create policy article_version_read on article_version for select using (tenant_id in (select my_tenants()));
revoke all on article_version from anon, authenticated;
grant select on article_version to authenticated;

create or replace function article_approved_by_permitted() returns trigger language plpgsql as $$
begin
  if new.status in ('approved', 'published') and (tg_op = 'INSERT' or old.status not in ('approved', 'published')
       or new.approved_by is distinct from old.approved_by or new.approved_agency is distinct from old.approved_agency) then
    if new.approved_by is not null then
      perform own_name(new.approved_by);
      if not member_can(new.tenant_id, new.approved_by, 'approve') then
        raise exception 'only a person at the company who is allowed to approve can approve a page';
      end if;
    elsif coalesce(may_act(new.tenant_id, new.approved_agency, 'approve'), '') <> 'agency' or btrim(new.approved_word) = '' then
      raise exception 'the agency may approve a page only where the company allows it, and must say on whose word';
    end if;
  end if;
  return new;
end $$;

-- A fact that starts or stops standing, or is reworded or moved, marks the pages about its product as waiting.
create or replace function fact_change_stales_articles() returns trigger language plpgsql as $$
declare stood boolean := tg_op = 'UPDATE' and old.status in ('accepted', 'verified') and not old.internal;
        stands boolean := new.status in ('accepted', 'verified') and not new.internal;
begin
  if stood is distinct from stands or (stands and tg_op = 'UPDATE' and (new.statement <> old.statement or new.entity_id is distinct from old.entity_id
       or new.attribute is distinct from old.attribute)) then
    update article a set dirty_at = now(), dirty_why = case when stands and not stood then 'a new fact stands' when stood and not stands then 'a fact no longer stands' else 'a fact was changed' end
     where a.tenant_id = new.tenant_id and a.slug like 'ctx-%' and a.dirty_at is null
       and a.entity_id in (new.entity_id, case when tg_op = 'UPDATE' then old.entity_id end);
  end if;
  return null;
end $$;
drop trigger fact_change_stales_articles on fact;
create trigger fact_change_stales_articles after insert or update on fact for each row execute function fact_change_stales_articles();

-- So does a decision on one of the page's customer problems.
create function point_change_marks_page() returns trigger language plpgsql as $$
begin
  if new.status is distinct from old.status or new.pain is distinct from old.pain then
    update article a set dirty_at = now(), dirty_why = 'a customer problem on the page was ' || case new.status when 'rejected' then 'rejected' when 'reworded' then 'reworded' when 'confirmed' then 'confirmed' else 'reopened' end
     where a.tenant_id = new.tenant_id and a.slug like 'ctx-product-%' and a.entity_id = new.entity_id and a.dirty_at is null;
  end if;
  return null;
end $$;
create trigger point_change_marks_page after update on product_point for each row execute function point_change_marks_page();

create function context_pages(p_tenant uuid) returns table (
  id uuid, slug text, title text, version integer, built_at timestamptz, dirty_at timestamptz, dirty_why text,
  approved_version integer, approved_at timestamptz, approved_name text, approved_word text, differs boolean, withdrawn integer,
  placed_version integer, placed_at timestamptz)
language sql stable security definer set search_path = public as $$
  select a.id, a.slug, a.title, a.version, coalesce(a.built_at, a.updated_at), a.dirty_at, a.dirty_why,
         a.approved_version, a.approved_at,
         coalesce((select m.display_name from member m where m.tenant_id = a.tenant_id and m.user_id = a.approved_by),
                  (select g.display_name from agency_member g where g.user_id = a.approved_agency limit 1), ''),
         a.approved_word, a.approved_md is not null and a.approved_md is distinct from a.body_md,
         (select count(*)::int from fact f where f.id = any(a.approved_fact_ids) and (f.status not in ('accepted', 'verified') or f.internal)),
         a.placed_version, a.placed_at
    from article a
   where a.tenant_id = p_tenant and a.slug like 'ctx-%' and p_tenant in (select my_tenants())
   order by a.title
$$;

create function approve_page(p_article uuid, p_on_word_of text default '') returns integer
language plpgsql security definer set search_path = public as $$
declare a article; u uuid := auth.uid(); role text; w text := btrim(coalesce(p_on_word_of, '')); facts uuid[];
begin
  select * into a from article where id = p_article for update;
  if not found then raise exception 'that page does not exist'; end if;
  role := may_act(a.tenant_id, u, 'approve');
  if u is null or role is null then raise exception 'you are not allowed to approve pages for this company'; end if;
  if role = 'agency' and w = '' then raise exception 'say on whose word at the company you are approving this'; end if;
  if a.dirty_at is not null then raise exception 'something behind this page has changed and it is waiting to be rebuilt; approve it after that'; end if;
  if btrim(a.body_md) = '' then raise exception 'there is nothing on this page to approve'; end if;
  select coalesce(array_agg(fact_id), '{}') into facts from article_fact where article_id = a.id;
  update article set approved_md = body_md, approved_version = version, approved_at = now(), approved_fact_ids = facts,
         approved_by = case when role = 'member' then u end, approved_agency = case when role = 'agency' then u end,
         approved_word = case when role = 'agency' then w else '' end,
         status = case when placed_version is not null then 'published' else 'approved' end::article_status, updated_at = now()
   where id = a.id;
  insert into article_version (tenant_id, article_id, version, body_md, fact_ids, approved_by, approved_agency, on_word_of)
  values (a.tenant_id, a.id, a.version, a.body_md, facts, case when role = 'member' then u end, case when role = 'agency' then u end, case when role = 'agency' then w else '' end);
  return a.version;
end $$;

-- The company says: this approved version is the one on our website (or: it is no longer there).
create function mark_page_placed(p_article uuid, p_placed boolean) returns integer
language plpgsql security definer set search_path = public as $$
declare a article; u uuid := auth.uid();
begin
  select * into a from article where id = p_article for update;
  if not found then raise exception 'that page does not exist'; end if;
  if u is null or may_act(a.tenant_id, u, 'approve') is null then raise exception 'you are not allowed to do this for this company'; end if;
  if p_placed and a.approved_version is null then raise exception 'approve the page first'; end if;
  update article set placed_version = case when p_placed then approved_version end, placed_at = case when p_placed then now() end, placed_by = case when p_placed then u end,
         status = case when p_placed then 'published' when approved_version is not null then 'approved' else 'draft' end::article_status
   where id = a.id;
  return case when p_placed then a.approved_version end;
end $$;

-- Ask for the waiting pages to be rebuilt now, without waiting for the daily run. One request at a time.
create function request_rebuild(p_tenant uuid) returns text
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null or not (exists (select 1 from member m where m.tenant_id = p_tenant and m.user_id = auth.uid()) or is_agency_person(p_tenant, auth.uid())) then
    raise exception 'only someone at the company, or its agency, can ask for this';
  end if;
  if exists (select 1 from job where tenant_id = p_tenant and kind = 'context.rebuild' and state in ('queued', 'running')) then
    return 'already asked for';
  end if;
  insert into job (tenant_id, kind, args) values (p_tenant, 'context.rebuild', '{}');
  return 'asked for';
end $$;
revoke all on function context_pages(uuid), approve_page(uuid, text), mark_page_placed(uuid, boolean), request_rebuild(uuid) from public, anon;
grant execute on function context_pages(uuid), approve_page(uuid, text), mark_page_placed(uuid, boolean), request_rebuild(uuid) to authenticated;


-- CUSTOMER PROBLEMS HEARD IN CONVERSATIONS.
-- The problems on a product page were written from the company's documents: what the product is said to solve. This
-- is the other half: what people are seen asking in public, grouped under the company's pain points. One row is one
-- distinct problem in our own plain wording (never a quotation), with the conversations it was heard in. A problem
-- on a product page is then either heard (and in how many conversations) or comes from the documents only. Problems
-- heard often under no pain point are how a missing pain point shows itself.
create table heard_problem (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references tenant(id) on delete cascade,
  pain_point_id uuid references pain_point(id) on delete set null,
  problem       text not null,
  n_threads     integer not null default 0,
  n_open        integer not null default 0,
  last_post     date,
  status        text not null default 'heard' check (status in ('heard', 'rejected', 'adopted')),
  reason        text not null default '',
  on_word_of    text not null default '',
  decided_by    uuid,
  decided_at    timestamptz,
  created_at    timestamptz not null default now()
);
create index heard_problem_t on heard_problem (tenant_id, pain_point_id);
create table thread_problem (
  tenant_id  uuid not null references tenant(id) on delete cascade,
  thread_id  uuid not null references thread(id) on delete cascade,
  problem_id uuid not null references heard_problem(id) on delete cascade,
  primary key (thread_id)
);
create index thread_problem_p on thread_problem (problem_id);
alter table heard_problem enable row level security;
alter table thread_problem enable row level security;
create policy heard_problem_read on heard_problem for select using (tenant_id in (select my_tenants()));
create policy thread_problem_read on thread_problem for select using (tenant_id in (select my_tenants()));
revoke all on heard_problem, thread_problem from anon, authenticated;
grant select on heard_problem, thread_problem to authenticated;

alter table product_point
  add column heard_id         uuid references heard_problem(id) on delete set null,
  add column heard_checked_at timestamptz;

-- The heard problems for a company, each with up to three conversations it was heard in and the products whose pages answer it.
create function heard_problems(p_tenant uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', h.id, 'pain_point_id', h.pain_point_id, 'problem', h.problem, 'n', h.n_threads, 'open', h.n_open, 'last_post', h.last_post, 'status', h.status,
           'threads', (select coalesce(jsonb_agg(jsonb_build_object('url', x.url, 'title', x.title, 'place', x.place, 'last_post', x.last_post)), '[]')
                         from (select t.url, t.title, c.place, t.last_post from thread_problem tp join thread t on t.id = tp.thread_id left join community c on c.id = t.community_id
                                where tp.problem_id = h.id and t.listed order by t.closed, t.last_post desc nulls last limit 3) x),
           'products', (select coalesce(jsonb_agg(distinct e.name), '[]') from product_point pp join entity e on e.id = pp.entity_id where pp.heard_id = h.id and pp.status <> 'rejected'))
         order by h.n_threads desc, h.problem), '[]')
    from heard_problem h
   where h.tenant_id = p_tenant and h.status <> 'rejected' and h.n_threads > 0 and p_tenant in (select my_tenants())
$$;

-- A person rules on a heard problem: it is not one of ours (rejected), or, where it sits under no pain point, it
-- becomes a pain point of its own (adopted) and its conversations move under it.
create function decide_heard_problem(p_problem uuid, p_choice text, p_text text default '', p_on_word_of text default '') returns text
language plpgsql security definer set search_path = public as $$
declare h heard_problem; who text; txt text := btrim(coalesce(p_text, '')); w text := btrim(coalesce(p_on_word_of, '')); pid uuid; sl text;
begin
  select * into h from heard_problem where id = p_problem for update;
  if not found then raise exception 'that row was not found'; end if;
  who := case when exists (select 1 from member m where m.tenant_id = h.tenant_id and m.user_id = auth.uid()) then 'member'
              when is_agency_person(h.tenant_id, auth.uid()) then 'agency' end;
  if who is null then raise exception 'only someone at the company, or its agency, can decide this'; end if;
  if who = 'agency' and p_choice <> 'reset' and w = '' then raise exception 'say on whose word at the company you are recording this'; end if;
  if p_choice = 'reject' then
    update heard_problem set status = 'rejected', reason = left(txt, 400), on_word_of = w, decided_by = auth.uid(), decided_at = now() where id = h.id;
  elsif p_choice = 'reset' then
    update heard_problem set status = 'heard', reason = '', on_word_of = '', decided_by = null, decided_at = null where id = h.id and status = 'rejected';
  elsif p_choice = 'adopt' then
    if h.pain_point_id is not null then raise exception 'this problem already sits under a pain point'; end if;
    if length(txt) < 8 or length(txt) > 120 then raise exception 'give the new pain point a name of 8 to 120 characters'; end if;
    sl := left(btrim(regexp_replace(lower(txt), '[^a-z0-9]+', '-', 'g'), '-'), 60);
    if exists (select 1 from pain_point where tenant_id = h.tenant_id and slug = sl) then raise exception 'a pain point with that name already exists'; end if;
    insert into pain_point (tenant_id, slug, name, description, status) values (h.tenant_id, sl, txt, h.problem, 'active') returning id into pid;
    update heard_problem set pain_point_id = pid, status = 'adopted', on_word_of = w, decided_by = auth.uid(), decided_at = now() where id = h.id;
    update thread t set pain_point_id = pid where t.tenant_id = h.tenant_id and t.pain_point_id is null and t.id in (select thread_id from thread_problem where problem_id = h.id);
  else
    raise exception 'choose reject, adopt or reset';
  end if;
  return (select status from heard_problem where id = h.id);
end $$;
revoke all on function heard_problems(uuid), decide_heard_problem(uuid, text, text, text) from public, anon;
grant execute on function heard_problems(uuid), decide_heard_problem(uuid, text, text, text) to authenticated;
