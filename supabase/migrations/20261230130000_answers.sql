-- Item 8: what AI assistants say about a company's facts, measured before and after its pages go up.
-- A question is chosen from a fact: how much it matters if an assistant gets it wrong, and how many people ask.
create table if not exists answer_question (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references tenant(id) on delete cascade,
  cohort int not null default 1,                       -- a frozen set. New questions make a new cohort; an old one is never edited.
  kind text not null check (kind in ('fact','category')),   -- fact: names the product, has a right answer. category: no brand, are we named at all.
  question text not null,
  entity_id uuid references entity(id) on delete set null,
  fact_id uuid references fact(id) on delete set null,
  expected text not null default '',                   -- the fact as it stood when the question was frozen
  importance int,                                      -- 1 to 5: the harm or wrong purchase if an assistant gets this wrong
  importance_why text not null default '',
  search_query text not null default '',
  search_volume int,                                   -- monthly searches for that query in the company's country; null = none reported
  product_volume int,                                  -- monthly searches for the product's own name
  heard int not null default 0,                        -- public conversations where the problem this fact answers was heard
  score numeric not null default 0,
  frozen_at timestamptz not null default now(),
  unique (tenant_id, cohort, question)
);
create table if not exists answer_run (
  id bigint generated always as identity primary key,
  tenant_id uuid not null references tenant(id) on delete cascade,
  question_id uuid not null references answer_question(id) on delete cascade,
  engine text not null,
  model text not null default '',
  locale text not null default '',
  asked_at timestamptz not null default now(),
  answer text not null default '',
  sources jsonb not null default '[]',
  verdict text check (verdict in ('right','wrong','absent','no_answer')),
  verdict_note text not null default '',
  named boolean,                                       -- the company or the product is named in the answer
  cited boolean,                                       -- a page on the company's own site is among the sources
  cost_usd numeric not null default 0
);
create index if not exists answer_run_q on answer_run (question_id, engine, asked_at);
alter table answer_question enable row level security;
alter table answer_run enable row level security;
drop policy if exists answer_question_read on answer_question;
drop policy if exists answer_run_read on answer_run;
create policy answer_question_read on answer_question for select using (tenant_id in (select my_tenants()));
create policy answer_run_read on answer_run for select using (tenant_id in (select my_tenants()));
grant select on answer_question, answer_run to authenticated;

create or replace function answer_summary(t uuid) returns jsonb language sql stable security definer set search_path = public as $$
  select case when t in (select my_tenants()) then jsonb_build_object(
    'questions', (select coalesce(jsonb_agg(jsonb_build_object(
        'id', q.id, 'cohort', q.cohort, 'kind', q.kind, 'question', q.question, 'product', e.name, 'expected', q.expected,
        'importance', q.importance, 'why', q.importance_why, 'search_query', q.search_query, 'search_volume', q.search_volume,
        'product_volume', q.product_volume, 'heard', q.heard, 'score', q.score, 'frozen_at', q.frozen_at,
        'published_at', (select a.placed_at from article a where a.entity_id = q.entity_id and a.slug like 'ctx-product-%' limit 1),
        'engines', (select coalesce(jsonb_object_agg(x.engine, x.j), '{}'::jsonb) from (
            select r.engine, jsonb_build_object('n', count(*), 'right', count(*) filter (where r.verdict = 'right'), 'wrong', count(*) filter (where r.verdict = 'wrong'),
                   'absent', count(*) filter (where r.verdict in ('absent','no_answer')), 'named', count(*) filter (where r.named), 'cited', count(*) filter (where r.cited),
                   'last', max(r.asked_at),
                   'last_wrong', (select jsonb_build_object('note', w.verdict_note, 'answer', left(w.answer, 700), 'at', w.asked_at) from answer_run w where w.question_id = q.id and w.engine = r.engine and w.verdict = 'wrong' order by w.asked_at desc limit 1)) j
              from answer_run r where r.question_id = q.id group by r.engine) x)
      ) order by q.score desc), '[]'::jsonb) from answer_question q left join entity e on e.id = q.entity_id
      where q.tenant_id = t and q.cohort = (select max(cohort) from answer_question where tenant_id = t)),
    'first_run', (select min(asked_at) from answer_run where tenant_id = t),
    'last_run', (select max(asked_at) from answer_run where tenant_id = t),
    'days', (select count(distinct asked_at::date) from answer_run where tenant_id = t))
  end
$$;
revoke all on function answer_summary(uuid) from public, anon;
grant execute on function answer_summary(uuid) to authenticated;
