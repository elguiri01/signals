-- Competitor by topic: a topic on each no-brand question, and one agreed name for each company an answer recommends.
alter table answer_question add column if not exists topic text not null default '';
create table if not exists answer_brand (
  tenant_id uuid not null references tenant(id) on delete cascade,
  raw text not null,            -- the name as an answer wrote it, lower case
  name text not null,           -- the company or brand it belongs to
  kind text not null default 'maker' check (kind in ('maker','seller','other')),   -- other: not a company (a product type, a public body)
  created_at timestamptz not null default now(),
  primary key (tenant_id, raw));
alter table answer_brand enable row level security;   -- read only through prompt_tracking()

create or replace function prompt_tracking(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  with co as (select max(cohort) c from answer_question where tenant_id = t),
  r as (select r.*, q.kind, q.topic, r.asked_at::date d from answer_run r join answer_question q on q.id = r.question_id, co where r.tenant_id = t and q.cohort = co.c)
  select case when t in (select my_tenants()) then jsonb_build_object(
    'domain', (select regexp_replace(lower(config->>'domain'), '^www\.', '') from source where tenant_id = t and kind = 'website' limit 1),
    'cohort', (select c from co), 'frozen_at', (select min(frozen_at) from answer_question, co where tenant_id = t and cohort = co.c),
    'days', (select count(distinct d) from r), 'first_run', (select min(asked_at) from r), 'last_run', (select max(asked_at) from r),
    'series', (select coalesce(jsonb_agg(x order by x->>'d', x->>'engine'), '[]'::jsonb) from (
        select jsonb_build_object('d', d, 'engine', engine, 'model', max(model),
          'n', count(*) filter (where kind = 'fact' and verdict in ('right','wrong','absent')), 'right', count(*) filter (where verdict = 'right'), 'wrong', count(*) filter (where verdict = 'wrong'),
          'absent', count(*) filter (where verdict = 'absent'), 'failed', count(*) filter (where answer = ''),
          'cat_n', count(*) filter (where kind = 'category' and answer <> ''), 'cat_named', count(*) filter (where kind = 'category' and named),
          'with_sources', count(*) filter (where jsonb_array_length(sources) > 0), 'cited', count(*) filter (where cited)) x
        from r group by d, engine) s),
    'questions', (select coalesce(jsonb_agg(jsonb_build_object(
        'id', q.id, 'kind', q.kind, 'question', q.question, 'product', e.name, 'expected', q.expected, 'importance', q.importance, 'why', q.importance_why,
        'search_query', q.search_query, 'search_volume', q.search_volume, 'heard', q.heard, 'score', q.score, 'placed_at', pl.placed_at,
        'cells', (select coalesce(jsonb_object_agg(x.engine, x.j), '{}'::jsonb) from (
            select rr.engine, jsonb_build_object('n', count(*), 'right', count(*) filter (where rr.verdict = 'right'), 'wrong', count(*) filter (where rr.verdict = 'wrong'),
                'absent', count(*) filter (where rr.verdict = 'absent'), 'failed', count(*) filter (where rr.answer = ''), 'named', count(*) filter (where rr.named), 'cited', count(*) filter (where rr.cited),
                'runs', jsonb_agg(jsonb_build_object('d', rr.d, 'v', coalesce(rr.verdict, case when rr.named then 'named' else 'not_named' end), 'note', rr.verdict_note,
                                  'answer', left(rr.answer, 900), 'first', rr.brands->>0, 'sources', (select coalesce(jsonb_agg(u), '[]'::jsonb) from (select u from jsonb_array_elements_text(rr.sources) u limit 5) z)) order by rr.asked_at)) j
            from r rr where rr.question_id = q.id group by rr.engine) x)
      ) order by q.kind desc, q.score desc), '[]'::jsonb)
      from answer_question q left join entity e on e.id = q.entity_id
      left join lateral (select max(a.placed_at) placed_at from article a where a.entity_id = q.entity_id and a.slug like 'ctx-product-%') pl on true, co
      where q.tenant_id = t and q.cohort = co.c),
    'sources', (select coalesce(jsonb_agg(x order by (x->>'answers')::int desc), '[]'::jsonb) from (
        select jsonb_build_object('host', h, 'answers', count(distinct id), 'engines', count(distinct engine)) x
        from (select r.id, r.engine, regexp_replace(lower(substring(u from '^https?://([^/?#]+)')), '^www\.', '') h from r, jsonb_array_elements_text(r.sources) u) s
        where h is not null and h <> '' group by h order by count(distinct id) desc limit 40) z),
    'answers_with_sources', (select count(*) from r where jsonb_array_length(sources) > 0),
    'brands', (select coalesce(jsonb_agg(x order by (x->>'answers')::int desc), '[]'::jsonb) from (
        select jsonb_build_object('name', b.name, 'kind', max(b.kind), 'answers', count(distinct b.id), 'first', count(distinct b.id) filter (where b.pos = 1)) x
        from (select r.id, coalesce(ab.name, n.name) name, coalesce(ab.kind, '') kind, n.pos from r, jsonb_array_elements_text(r.brands) with ordinality n(name, pos)
              left join answer_brand ab on ab.tenant_id = t and ab.raw = lower(n.name) where r.kind = 'category' and coalesce(ab.kind, '') <> 'other') b
        group by b.name order by count(distinct b.id) desc limit 25) z),
    'cat_answers', (select coalesce(jsonb_agg(jsonb_build_object('t', r.topic, 'e', r.engine, 'y', r.named,
        'b', (select coalesce(jsonb_agg(distinct coalesce(ab.name, n.name)), '[]'::jsonb) from jsonb_array_elements_text(r.brands) n(name)
              left join answer_brand ab on ab.tenant_id = t and ab.raw = lower(n.name) where coalesce(ab.kind, '') <> 'other'))), '[]'::jsonb)
        from r where r.kind = 'category' and r.answer <> ''),
    'category_answers', (select count(*) from r where kind = 'category' and answer <> ''))
  end
$$;
revoke all on function prompt_tracking(uuid) from public, anon;
grant execute on function prompt_tracking(uuid) to authenticated;
