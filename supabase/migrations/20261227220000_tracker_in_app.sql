-- 1. A person can challenge a customer problem we wrote against a product.
--    proposed   written by us, nobody has looked
--    confirmed  a person says this is a real problem their customers have
--    reworded   a person replaced our wording with theirs (ours is kept in original_pain)
--    rejected   a person says this is not a problem their customers have; it is not used anywhere and not written again
alter table product_point
  add column status        text not null default 'proposed' check (status in ('proposed', 'confirmed', 'reworded', 'rejected')),
  add column original_pain text,
  add column reason        text not null default '',
  add column on_word_of    text not null default '',
  add column decided_by    uuid references auth.users(id),
  add column decided_at    timestamptz,
  add constraint product_point_decided check (status = 'proposed' or decided_by is not null);

create function decide_product_point(p_point uuid, p_choice text, p_text text default '', p_on_word_of text default '')
returns text language plpgsql security definer set search_path = public as $$
declare
  pt  product_point;
  who text;
  txt text := btrim(coalesce(p_text, ''));
begin
  select * into pt from product_point where id = p_point;
  if pt.id is null then
    raise exception 'that row was not found';
  end if;
  who := case when exists (select 1 from member m where m.tenant_id = pt.tenant_id and m.user_id = auth.uid()) then 'member'
              when is_agency_person(pt.tenant_id, auth.uid()) then 'agency' end;
  if who is null then
    raise exception 'only someone at the company, or its agency, can decide this';
  end if;
  if who = 'agency' and p_choice <> 'reset' and btrim(coalesce(p_on_word_of, '')) = '' then
    raise exception 'say on whose word at the company you are recording this';
  end if;
  if p_choice = 'confirm' then
    update product_point set status = 'confirmed', reason = '', on_word_of = btrim(coalesce(p_on_word_of, '')), decided_by = auth.uid(), decided_at = now() where id = p_point;
  elsif p_choice = 'reword' then
    if length(txt) < 8 or length(txt) > 160 then
      raise exception 'write the problem as your customers would say it, in 8 to 160 characters';
    end if;
    update product_point set status = 'reworded', original_pain = coalesce(original_pain, pain), pain = txt, reason = '',
           on_word_of = btrim(coalesce(p_on_word_of, '')), decided_by = auth.uid(), decided_at = now() where id = p_point;
  elsif p_choice = 'reject' then
    update product_point set status = 'rejected', reason = left(txt, 400), on_word_of = btrim(coalesce(p_on_word_of, '')), decided_by = auth.uid(), decided_at = now() where id = p_point;
  elsif p_choice = 'reset' then
    update product_point set status = 'proposed', pain = coalesce(original_pain, pain), original_pain = null, reason = '', on_word_of = '', decided_by = null, decided_at = null where id = p_point;
  else
    raise exception 'choose confirm, reword, reject or reset';
  end if;
  return (select status from product_point where id = p_point);
end $$;
revoke execute on function decide_product_point(uuid, text, text, text) from public, anon;
grant  execute on function decide_product_point(uuid, text, text, text) to authenticated;

-- 2. The forum list moves into the app. A conversation carries why it is worth a look, which search found it, and
--    whether the tracker still lists it. A community carries the summary of its posting rules.
alter table thread
  add column flags      text[] not null default '{}',
  add column found_by   text not null default '',
  add column listed     boolean not null default true,
  add column pain_note  text not null default '';
alter table community
  add column rules jsonb;
create index thread_list on thread (tenant_id, listed, verdict);

create function forum_list(p_tenant uuid) returns table (
  id uuid, url text, title text, place text, question text, pain text, theme text, theme_slug text, last_post date, closed boolean,
  flags text[], found_by text, verdict text, drop_reason text, products text[], has_rules boolean, rules_status text,
  mark text, mark_reason text, mark_note text, marked_at timestamptz
) language plpgsql stable security definer set search_path = public as $$
begin
  if p_tenant not in (select my_tenants()) then
    raise exception 'not your company';
  end if;
  return query
    select t.id, t.url, t.title, c.place, t.question, t.pain, coalesce(p.name, t.pain_note), p.slug, t.last_post, t.closed,
           t.flags, t.found_by, t.verdict::text, t.drop_reason,
           array(select e.name from thread_entity te join entity e on e.id = te.entity_id where te.thread_id = t.id and te.tenant_id = t.tenant_id order by e.name limit 5),
           c.rules is not null, coalesce(c.rules->>'status', ''),
           m.status::text, coalesce(m.reason, ''), coalesce(m.note, ''), m.marked_at
      from thread t join community c on c.id = t.community_id
      left join pain_point p on p.id = t.pain_point_id
      left join mark m on m.tenant_id = t.tenant_id and m.thread_id = t.id
     where t.tenant_id = p_tenant and t.listed
     order by t.last_post desc nulls last limit 5000;
end $$;
revoke execute on function forum_list(uuid) from public, anon;
grant  execute on function forum_list(uuid) to authenticated;
