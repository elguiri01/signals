-- youtube_connect_begin could not find gen_random_bytes (it lives in the extensions schema), and made the word before
-- checking who was asking. Found by tools/test_youtube.py. Grants are unchanged by a replace.
create or replace function youtube_connect_begin(p_source uuid) returns text language plpgsql security definer set search_path = public as $$
declare s source; t tenant; w text;
begin
  select * into s from source where id = p_source and kind = 'youtube';
  if s.id is null or auth.uid() is null or not can_write(s.tenant_id) then raise exception 'You cannot connect a channel for this company.'; end if;
  select * into t from tenant where id = s.tenant_id;
  if not (select open from youtube_settings) and t.kind not in ('test', 'fixture') and not is_platform_admin() then raise exception 'Reading YouTube transcripts is not open yet.'; end if;
  w := encode(extensions.gen_random_bytes(32), 'hex');
  delete from youtube_connect where created_at < now() - interval '1 day';
  insert into youtube_connect (state_hash, source_id, tenant_id, user_id) values (encode(sha256(convert_to(w, 'UTF8')), 'hex'), s.id, s.tenant_id, auth.uid());
  return w;
end $$;
