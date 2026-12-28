-- A client's first page (status and things to do), and prompt tracking as a page of its own with its history.
alter table answer_run add column if not exists brands jsonb not null default '[]';   -- names recommended in the answer, in the order given

create or replace function dashboard(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then jsonb_build_object(
    'documents', (select count(*) from document where tenant_id = t and gone_at is null),
    'last_scan', (select max(last_run_at) from source where tenant_id = t and kind = 'website'),
    'unread', (select count(*) from document where tenant_id = t and gone_at is null and analysed_at is null),
    'facts_stand', (select count(*) from fact where tenant_id = t and status in ('accepted','verified')),
    'facts_confirmed', (select count(*) from fact where tenant_id = t and status = 'verified'),
    'facts_waiting', (select count(*) from fact where tenant_id = t and status = 'draft'),
    'contradictions', (select count(*) from fact_conflict where tenant_id = t and resolved_at is null),
    'external', (select count(*) from external_conflict where tenant_id = t and status = 'open'),
    'versions', (select count(*) from document_version where tenant_id = t and status = 'open'),
    'problems', (select count(*) from product_point where tenant_id = t and status = 'proposed'),
    'pages', (select count(*) from article where tenant_id = t and slug like 'ctx-product-%'),
    'pages_unapproved', (select count(*) from article where tenant_id = t and slug like 'ctx-%' and approved_md is null),
    'pages_newer', (select count(*) from article where tenant_id = t and slug like 'ctx-%' and approved_md is not null and approved_md is distinct from body_md),
    'pages_not_placed', (select count(*) from article where tenant_id = t and slug like 'ctx-%' and approved_md is not null and placed_at is null),
    'pages_placed', (select count(*) from article where tenant_id = t and slug like 'ctx-%' and placed_at is not null),
    'pages_waiting', (select count(*) from article where tenant_id = t and slug like 'ctx-%' and dirty_at is not null),
    'setup', (select count(*) from setup_step where tenant_id = t and state = 'proposed'),
    'threads_open', (select count(*) from thread where tenant_id = t and listed and not closed and (verdict is null or verdict = 'keep')),
    'threads_new', (select count(*) from thread where tenant_id = t and listed and not closed and (verdict is null or verdict = 'keep') and first_seen > now() - interval '7 days'),
    'answers', (select jsonb_build_object('n', count(*) filter (where q.kind = 'fact' and r.verdict is not null), 'wrong', count(*) filter (where r.verdict = 'wrong'),
                  'right', count(*) filter (where r.verdict = 'right'), 'days', count(distinct r.asked_at::date), 'last', max(r.asked_at),
                  'cat_n', count(*) filter (where q.kind = 'category' and r.answer <> ''), 'cat_named', count(*) filter (where q.kind = 'category' and r.named))
                from answer_run r join answer_question q on q.id = r.question_id where r.tenant_id = t and q.cohort = (select max(cohort) from answer_question where tenant_id = t)))
  end
$$;
revoke all on function dashboard(uuid) from public, anon;
grant execute on function dashboard(uuid) to authenticated;

create or replace function prompt_tracking(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  with co as (select max(cohort) c from answer_question where tenant_id = t),
  r as (select r.*, q.kind, r.asked_at::date d from answer_run r join answer_question q on q.id = r.question_id, co where r.tenant_id = t and q.cohort = co.c)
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
        select jsonb_build_object('name', max(b.name), 'answers', count(distinct b.id), 'first', count(distinct b.id) filter (where b.pos = 1)) x
        from (select r.id, n.name, n.pos from r, jsonb_array_elements_text(r.brands) with ordinality n(name, pos) where r.kind = 'category') b
        group by lower(b.name) order by count(distinct b.id) desc limit 25) z),
    'category_answers', (select count(*) from r where kind = 'category' and answer <> ''))
  end
$$;
revoke all on function prompt_tracking(uuid) from public, anon;
grant execute on function prompt_tracking(uuid) to authenticated;
