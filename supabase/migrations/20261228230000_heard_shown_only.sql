-- A heard problem is counted, and its example conversations shown, only from conversations the list shows (not ones the screen filtered out).
create or replace function heard_problems(p_tenant uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', h.id, 'pain_point_id', h.pain_point_id, 'problem', h.problem, 'n', h.n_threads, 'open', h.n_open, 'last_post', h.last_post, 'status', h.status,
           'threads', (select coalesce(jsonb_agg(jsonb_build_object('url', x.url, 'title', x.title, 'place', x.place, 'last_post', x.last_post)), '[]')
                         from (select t.url, t.title, c.place, t.last_post from thread_problem tp join thread t on t.id = tp.thread_id left join community c on c.id = t.community_id
                                where tp.problem_id = h.id and t.listed and t.verdict::text is distinct from 'drop' order by t.closed, t.last_post desc nulls last limit 3) x),
           'products', (select coalesce(jsonb_agg(distinct e.name), '[]') from product_point pp join entity e on e.id = pp.entity_id where pp.heard_id = h.id and pp.status <> 'rejected'))
         order by h.n_threads desc, h.problem), '[]')
    from heard_problem h
   where h.tenant_id = p_tenant and h.status <> 'rejected' and h.n_threads > 0 and p_tenant in (select my_tenants())
$$;
