-- Totals must survive a company leaving, in the open months too (30 December 2026).
-- The open months (this one and last) are rebuilt each day from detail, so a company removed mid-month would have
-- dropped out of them at the next build. Before a company's rows go, its counts for the open months are added to
-- learn_total_left: counts only, no company id. Every build adds them back. Closed months were already never rebuilt.

create or replace function learn_cells(p_since date, p_only uuid default null)
returns table (period date, grain text, trade text, assistant text, fact_kind text, cause text, answers bigint, wrong bigint, missing bigint, correct bigint, unscored bigint, companies bigint)
language sql stable security definer set search_path = public as $$
  with b as (
    select date_trunc('month', r.asked_at)::date p, r.tenant_id tid, coalesce(t.trade, 'untagged') tr, r.engine eng,
           case when q.kind <> 'fact' then 'not_a_fact_question' else coalesce((select k.value from learn_tag_now k where k.subject = 'answer_question' and k.subject_id = q.id::text and k.tag = 'fact_kind'), 'untagged') end fk,
           coalesce((select k.value from learn_tag_now k where k.subject = 'answer_run' and k.subject_id = r.id::text and k.tag = 'verdict'), r.verdict, 'unscored') v,
           coalesce((select k.value from learn_tag_now k where k.subject = 'answer_run' and k.subject_id = r.id::text and k.tag = 'cause'), 'untagged') ca
      from answer_run r join answer_question q on q.id = r.question_id join tenant t on t.id = r.tenant_id
     where r.asked_at >= p_since and learn_counts(r.tenant_id) and (p_only is null or r.tenant_id = p_only))
  select p, g.grain, case when g.grain = 'trade' then tr else '' end, case when g.grain in ('assistant', 'assistant_fact_kind') then eng else '' end,
         case when g.grain in ('fact_kind', 'assistant_fact_kind') then fk else '' end, '',
         count(*), count(*) filter (where v = 'wrong'), count(*) filter (where v in ('absent', 'no_answer')), count(*) filter (where v = 'right'), count(*) filter (where v = 'unscored'), count(distinct tid)
    from b cross join (values ('all'), ('assistant'), ('trade'), ('fact_kind'), ('assistant_fact_kind')) g(grain) group by 1, 2, 3, 4, 5
  union all
  select p, 'cause', '', '', '', ca, count(*), count(*) filter (where v = 'wrong'), count(*) filter (where v in ('absent', 'no_answer')), 0, 0, count(distinct tid)
    from b where v in ('wrong', 'absent', 'no_answer') group by 1, 6
$$;
revoke all on function learn_cells(date, uuid) from public, anon, authenticated;

create table learn_total_left (like learn_total including defaults including constraints, primary key (period, grain, trade, assistant, fact_kind, cause));
alter table learn_total_left enable row level security;
revoke all on learn_total_left from anon, authenticated;
grant select on learn_total_left to authenticated;
create policy learn_total_left_operator on learn_total_left for select to authenticated using (is_platform_admin());

create or replace function learn_on_company_leaving() returns trigger language plpgsql security definer set search_path = public as $$
begin
  begin
    if learn_counts(old.id) then
      insert into learn_total_left as l (period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies)
        select c.period, c.grain, c.trade, c.assistant, c.fact_kind, c.cause, c.answers, c.wrong, c.missing, c.correct, c.unscored, c.companies
          from learn_cells((date_trunc('month', now()) - interval '1 month')::date, old.id) c
      on conflict (period, grain, trade, assistant, fact_kind, cause) do update
        set answers = l.answers + excluded.answers, wrong = l.wrong + excluded.wrong, missing = l.missing + excluded.missing, correct = l.correct + excluded.correct,
            unscored = l.unscored + excluded.unscored, companies = l.companies + excluded.companies, built_at = now();
    end if;
  exception when others then null; end;                     -- recording must never stop a company being removed
  return old;
end $$;
create trigger learn_company_leaving before delete on tenant for each row execute function learn_on_company_leaving();

create or replace function learn_totals_build(p_all boolean default false) returns jsonb language plpgsql security definer set search_path = public as $$
declare since date := case when p_all then date '2000-01-01' else (date_trunc('month', now()) - interval '1 month')::date end; n_cells int; n_ans int; n_co int; n_per int; seen int;
begin
  if auth.uid() is not null and not is_platform_admin() then raise exception 'only the operator can build the totals'; end if;
  seen := learn_replies_seen();
  delete from learn_total where period >= since;
  insert into learn_total (period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies)
    select x.period, x.grain, x.trade, x.assistant, x.fact_kind, x.cause, sum(x.answers), sum(x.wrong), sum(x.missing), sum(x.correct), sum(x.unscored), sum(x.companies)
      from (select * from learn_cells(since)
            union all
            select period, grain, trade, assistant, fact_kind, cause, answers, wrong, missing, correct, unscored, companies from learn_total_left where period >= since) x
     group by 1, 2, 3, 4, 5, 6;
  insert into forum_trade (forum_key, trade)
    select distinct fr.key, t.trade from community c join tenant t on t.id = c.tenant_id join forum_rules fr on fr.place = c.place
     where t.trade is not null and learn_counts(t.id) and exists (select 1 from thread th where th.community_id = c.id and th.listed)
    on conflict (forum_key, trade) do update set last_seen = current_date;
  select count(*), count(distinct period) into n_cells, n_per from learn_total where period >= since;
  select coalesce(sum(answers), 0), coalesce(max(companies), 0) into n_ans, n_co from learn_total where period >= since and grain = 'all';
  insert into learn_total_run (periods, cells, answers, companies, replies_seen) values (n_per, n_cells, n_ans, n_co, seen);
  return jsonb_build_object('periods', n_per, 'cells', n_cells, 'answers', n_ans, 'companies', n_co, 'replies_seen', seen);
end $$;
