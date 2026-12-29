-- billing_link_token: the random-bytes helper is not on this function's search path. Two random ids give the same
-- thing: 48 hex characters, 192 bits.
create or replace function billing_link_token(p_tenant uuid) returns text language plpgsql security definer set search_path = public as $$
declare b billing_subscription;
begin
  b := billing_records(p_tenant);
  if b.link_token is null then
    update billing_subscription set link_token = left(replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''), 48) where id = b.id returning * into b;
  end if;
  return b.link_token;
end $$;
revoke all on function billing_link_token(uuid) from public, anon, authenticated;
grant execute on function billing_link_token(uuid) to service_role;
