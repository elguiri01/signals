-- The operator asks for every service's balance to be read again now, rather than waiting for the hourly check.
create function system_check_balances() returns text
language plpgsql security definer set search_path = public as $$
begin
  if not is_platform_admin() then raise exception 'only the people who run VeroContext can do this'; end if;
  if exists (select 1 from job where kind = 'system.balances' and state in ('queued', 'running')) then return 'already asked for'; end if;
  insert into job (tenant_id, kind, args, max_attempts) values (null, 'system.balances', '{}', 1);
  return 'asked for';
end $$;
revoke all on function system_check_balances() from public, anon;
grant execute on function system_check_balances() to authenticated;
