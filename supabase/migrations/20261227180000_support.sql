-- 20261227180000_support.sql -- Support: a question from a Help page, an immediate answer drawn from the manual, and a
-- ticket for a person when that answer does not settle it. tools/support.py writes the answer and sends the alert.

create table platform_admin (user_id uuid primary key, added_at timestamptz not null default now());   -- who runs VeroContext itself
alter table platform_admin enable row level security;

create function is_platform_admin() returns boolean language sql stable security definer set search_path = public as
$$ select exists (select 1 from platform_admin where user_id = auth.uid()) $$;

create sequence support_ref start 1001;
create table support_ticket (
  id           uuid primary key default gen_random_uuid(),
  ref          integer not null unique default nextval('support_ref'),
  user_id      uuid not null,
  user_email   text not null default '',
  tenant_id    uuid references tenant (id) on delete set null,
  company      text not null default '',
  page         text not null default '' check (length(page) <= 80),           -- the Help page it was asked from
  question     text not null check (length(btrim(question)) between 5 and 2000),
  ai_status    text not null default 'waiting' check (ai_status in ('waiting', 'answered', 'failed')),
  ai_answer    text not null default '',
  -- answered: the automatic answer was given and nobody has asked for more.   open: a person is needed.
  -- resolved: the asker said the answer settled it.   closed: support closed it.
  status       text not null default 'answered' check (status in ('answered', 'open', 'resolved', 'closed')),
  opened_at    timestamptz,
  alerted_at   timestamptz,
  closed_at    timestamptz,
  closed_by    uuid,
  note         text not null default '',
  created_at   timestamptz not null default now()
);
create index support_ticket_todo on support_ticket (status, created_at);
alter table support_ticket enable row level security;
create policy support_ticket_read on support_ticket for select using (user_id = auth.uid() or is_platform_admin());

create function ask_support(p_tenant uuid, p_page text, p_question text) returns uuid language plpgsql security definer set search_path = public as $$
declare u uuid := auth.uid(); q text := btrim(coalesce(p_question, '')); rid uuid; co text := '';
begin
  if u is null then
    raise exception 'sign in to ask a question';
  end if;
  if length(q) < 5 or length(q) > 2000 then
    raise exception 'write your question in a sentence or two, up to 2,000 characters';
  end if;
  if p_tenant is not null then
    if p_tenant not in (select my_tenants()) then
      raise exception 'that is not your company';
    end if;
    select name into co from tenant where id = p_tenant;
  end if;
  if (select count(*) from support_ticket where user_id = u and created_at > now() - interval '1 day') >= 15 then
    raise exception 'you have asked 15 questions today, which is the limit; your open questions are with support';
  end if;
  insert into support_ticket (user_id, user_email, tenant_id, company, page, question)
    values (u, coalesce((select email from auth.users where id = u), ''), p_tenant, coalesce(co, ''), left(coalesce(p_page, ''), 80), q) returning id into rid;
  return rid;
end $$;

-- The asker's own verdict on the automatic answer.
create function settle_support(p_ticket uuid, p_resolved boolean) returns text language plpgsql security definer set search_path = public as $$
declare t support_ticket;
begin
  select * into t from support_ticket where id = p_ticket and user_id = auth.uid() for update;
  if not found then
    raise exception 'that question is not yours';
  end if;
  if t.status in ('open', 'closed') then
    return t.status;
  end if;
  if p_resolved then
    update support_ticket set status = 'resolved', closed_at = now() where id = t.id;
    return 'resolved';
  end if;
  update support_ticket set status = 'open', opened_at = now(), closed_at = null where id = t.id;
  return 'open';
end $$;

create function support_tickets(p_status text default 'open')
returns table (id uuid, ref integer, status text, user_email text, company text, page text, question text, ai_status text, ai_answer text,
               created_at timestamptz, opened_at timestamptz, alerted_at timestamptz, closed_at timestamptz, note text)
language plpgsql stable security definer set search_path = public as $$
begin
  if not is_platform_admin() then
    raise exception 'this is for VeroContext support only';
  end if;
  return query select t.id, t.ref, t.status, t.user_email, t.company, t.page, t.question, t.ai_status, t.ai_answer, t.created_at, t.opened_at, t.alerted_at, t.closed_at, t.note
    from support_ticket t where t.status = p_status order by coalesce(t.opened_at, t.created_at) desc limit 300;
end $$;

create function support_counts() returns jsonb language plpgsql stable security definer set search_path = public as $$
begin
  if not is_platform_admin() then
    return null;
  end if;
  return (select jsonb_build_object('open', count(*) filter (where status = 'open'), 'answered', count(*) filter (where status = 'answered'),
                                    'resolved', count(*) filter (where status = 'resolved'), 'closed', count(*) filter (where status = 'closed')) from support_ticket);
end $$;

create function close_support_ticket(p_ticket uuid, p_close boolean, p_note text default '') returns void language plpgsql security definer set search_path = public as $$
begin
  if not is_platform_admin() then
    raise exception 'this is for VeroContext support only';
  end if;
  if p_close then
    update support_ticket set status = 'closed', closed_at = now(), closed_by = auth.uid(), note = left(btrim(coalesce(p_note, '')), 1000) where id = p_ticket;
  else
    update support_ticket set status = 'open', opened_at = coalesce(opened_at, now()), closed_at = null, closed_by = null where id = p_ticket;
  end if;
end $$;

revoke execute on function is_platform_admin(), ask_support(uuid, text, text), settle_support(uuid, boolean), support_tickets(text), support_counts(), close_support_ticket(uuid, boolean, text) from public, anon;
grant  execute on function is_platform_admin(), ask_support(uuid, text, text), settle_support(uuid, boolean), support_tickets(text), support_counts(), close_support_ticket(uuid, boolean, text) to authenticated;
