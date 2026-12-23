-- 20261223100000_accounts.sql -- who may do what: agency, company admin, user.
--
-- Three levels (Adrian, 2026-12-23):
--   agency   looks after one or more companies. Its people can do everything in those companies EXCEPT speak
--            for them: they cannot answer a question, verify a fact, approve or publish an article, or be
--            recorded as the person who posted a reply. "Verified by the company" must mean the company.
--   admin    a person at the company who invites and removes its users and sets what each may do.
--   user     a person at the company with four switches: answer, verify, engage, approve.
-- A company may have no agency at all (tenant.agency_id is null): it signed up on its own.
--
-- The rules that matter are triggers, not only policies, so they hold for the droplet's workers and the app
-- server too (the service role skips row-level security, but not triggers).

-- ------------------------------------------------------------------ agency

create table agency (
  id         uuid primary key default gen_random_uuid(),
  slug       text not null unique check (slug ~ '^[a-z0-9-]{2,40}$'),
  name       text not null,
  created_at timestamptz not null default now()
);

create table agency_member (
  agency_id    uuid not null references agency on delete cascade,
  user_id      uuid not null,
  is_admin     boolean not null default false,       -- may invite and remove the agency's own people
  display_name text not null default '',
  email        text not null default '',
  added_at     timestamptz not null default now(),
  primary key (agency_id, user_id)
);
create index agency_member_user on agency_member (user_id);

alter table tenant add column agency_id uuid references agency on delete set null;
create index tenant_agency on tenant (agency_id);

-- ------------------------------------------------------------------ company people: admin, or user with switches

alter table member drop column role;
drop type member_role;
alter table member
  add column is_admin    boolean not null default false,
  add column can_answer  boolean not null default false,   -- answer the questions put to the company
  add column can_verify  boolean not null default false,   -- confirm a draft fact as true
  add column can_engage  boolean not null default false,   -- mark forum threads, work on replies
  add column can_approve boolean not null default false,   -- approve content for publishing
  add column email       text not null default '';
create index member_user on member (user_id);

-- What a named person may do in a company. An admin may do all four.
create function member_can(t uuid, u uuid, perm text) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from member m where m.tenant_id = t and m.user_id = u and (m.is_admin or case perm
    when 'answer'  then m.can_answer
    when 'verify'  then m.can_verify
    when 'engage'  then m.can_engage
    when 'approve' then m.can_approve
    else false end))
$$;

create function is_agency_person(t uuid, u uuid) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from tenant c join agency_member a on a.agency_id = c.agency_id where c.id = t and a.user_id = u)
$$;

-- Nobody is on both sides of the same relationship: an agency's person is never also a member of a company
-- that agency looks after. Without this, the agency rule above could be stepped round by adding oneself.
create function no_dual_role() returns trigger language plpgsql as $$
begin
  if tg_table_name = 'member' then
    if is_agency_person(new.tenant_id, new.user_id) then
      raise exception 'this person belongs to the agency that looks after the company, so cannot also be one of its members';
    end if;
  elsif tg_table_name = 'agency_member' then
    if exists (select 1 from member m join tenant c on c.id = m.tenant_id where c.agency_id = new.agency_id and m.user_id = new.user_id) then
      raise exception 'this person is a member of a company the agency looks after, so cannot also join the agency';
    end if;
  else  -- tenant: being attached to an agency
    if new.agency_id is not null and exists
       (select 1 from member m join agency_member a on a.user_id = m.user_id where m.tenant_id = new.id and a.agency_id = new.agency_id) then
      raise exception 'one of the company''s members belongs to that agency';
    end if;
  end if;
  return new;
end $$;
create trigger member_no_dual        before insert or update of user_id, tenant_id on member        for each row execute function no_dual_role();
create trigger agency_member_no_dual before insert or update of user_id, agency_id on agency_member for each row execute function no_dual_role();
create trigger tenant_no_dual        before insert or update of agency_id on tenant                 for each row execute function no_dual_role();

-- Only the service decides which agency a company belongs to. A signed-in person cannot attach a company to an
-- agency (that would hand its data over) or detach it; that goes through the app, where it can be confirmed.
create function tenant_agency_guard() returns trigger language plpgsql as $$
begin
  if new.agency_id is distinct from old.agency_id and auth.uid() is not null then
    raise exception 'a company''s agency is changed through the service, not directly';
  end if;
  return new;
end $$;
create trigger tenant_agency_guard before update of agency_id on tenant for each row execute function tenant_agency_guard();

-- A company that runs itself keeps at least one admin.
create function keep_an_admin() returns trigger language plpgsql as $$
begin
  if exists (select 1 from tenant c where c.id = old.tenant_id and c.agency_id is null)
     and exists (select 1 from member where tenant_id = old.tenant_id)
     and not exists (select 1 from member where tenant_id = old.tenant_id and is_admin) then
    raise exception 'a company without an agency must keep at least one admin';
  end if;
  return null;
end $$;
create constraint trigger keep_an_admin after delete or update of is_admin on member
  deferrable initially deferred for each row execute function keep_an_admin();

-- ------------------------------------------------------------------ the acts that need a named, permitted person

-- When someone is signed in, the name recorded must be their own. The service (no signed-in user) records the
-- person the app authenticated, and the permission check below still applies to that person.
create function own_name(u uuid) returns void language plpgsql as $$
begin
  if auth.uid() is not null and u is distinct from auth.uid() then
    raise exception 'the person recorded must be the person signed in';
  end if;
end $$;

create function answer_by_permitted() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' or new.answered_by is distinct from old.answered_by or new.body is distinct from old.body then
    perform own_name(new.answered_by);
    if not member_can(new.tenant_id, new.answered_by, 'answer') then
      raise exception 'only a person at the company who is allowed to answer can answer a question';
    end if;
  end if;
  return new;
end $$;
create trigger answer_by_permitted before insert or update on answer for each row execute function answer_by_permitted();

create function fact_verified_by_permitted() returns trigger language plpgsql as $$
begin
  if new.status = 'verified' and (tg_op = 'INSERT' or old.status <> 'verified' or new.verified_by is distinct from old.verified_by) then
    perform own_name(new.verified_by);
    if not member_can(new.tenant_id, new.verified_by, 'verify') then
      raise exception 'only a person at the company who is allowed to verify can verify a fact';
    end if;
  end if;
  return new;
end $$;
create trigger fact_verified_by_permitted before insert or update on fact for each row execute function fact_verified_by_permitted();

create function article_approved_by_permitted() returns trigger language plpgsql as $$
begin
  if new.status in ('approved', 'published') and (tg_op = 'INSERT' or old.status not in ('approved', 'published') or new.approved_by is distinct from old.approved_by) then
    perform own_name(new.approved_by);
    if not member_can(new.tenant_id, new.approved_by, 'approve') then
      raise exception 'only a person at the company who is allowed to approve can approve an article';
    end if;
  end if;
  return new;
end $$;
create trigger article_approved_by_permitted before insert or update on article for each row execute function article_approved_by_permitted();

create function publication_by_permitted() returns trigger language plpgsql as $$
begin
  perform own_name(new.published_by);
  if not member_can(new.tenant_id, new.published_by, 'approve') then
    raise exception 'only a person at the company who is allowed to approve can publish';
  end if;
  return new;
end $$;
create trigger publication_by_permitted before insert on publication for each row execute function publication_by_permitted();

create function reply_posted_by_permitted() returns trigger language plpgsql as $$
begin
  if new.status = 'posted' and (tg_op = 'INSERT' or old.status <> 'posted' or new.posted_by is distinct from old.posted_by) then
    perform own_name(new.posted_by);
    if not member_can(new.tenant_id, new.posted_by, 'engage') then
      raise exception 'a reply is recorded as posted only by a person at the company who is allowed to engage';
    end if;
  end if;
  return new;
end $$;
create trigger reply_posted_by_permitted before insert or update on draft_reply for each row execute function reply_posted_by_permitted();

-- Sorting threads and tuning the tracker is work an agency does for a client, so those two names may be an
-- agency person's. "Commented" is different: it says someone at the company replied on the forum.
alter table mark           drop constraint mark_tenant_id_marked_by_fkey;
alter table relevance_rule drop constraint relevance_rule_tenant_id_decided_by_fkey;

create function mark_by_permitted() returns trigger language plpgsql as $$
begin
  if tg_op = 'UPDATE' and new.marked_by = old.marked_by and new.status = old.status then
    return new;
  end if;
  perform own_name(new.marked_by);
  if member_can(new.tenant_id, new.marked_by, 'engage') then
    return new;
  end if;
  if new.status <> 'commented' and is_agency_person(new.tenant_id, new.marked_by) then
    return new;
  end if;
  raise exception 'a thread is marked by a person at the company who is allowed to engage, or sorted by its agency; only the company can mark one as commented';
end $$;
create trigger mark_by_permitted before insert or update on mark for each row execute function mark_by_permitted();

create function rule_decided_by_permitted() returns trigger language plpgsql as $$
begin
  if new.decided_by is null or (tg_op = 'UPDATE' and new.decided_by is not distinct from old.decided_by) then
    return new;
  end if;
  perform own_name(new.decided_by);
  if not (member_can(new.tenant_id, new.decided_by, 'engage') or is_agency_person(new.tenant_id, new.decided_by)) then
    raise exception 'a relevance rule is decided by a person at the company who is allowed to engage, or by its agency';
  end if;
  return new;
end $$;
create trigger rule_decided_by_permitted before insert or update on relevance_rule for each row execute function rule_decided_by_permitted();

-- ------------------------------------------------------------------ invitations

create table invite (
  id           uuid primary key default gen_random_uuid(),
  tenant_id    uuid references tenant on delete cascade,
  agency_id    uuid references agency on delete cascade,
  email        text not null check (email = lower(email) and email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
  display_name text not null default '',
  is_admin     boolean not null default false,
  can_answer   boolean not null default false,
  can_verify   boolean not null default false,
  can_engage   boolean not null default false,
  can_approve  boolean not null default false,
  invited_by   uuid,
  created_at   timestamptz not null default now(),
  expires_at   timestamptz not null default now() + interval '14 days',
  accepted_at  timestamptz,
  accepted_by  uuid,
  check ((tenant_id is null) <> (agency_id is null))                -- to a company or to an agency, never both
);
create unique index invite_open on invite (coalesce(tenant_id, agency_id), email) where accepted_at is null;

-- Called by the app straight after sign-in. Turns every open invitation addressed to the signed-in person's
-- confirmed email address into a membership. The address is read from the auth table, not from the token.
create function accept_invites() returns integer language plpgsql security definer set search_path = public as $$
declare v_email text; v record; n integer := 0;
begin
  select lower(u.email) into v_email from auth.users u where u.id = auth.uid() and u.email_confirmed_at is not null;
  if v_email is null then
    return 0;
  end if;
  for v in select * from invite where email = v_email and accepted_at is null and expires_at > now() loop
    begin
      if v.tenant_id is not null then
        insert into member (tenant_id, user_id, display_name, email, is_admin, can_answer, can_verify, can_engage, can_approve)
        values (v.tenant_id, auth.uid(), v.display_name, v_email, v.is_admin, v.can_answer, v.can_verify, v.can_engage, v.can_approve)
        on conflict do nothing;
      else
        insert into agency_member (agency_id, user_id, display_name, email, is_admin)
        values (v.agency_id, auth.uid(), v.display_name, v_email, v.is_admin)
        on conflict do nothing;
      end if;
      update invite set accepted_at = now(), accepted_by = auth.uid() where id = v.id;
      n := n + 1;
    exception when raise_exception then
      null;                                                         -- the dual-role rule refused it: leave it open
    end;
  end loop;
  return n;
end $$;
revoke execute on function accept_invites() from public, anon;
grant  execute on function accept_invites() to authenticated;

-- ------------------------------------------------------------------ row-level security, rewritten for three levels

create function my_agencies() returns setof uuid language sql stable security definer set search_path = public as
$$ select agency_id from agency_member where user_id = auth.uid() $$;

create or replace function my_tenants() returns setof uuid language sql stable security definer set search_path = public as $$
  select tenant_id from member where user_id = auth.uid()
  union
  select c.id from tenant c where c.agency_id in (select agency_id from agency_member where user_id = auth.uid())
$$;

-- Full write access to a company's working data: its admins, and its agency's people.
create or replace function can_write(t uuid) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from member where tenant_id = t and user_id = auth.uid() and is_admin)
      or is_agency_person(t, auth.uid())
$$;

create function i_can(t uuid, perm text) returns boolean language sql stable security definer set search_path = public as
$$ select member_can(t, auth.uid(), perm) $$;

create function agency_admin(a uuid) returns boolean language sql stable security definer set search_path = public as
$$ select exists (select 1 from agency_member where agency_id = a and user_id = auth.uid() and is_admin) $$;

-- Answers: only the company's own permitted people write them, and nobody signed in deletes one.
drop policy answer_write on answer;
create policy answer_insert on answer for insert with check (i_can(tenant_id, 'answer') and answered_by = auth.uid());
create policy answer_update on answer for update
  using (answered_by = auth.uid() or exists (select 1 from member m where m.tenant_id = answer.tenant_id and m.user_id = auth.uid() and m.is_admin))
  with check (i_can(tenant_id, 'answer'));

-- What a user's switches open, beyond what admins and the agency already have through can_write().
create policy fact_verify        on fact          for update using (i_can(tenant_id, 'verify'))  with check (i_can(tenant_id, 'verify'));
create policy article_approve    on article       for update using (i_can(tenant_id, 'approve')) with check (i_can(tenant_id, 'approve'));
create policy mark_engage        on mark          for all    using (i_can(tenant_id, 'engage'))  with check (i_can(tenant_id, 'engage'));
create policy draft_reply_engage on draft_reply   for all    using (i_can(tenant_id, 'engage'))  with check (i_can(tenant_id, 'engage'));
create policy draft_fact_engage  on draft_fact    for all    using (i_can(tenant_id, 'engage'))  with check (i_can(tenant_id, 'engage'));
create policy question_answerer  on question      for update using (i_can(tenant_id, 'answer'))  with check (i_can(tenant_id, 'answer'));

-- People and companies.
create policy member_write  on member for all    using (can_write(tenant_id)) with check (can_write(tenant_id));
create policy tenant_update on tenant for update using (can_write(id))        with check (can_write(id));

alter table agency        enable row level security;
alter table agency_member enable row level security;
alter table invite        enable row level security;
create policy agency_read         on agency        for select using (id in (select my_agencies()));
create policy agency_member_read  on agency_member for select using (agency_id in (select my_agencies()));
create policy agency_member_write on agency_member for all    using (agency_admin(agency_id)) with check (agency_admin(agency_id));
create policy invite_company on invite for all
  using (tenant_id is not null and can_write(tenant_id)) with check (tenant_id is not null and can_write(tenant_id) and invited_by = auth.uid());
create policy invite_agency  on invite for all
  using (agency_id is not null and agency_admin(agency_id)) with check (agency_id is not null and agency_admin(agency_id) and invited_by = auth.uid());
-- No insert or delete policy on tenant or agency: a company or an agency is created by the service.
