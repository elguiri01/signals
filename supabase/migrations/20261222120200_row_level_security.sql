-- 003_rls_supabase.sql -- tenant isolation at the database, for Supabase (uses auth.uid()).
-- A signed-in user sees and changes only rows of tenants they are a member of. Workers on the droplet use
-- the service role, which bypasses these policies, so every worker query must filter by tenant_id itself.
-- Viewers read; everyone else writes. Finer rules (only an owner accepts a relevance rule, only an editor
-- approves an article) are enforced in the app for now and are worth moving here before a second client.

create function my_tenants() returns setof uuid language sql stable security definer set search_path = public as
$$ select tenant_id from member where user_id = auth.uid() $$;

create function can_write(t uuid) returns boolean language sql stable security definer set search_path = public as
$$ select exists (select 1 from member where tenant_id = t and user_id = auth.uid() and role <> 'viewer') $$;

do $$
declare t text;
begin
  for t in select unnest(array[
    'document', 'entity', 'entity_alias', 'pain_point', 'entity_pain_point', 'question', 'answer', 'fact',
    'fact_source', 'fact_conflict', 'question_link', 'article', 'article_fact', 'publication', 'community',
    'thread', 'thread_entity', 'mark', 'relevance_rule', 'draft_reply', 'draft_fact', 'recommendation',
    'recommendation_thread', 'chunk'])
  loop
    execute format('alter table %I enable row level security', t);
    execute format('create policy %I on %I for select using (tenant_id in (select my_tenants()))', t || '_read', t);
    execute format('create policy %I on %I for all using (can_write(tenant_id)) with check (can_write(tenant_id))', t || '_write', t);
  end loop;
end $$;

alter table tenant  enable row level security;
alter table member  enable row level security;
alter table job_run enable row level security;
create policy tenant_read  on tenant  for select using (id in (select my_tenants()));
create policy member_read  on member  for select using (tenant_id in (select my_tenants()));
create policy job_run_read on job_run for select using (tenant_id in (select my_tenants()));
-- No write policy on tenant, member or job_run: those are changed only by the service role.
