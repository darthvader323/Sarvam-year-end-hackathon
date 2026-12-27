-- Family sharing: invitations by email, accepted or declined by the person invited.
-- Safe to run more than once. Keep "Confirm email" switched on in Supabase Auth:
-- an invitation is offered to whoever signs in with the invited address.

create table if not exists public.family_invites (
  invite_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  email text not null,
  role text not null check (role in ('owner', 'editor', 'viewer')),
  invited_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  unique (profile_id, email)
);

create index if not exists idx_family_invites_email on public.family_invites(email);

-- No policies: only the backend (service role) reads or writes invitations.
alter table public.family_invites enable row level security;
-- Tables made in SQL are not always granted automatically.
grant select, insert, update, delete on public.family_invites to service_role;

alter table public.family_members add column if not exists email text;
-- Shown to the person invited, so they know who is asking.
alter table public.family_invites add column if not exists invited_by_email text;
