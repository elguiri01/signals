-- A forum that turns automated readers away cannot be read by us, and five of the first client's eight main forums
-- do. The person who opens the conversation is a normal visitor there. This lets them hand us what the page says:
-- pasted, or sent by a bookmark button from their own browser. The text is material for sorting, like any page text.
alter table thread add column if not exists read_by uuid, add column if not exists read_at timestamptz;

create or replace function supply_thread_text(p_thread uuid, p_text text, p_dates text[] default '{}') returns jsonb
language plpgsql security definer set search_path = public as $$
declare th thread; clean text; pos int; d date; d1 date; d2 date; x text; shut boolean;
begin
  select * into th from thread where id = p_thread;
  if th.id is null or th.tenant_id not in (select my_tenants()) then raise exception 'not your company'; end if;
  clean := left(btrim(regexp_replace(regexp_replace(coalesce(p_text, ''), '[ \t\r\f\v]+', ' ', 'g'), '(\s*\n\s*)+', E'\n', 'g')), 40000);
  if length(clean) < 300 then raise exception 'That is too short to be the conversation. Copy the whole page.'; end if;
  if length(clean) < 900 and clean ~* '(just a moment|verify you are human|human verification|access denied)' then
    raise exception 'That is the forum''s checking page, not the conversation. Wait for the conversation to show, then try again.';
  end if;
  pos := position(lower(left(btrim(coalesce(th.title, '')), 30)) in lower(clean));   -- start at the title, past the menus
  if pos is null or pos < 1 or length(btrim(coalesce(th.title, ''))) < 8 or length(clean) - pos < 300 then pos := 1; end if;
  foreach x in array (coalesce(p_dates, '{}'::text[]))[1:400] loop
    begin
      d := left(x, 10)::date;
      if d between date '2000-01-01' and current_date then
        d1 := least(coalesce(d1, d), d); d2 := greatest(coalesce(d2, d), d);
      end if;
    exception when others then null;
    end;
  end loop;
  shut := clean ~* '(not open for further replies|thread (is )?(closed|locked)|this (discussion|topic) (has been|is) closed|closed to new replies)';
  update thread set excerpt = substr(clean, pos, 2600), basis = 'page', fetch_note = 'read in a person''s browser', read_by = auth.uid(), read_at = now(),
         first_post = coalesce(d1, first_post), last_post = coalesce(d2, last_post), locked = shut,
         label = null, extracted_at = null, screen_version = null, triaged_at = null     -- sorted again from the real text in the next run
   where id = p_thread;
  return jsonb_build_object('ok', true, 'chars', length(substr(clean, pos, 2600)), 'last_post', coalesce(d2, th.last_post), 'closed', shut);
end $$;
revoke all on function supply_thread_text(uuid, text, text[]) from public, anon;
grant execute on function supply_thread_text(uuid, text, text[]) to authenticated;

drop function forum_list(uuid);
create function forum_list(p_tenant uuid) returns table (
  id uuid, url text, title text, place text, question text, pain text, theme text, theme_slug text, last_post date, closed boolean,
  flags text[], found_by text, verdict text, drop_reason text, products text[], has_rules boolean, rules_status text,
  mark text, mark_reason text, mark_note text, marked_at timestamptz, basis text, fetch_note text, read_at timestamptz
) language plpgsql stable security definer set search_path = public as $$
begin
  if p_tenant not in (select my_tenants()) then
    raise exception 'not your company';
  end if;
  return query
    select t.id, t.url, t.title, c.place, t.question, t.pain, coalesce(p.name, t.pain_note), p.slug, t.last_post, t.closed,
           t.flags, t.found_by, t.verdict::text, t.drop_reason, t.names, c.rules is not null, coalesce(c.rules->>'stance', ''),
           m.status::text, coalesce(m.reason, ''), coalesce(m.note, ''), m.marked_at, t.basis, coalesce(t.fetch_note, ''), t.read_at
      from thread t join community c on c.id = t.community_id
      left join pain_point p on p.id = t.pain_point_id
      left join mark m on m.tenant_id = t.tenant_id and m.thread_id = t.id
     where t.tenant_id = p_tenant and t.listed
     order by t.last_post desc nulls last limit 5000;
end $$;
revoke execute on function forum_list(uuid) from public, anon;
grant  execute on function forum_list(uuid) to authenticated;
