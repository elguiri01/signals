-- Content Planner, second part: more kinds of page are offered than a company will use, a plan grows across builds
-- and is never thinned by one, the head term is chosen from tested candidates, and an accepted page is written.
alter table content_plan drop constraint if exists content_plan_kind_check;
alter table content_plan add constraint content_plan_kind_check check (kind in ('pillar','type','howto','tool','comparison','fitment','safety','setting','explainer','cost','problem'));
alter table content_plan add column if not exists gaps jsonb not null default '[]';        -- questions the company's documents could not answer when the page was written
alter table content_plan add column if not exists written_note text not null default '';   -- what the writer reported
alter table content_cluster add column if not exists head_candidates jsonb not null default '[]';   -- [{term, volume, intent, note}]: the phrases tested for the category

create or replace function content_planner(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then coalesce((select jsonb_agg(jsonb_build_object(
    'id', k.id, 'name', k.name, 'head_term', k.head_term, 'head_volume', k.head_volume, 'head_candidates', k.head_candidates, 'topics', k.topics,
    'products', (select count(*) from content_group g where g.cluster_id = k.id),
    'types', (select coalesce(jsonb_agg(jsonb_build_object('type', x.type, 'n', x.n) order by x.n desc), '[]'::jsonb) from (select g.type, count(*) n from content_group g where g.cluster_id = k.id and g.type <> '' group by 1) x),
    'asked', (select count(*) from answer_run r join answer_question q on q.id = r.question_id where r.tenant_id = t and q.kind = 'category' and q.retired_at is null and r.answer <> '' and r.engine <> 'claude_off' and q.topic = any(k.topics)),
    'named', (select count(*) from answer_run r join answer_question q on q.id = r.question_id where r.tenant_id = t and q.kind = 'category' and q.retired_at is null and r.named and r.engine <> 'claude_off' and q.topic = any(k.topics)),
    'pages', (select coalesce(jsonb_agg(jsonb_build_object('id', p.id, 'kind', p.kind, 'title', p.title, 'owns', p.owns, 'volume', p.volume, 'cpc', p.cpc, 'intent', p.intent, 'intent_note', p.intent_note,
        'products', (select coalesce(jsonb_agg(e.name order by e.name), '[]'::jsonb) from entity e where e.id = any(p.products)), 'questions', p.questions, 'heard', p.heard, 'facts', p.facts,
        'exists_url', p.exists_url, 'why', p.why, 'score', p.score, 'status', p.status, 'reason', p.reason, 'decided_at', p.decided_at, 'gaps', p.gaps, 'written_note', p.written_note,
        'draft', (select jsonb_build_object('title', a.title, 'built_at', a.built_at, 'approved', a.approved_md is not null) from article a where a.id = p.article_id),
        'writing', exists (select 1 from job j where j.tenant_id = t and j.kind = 'plan.write' and j.state in ('queued','running') and j.args->>'page' = p.id::text)) order by p.score desc), '[]'::jsonb)
      from content_plan p where p.cluster_id = k.id)) order by (select count(*) from content_group g where g.cluster_id = k.id) desc)
    from content_cluster k where k.tenant_id = t), '[]'::jsonb) end
$$;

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
  if p_choice = 'write' then                                   -- write it again, from the facts as they stand now
    if p.status not in ('accepted','drafted') then raise exception 'accept the page first'; end if;
    if exists (select 1 from job j where j.tenant_id = p.tenant_id and j.kind = 'plan.write' and j.state in ('queued','running') and j.args->>'page' = p.id::text) then return 'already waiting'; end if;
    insert into job (tenant_id, kind, args, requested_by) values (p.tenant_id, 'plan.write', jsonb_build_object('page', p.id), auth.uid());
    return 'write';
  end if;
  if p.status = 'exists' then raise exception 'this page is already on the site'; end if;
  if p.status = 'drafted' and p_choice <> 'reject' then raise exception 'this page is already written'; end if;
  if p_choice = 'accept' then
    update content_plan set status = 'accepted', reason = left(txt, 300), on_word_of = w, decided_by = auth.uid(), decided_at = now(), updated_at = now() where id = p.id;
    insert into job (tenant_id, kind, args, requested_by) values (p.tenant_id, 'plan.write', jsonb_build_object('page', p.id), auth.uid());
  elsif p_choice = 'reject' then
    if length(txt) < 5 then raise exception 'say why this page is not wanted'; end if;
    update content_plan set status = 'rejected', reason = left(txt, 300), on_word_of = w, decided_by = auth.uid(), decided_at = now(), updated_at = now() where id = p.id;
  elsif p_choice = 'reset' then
    update content_plan set status = 'proposed', reason = '', on_word_of = '', decided_by = null, decided_at = null, updated_at = now() where id = p.id;
  else raise exception 'unknown choice';
  end if;
  return p_choice;
end $$;
