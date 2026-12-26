-- The products, brands and makers a conversation names, as the reader found them. Most are other makers' names that
-- are not in the company's own product list, so they are kept as text beside the links in thread_entity.
alter table thread add column names text[] not null default '{}';
drop function forum_list(uuid);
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
           t.flags, t.found_by, t.verdict::text, t.drop_reason, t.names, c.rules is not null, coalesce(c.rules->>'stance', ''),
           m.status::text, coalesce(m.reason, ''), coalesce(m.note, ''), m.marked_at
      from thread t join community c on c.id = t.community_id
      left join pain_point p on p.id = t.pain_point_id
      left join mark m on m.tenant_id = t.tenant_id and m.thread_id = t.id
     where t.tenant_id = p_tenant and t.listed
     order by t.last_post desc nulls last limit 5000;
end $$;
revoke execute on function forum_list(uuid) from public, anon;
grant  execute on function forum_list(uuid) to authenticated;
