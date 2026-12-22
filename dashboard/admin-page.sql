-- Admin page: run this once in Supabase > SQL Editor.
-- Lets a dashboard admin save settings, and save keys that can never be read back in a browser.

grant select, insert, update on table public.app_settings to authenticated;
drop policy if exists "admins add settings" on public.app_settings;
create policy "admins add settings" on public.app_settings for insert to authenticated
  with check (public.is_admin() and key in ('admin_settings', 'make_now'));
drop policy if exists "admins change settings" on public.app_settings;
create policy "admins change settings" on public.app_settings for update to authenticated
  using (public.is_admin() and key in ('admin_settings', 'make_now'))
  with check (public.is_admin() and key in ('admin_settings', 'make_now'));

create or replace function public.save_app_key(p_name text, p_value text) returns void
language plpgsql security definer set search_path = public as $$
declare v text := trim(coalesce(p_value, ''));
begin
  if not public.is_admin() then raise exception 'Not allowed'; end if;
  if p_name is null or p_name not in ('GH_TOKEN', 'GEMINI_API_KEY', 'PIXABAY_API_KEY', 'PEXELS_API_KEY', 'POLLINATIONS_API_KEY',
    'YOUTUBE_CLIENT_ID', 'YOUTUBE_CLIENT_SECRET', 'YOUTUBE_REFRESH_TOKEN', 'TIKTOK_CLIENT_KEY', 'TIKTOK_CLIENT_SECRET')
    then raise exception 'Unknown key name'; end if;
  if v = '' then
    delete from app_tokens where name = 'key:' || p_name;  -- back to the original key
    return;
  end if;
  if v ~ '\s' or length(v) > 1000 then raise exception 'A key cannot contain spaces or line breaks'; end if;
  insert into app_tokens (name, data, updated_at) values ('key:' || p_name, to_jsonb(v), now())
    on conflict (name) do update set data = excluded.data, updated_at = now();
  if p_name = 'TIKTOK_CLIENT_KEY' then  -- the Connect TikTok button uses this public value
    insert into app_settings (key, value) values ('tiktok_client_key', v)
      on conflict (key) do update set value = excluded.value;
  end if;
end $$;

-- Which keys are saved, and when. Never the keys themselves.
create or replace function public.list_app_keys() returns table (name text, saved_at timestamptz)
language sql stable security definer set search_path = public as $$
  select substr(t.name, 5), t.updated_at from app_tokens t where public.is_admin() and t.name like 'key:%';
$$;

revoke execute on function public.save_app_key(text, text), public.list_app_keys() from public, anon;
grant execute on function public.save_app_key(text, text), public.list_app_keys() to authenticated;
notify pgrst, 'reload schema';
