-- The System page shows the last nightly self-test: how many checks passed, and each one that failed.
CREATE OR REPLACE FUNCTION public.system_status()
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
declare out jsonb;
begin
  if not is_platform_admin() then
    raise exception 'only the people who run VeroContext can see this';
  end if;
  select jsonb_build_object(
    'counts', (select jsonb_build_object(
                 'queued', count(*) filter (where state = 'queued'),
                 'running', count(*) filter (where state = 'running'),
                 'failed_7d', count(*) filter (where state = 'failed' and finished_at > now() - interval '7 days'),
                 'done_24h', count(*) filter (where state = 'done' and finished_at > now() - interval '24 hours')) from job),
    'failed', (select coalesce(jsonb_agg(x order by x.finished_at desc), '[]') from (
                 select j.id, t.name as company, j.kind, j.attempts, j.error, j.finished_at from job j left join tenant t on t.id = j.tenant_id
                  where j.state = 'failed' and j.finished_at > now() - interval '7 days' order by j.finished_at desc limit 40) x),
    'recent', (select coalesce(jsonb_agg(x order by x.id desc), '[]') from (
                 select j.id, t.name as company, j.kind, j.state, j.attempts, j.n, j.summary, j.error, j.problems, j.created_at, j.started_at, j.finished_at, j.run_after,
                        (select coalesce(sum(s.usd), 0) from spend s where s.job_id = j.id) as usd
                   from job j left join tenant t on t.id = j.tenant_id order by j.id desc limit 60) x),
    'schedules', (select coalesce(jsonb_agg(x order by x.company, x.name), '[]') from (
                 select s.id, t.name as company, s.name, s.at_hours, s.weekday, s.enabled, s.note, s.last_queued, jsonb_array_length(s.steps) as steps
                   from job_schedule s join tenant t on t.id = s.tenant_id) x),
    'cost_by_day', (select coalesce(jsonb_agg(x order by x.day desc), '[]') from (
                 select (at at time zone 'utc')::date as day, round(sum(usd), 2) as usd from cost_line where at > now() - interval '14 days' group by 1) x),
    'cost_by_step', (select coalesce(jsonb_agg(x order by x.usd desc), '[]') from (
                 select t.name as company, c.step, round(sum(c.usd), 2) as usd, count(*) as lines from cost_line c left join tenant t on t.id = c.tenant_id
                  where c.at >= date_trunc('month', now()) group by 1, 2 having sum(c.usd) >= 0.005) x),
    'selftest', (select t.settings->'selftest' || jsonb_build_object('last_job', (select jsonb_build_object('state', j.state, 'at', coalesce(j.finished_at, j.started_at, j.created_at), 'summary', j.summary, 'error', j.error)
                                    from job j where j.tenant_id = t.id and j.kind = 'selftest.run' order by j.id desc limit 1))
                   from tenant t where t.slug = 'vc-test'),
    'services', (select coalesce(jsonb_agg(x order by x.rank, x.service), '[]') from (
                 select s.*, case s.status when 'failed' then 0 when 'low' then 1 when 'unknown' then 2 else 3 end as rank,
                        (select round(sum(p.usd), 2) from spend p where p.provider = s.service and p.at > now() - interval '30 days') as spent_30d
                   from service_balance s) x),
    'month_usd', (select coalesce(round(sum(usd), 2), 0) from cost_line where at >= date_trunc('month', now())),
    'waiting_on_provider', (select count(*) from provider_task where state = 'posted'),
    'oldest_waiting', (select min(posted_at) from provider_task where state = 'posted'),
    'unread_documents', (select count(*) from document where analysed_at is null and coalesce(body, '') <> '' and gone_at is null and replaced_by is null and fetched_at < now() - interval '1 day')
  ) into out;
  return out;
end $function$;
