-- 20261224090000_settle.sql -- settling a contradiction in one step.
--
-- Two documents disagree; someone at the company says which is right. That one decision has five effects
-- (the answer is recorded, the question closes, the losing fact is retired, the winning fact stands, the
-- contradiction is marked settled) and they must all happen or none. So it is one function, not five writes
-- from a browser. It runs with the database's authority but checks the caller first, and every trigger from
-- the accounts migration still applies: the answer carries the caller's own name, and a fact becomes verified
-- only if the caller is allowed to verify.
--
-- p_choice: 'a' or 'b'  that statement is right; the other is retired.
--           'both'      not a contradiction (different variants, or a misreading): both stand as drafts.
--           'neither'   both are wrong; p_note is the right answer and becomes a new fact resting on the answer.

create function resolve_conflict(p_conflict uuid, p_choice text, p_note text default '') returns uuid
language plpgsql security definer set search_path = public as $$
declare
  k fact_conflict; fa fact; fb fact; u uuid := auth.uid(); v_answer uuid; v_new uuid; v_body text;
  v_note text := btrim(coalesce(p_note, '')); v_verify boolean;
begin
  select * into k from fact_conflict where id = p_conflict for update;
  if not found then
    raise exception 'that contradiction does not exist';
  end if;
  if u is null or not member_can(k.tenant_id, u, 'answer') then
    raise exception 'only a person at the company who is allowed to answer can settle a contradiction';
  end if;
  if k.resolved_at is not null then
    raise exception 'that contradiction has already been settled';
  end if;
  if p_choice not in ('a', 'b', 'both', 'neither') then
    raise exception 'choose a, b, both or neither';
  end if;
  if p_choice = 'neither' and v_note = '' then
    raise exception 'say what the right answer is';
  end if;
  if k.question_id is null then
    raise exception 'that contradiction has no question to answer';
  end if;
  select * into fa from fact where tenant_id = k.tenant_id and id = k.fact_a;
  select * into fb from fact where tenant_id = k.tenant_id and id = k.fact_b;
  v_verify := member_can(k.tenant_id, u, 'verify');

  v_body := case p_choice
    when 'a'       then 'Correct: ' || fa.statement || ' Not correct: ' || fb.statement
    when 'b'       then 'Correct: ' || fb.statement || ' Not correct: ' || fa.statement
    when 'both'    then 'Both statements are correct; this is not a contradiction.'
    else                'Neither statement is correct. The right answer: ' || v_note
  end || case when v_note <> '' and p_choice <> 'neither' then ' Note: ' || v_note else '' end;

  insert into answer (tenant_id, question_id, body, answered_by) values (k.tenant_id, k.question_id, v_body, u) returning id into v_answer;
  update question set status = 'answered' where tenant_id = k.tenant_id and id = k.question_id;

  if p_choice in ('a', 'b') then
    update fact set status = 'retired' where id = case p_choice when 'a' then fb.id else fa.id end;
    insert into fact_source (tenant_id, fact_id, answer_id, quote) values (k.tenant_id, case p_choice when 'a' then fa.id else fb.id end, v_answer, left(v_body, 500));
    if v_verify then
      update fact set status = 'verified', verified_by = u, verified_at = now() where id = case p_choice when 'a' then fa.id else fb.id end;
    else
      update fact set status = 'draft' where id = case p_choice when 'a' then fa.id else fb.id end;
    end if;
  elsif p_choice = 'both' then
    update fact set status = 'draft' where id in (fa.id, fb.id) and status = 'disputed';
  else
    update fact set status = 'retired' where id in (fa.id, fb.id);
    insert into fact (tenant_id, entity_id, pain_point_id, statement, attribute, unit)
      values (k.tenant_id, fa.entity_id, fa.pain_point_id, v_note, fa.attribute, fa.unit) returning id into v_new;
    insert into fact_source (tenant_id, fact_id, answer_id, quote) values (k.tenant_id, v_new, v_answer, left(v_note, 500));
    if v_verify then
      update fact set status = 'verified', verified_by = u, verified_at = now() where id = v_new;
    end if;
  end if;

  update fact_conflict set resolved_at = now() where id = k.id;
  return v_answer;
end $$;
revoke execute on function resolve_conflict(uuid, text, text) from public, anon;
grant  execute on function resolve_conflict(uuid, text, text) to authenticated;
