-- answer_summary: split each engine's answers into before and after the day the company put that product's page on its website.
create or replace function answer_summary(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then jsonb_build_object(
    'questions', (select coalesce(jsonb_agg(jsonb_build_object(
        'id', q.id, 'cohort', q.cohort, 'kind', q.kind, 'question', q.question, 'product', e.name, 'expected', q.expected,
        'importance', q.importance, 'why', q.importance_why, 'search_query', q.search_query, 'search_volume', q.search_volume,
        'product_volume', q.product_volume, 'heard', q.heard, 'score', q.score, 'frozen_at', q.frozen_at, 'placed_at', pl.placed_at,
        'engines', (select coalesce(jsonb_object_agg(x.engine, x.j), '{}'::jsonb) from (
            select r.engine, jsonb_build_object('n', count(*), 'right', count(*) filter (where r.verdict = 'right'), 'wrong', count(*) filter (where r.verdict = 'wrong'),
                   'absent', count(*) filter (where r.verdict in ('absent','no_answer')), 'named', count(*) filter (where r.named), 'cited', count(*) filter (where r.cited),
                   'n_after', count(*) filter (where r.asked_at > pl.placed_at), 'right_after', count(*) filter (where r.asked_at > pl.placed_at and r.verdict = 'right'),
                   'wrong_after', count(*) filter (where r.asked_at > pl.placed_at and r.verdict = 'wrong'),
                   'last', max(r.asked_at),
                   'last_wrong', (select jsonb_build_object('note', w.verdict_note, 'answer', left(w.answer, 700), 'at', w.asked_at) from answer_run w where w.question_id = q.id and w.engine = r.engine and w.verdict = 'wrong' order by w.asked_at desc limit 1)) j
              from answer_run r where r.question_id = q.id group by r.engine) x)
      ) order by q.kind desc, q.score desc), '[]'::jsonb)
      from answer_question q left join entity e on e.id = q.entity_id
      left join lateral (select max(a.placed_at) placed_at from article a where a.entity_id = q.entity_id and a.slug like 'ctx-product-%') pl on true
      where q.tenant_id = t and q.cohort = (select max(cohort) from answer_question where tenant_id = t)),
    'first_run', (select min(asked_at) from answer_run where tenant_id = t),
    'last_run', (select max(asked_at) from answer_run where tenant_id = t),
    'days', (select count(distinct asked_at::date) from answer_run where tenant_id = t))
  end
$$;
