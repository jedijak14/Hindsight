-- Hindsight encrypted snapshot storage for Supabase.
-- The browser encrypts snapshots before they reach this table; only ciphertext/IV metadata is stored.
create table if not exists public.hindsight_snapshots (
  user_id uuid primary key references auth.users(id) on delete cascade,
  payload jsonb not null,
  updated_at timestamptz not null default now()
);

alter table public.hindsight_snapshots enable row level security;
revoke all on public.hindsight_snapshots from anon;
grant select, insert, update, delete on public.hindsight_snapshots to authenticated;

drop policy if exists "Users access only their encrypted snapshot" on public.hindsight_snapshots;
create policy "Users access only their encrypted snapshot"
  on public.hindsight_snapshots
  for all
  to authenticated
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);
