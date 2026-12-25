-- THE LAST HUMAN — Initial Supabase PostgreSQL Schema (v1.0)
-- Aligned with API Documentation & Integration Contract (19 core tables)
-- Features: UUID PKs, immutable verbatim transcripts, FTS + pg_trgm search,
--           versioned consent, RLS policies, private storage buckets.

create extension if not exists "pgcrypto";
create extension if not exists "pg_trgm";

-- Helper: updated_at trigger
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$;

-- 1. profiles — People whose memories are preserved (not auth users themselves)
create table if not exists public.profiles (
  profile_id uuid primary key default gen_random_uuid(),
  display_name text not null,
  full_name text,
  preferred_language text not null default 'hi-IN',
  date_of_birth date,
  description text,
  created_by uuid not null,
  status text not null default 'active' check (status in ('active', 'deleting', 'deleted')),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

-- 2. family_members — Account-to-profile access control (owner / editor / viewer)
create table if not exists public.family_members (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  user_id uuid not null,
  role text not null check (role in ('owner', 'editor', 'viewer')),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  unique (profile_id, user_id)
);

create index if not exists idx_family_members_user_id on public.family_members(user_id);
create index if not exists idx_family_members_profile_id on public.family_members(profile_id);

-- 3. consents — Versioned, append-only consent audit log
create table if not exists public.consents (
  consent_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  consent_type text not null check (consent_type in ('story_storage', 'voice_cloning')),
  granted boolean not null,
  consent_version text not null default '1.0',
  consent_method text not null default 'explicit_ui_confirmation',
  granted_by uuid not null,
  granted_at timestamptz,
  revoked_at timestamptz,
  recorded_at timestamptz not null default timezone('utc', now()),
  metadata jsonb not null default '{}'::jsonb
);

create index if not exists idx_consents_profile_type on public.consents(profile_id, consent_type, recorded_at desc);

-- 4. interviews — Guided & adaptive interview sessions
create table if not exists public.interviews (
  interview_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  category text not null,
  language text not null default 'hi-IN',
  status text not null default 'active' check (status in ('active', 'completed')),
  created_by uuid not null,
  completed_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

-- 5. recordings — Original audio metadata (private storage only)
create table if not exists public.recordings (
  recording_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  interview_id uuid references public.interviews(interview_id) on delete set null,
  title text,
  recording_type text not null default 'story' check (recording_type in ('interview', 'story', 'voice_sample')),
  category text,
  storage_path text not null,
  mime_type text not null,
  file_size_bytes bigint,
  duration_seconds numeric(10, 2),
  language_hint text,
  status text not null default 'created' check (
    status in ('created', 'uploading', 'uploaded', 'transcribing', 'transcribed', 'extracting', 'processed', 'failed', 'deleting')
  ),
  uploaded_at timestamptz,
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_recordings_profile_id on public.recordings(profile_id, created_at desc);

-- 6. interview_messages — Authoritative interview Q&A history
create table if not exists public.interview_messages (
  message_id uuid primary key default gen_random_uuid(),
  interview_id uuid not null references public.interviews(interview_id) on delete cascade,
  role text not null check (role in ('question', 'answer')),
  content text not null,
  language text not null default 'hi-IN',
  is_follow_up boolean not null default false,
  sequence_number integer not null,
  recording_id uuid references public.recordings(recording_id) on delete set null,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_interview_messages_interview on public.interview_messages(interview_id, sequence_number);

-- 7. transcripts — Immutable verbatim transcripts + separate cleaned transcripts
create table if not exists public.transcripts (
  transcript_id uuid primary key default gen_random_uuid(),
  recording_id uuid not null references public.recordings(recording_id) on delete cascade,
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  language text not null,
  mode text not null default 'transcribe',
  verbatim_transcript text not null,
  cleaned_transcript text,
  segments jsonb not null default '[]'::jsonb,
  provider_metadata jsonb not null default '{}'::jsonb,
  status text not null default 'completed' check (status in ('processing', 'completed', 'failed')),
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_transcripts_recording_id on public.transcripts(recording_id, created_at desc);

-- 8. memories — Structured memories extracted from transcripts (never overwrite source)
create table if not exists public.memories (
  memory_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  source_recording_id uuid not null references public.recordings(recording_id) on delete cascade,
  source_transcript_id uuid references public.transcripts(transcript_id) on delete set null,
  title text not null,
  summary text not null,
  category text,
  language text not null,
  time_period jsonb not null default '{}'::jsonb,
  quotes jsonb not null default '[]'::jsonb,
  cultural_references jsonb not null default '[]'::jsonb,
  uncertainties jsonb not null default '[]'::jsonb,
  source_evidence jsonb not null default '[]'::jsonb,
  fact_status text not null default 'explicit' check (fact_status in ('explicit', 'approximate', 'inferred', 'uncertain')),
  verification_status text not null default 'needs_review' check (verification_status in ('needs_review', 'verified', 'rejected')),
  verified_by uuid,
  verified_at timestamptz,
  review_note text,
  extraction_metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_memories_profile_id on public.memories(profile_id, created_at desc);
create index if not exists idx_memories_category on public.memories(profile_id, category);
create index if not exists idx_memories_verification on public.memories(profile_id, verification_status);
create index if not exists idx_memories_title_trgm on public.memories using gin (title gin_trgm_ops);
create index if not exists idx_memories_summary_trgm on public.memories using gin (summary gin_trgm_ops);

-- 9. memory_chunks — Searchable passages with FTS + trigram + source offsets
create table if not exists public.memory_chunks (
  chunk_id uuid primary key default gen_random_uuid(),
  memory_id uuid not null references public.memories(memory_id) on delete cascade,
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  recording_id uuid not null references public.recordings(recording_id) on delete cascade,
  transcript_id uuid references public.transcripts(transcript_id) on delete set null,
  text text not null,
  language text not null,
  start_seconds numeric(10, 2),
  end_seconds numeric(10, 2),
  search_vector tsvector generated always as (to_tsvector('simple', coalesce(text, ''))) stored,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_memory_chunks_profile on public.memory_chunks(profile_id);
create index if not exists idx_memory_chunks_memory on public.memory_chunks(memory_id);
create index if not exists idx_memory_chunks_fts on public.memory_chunks using gin (search_vector);
create index if not exists idx_memory_chunks_trgm on public.memory_chunks using gin (text gin_trgm_ops);

-- 10. entities — People, places, organizations
create table if not exists public.entities (
  entity_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  name text not null,
  entity_type text not null check (entity_type in ('person', 'place', 'organization', 'other')),
  relationship text,
  description text,
  certainty text not null default 'explicit' check (certainty in ('explicit', 'approximate', 'unknown')),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  unique (profile_id, name, entity_type)
);

create index if not exists idx_entities_profile on public.entities(profile_id, entity_type);

-- 11. memory_entities — Links between memories and entities
create table if not exists public.memory_entities (
  id uuid primary key default gen_random_uuid(),
  memory_id uuid not null references public.memories(memory_id) on delete cascade,
  entity_id uuid not null references public.entities(entity_id) on delete cascade,
  role_or_context text,
  certainty text not null default 'explicit',
  created_at timestamptz not null default timezone('utc', now()),
  unique (memory_id, entity_id)
);

-- 12. events — Timeline events linked to source memories
create table if not exists public.events (
  event_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  memory_id uuid not null references public.memories(memory_id) on delete cascade,
  title text not null,
  description text,
  event_date date,
  time_period text,
  start_year integer,
  end_year integer,
  date_certainty text not null default 'unknown' check (date_certainty in ('confirmed', 'approximate', 'unknown')),
  category text,
  verification_status text not null default 'needs_review' check (verification_status in ('needs_review', 'verified', 'rejected')),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_events_profile on public.events(profile_id, start_year nulls last);
create index if not exists idx_events_memory on public.events(memory_id);

-- 13. conversations — Ask My Grandparent sessions
create table if not exists public.conversations (
  conversation_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  title text,
  response_language text not null default 'en-IN',
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_conversations_profile on public.conversations(profile_id, updated_at desc);

-- 14. voice_profiles — Consented voice cloning profiles (optional module)
create table if not exists public.voice_profiles (
  voice_profile_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  source_recording_id uuid references public.recordings(recording_id) on delete set null,
  display_name text not null,
  provider text not null default 'sarvam',
  sarvam_voice_id text,
  language text not null default 'hi-IN',
  status text not null default 'processing' check (
    status in ('processing', 'ready', 'approved', 'failed', 'revoked', 'deleted')
  ),
  approved boolean not null default false,
  approved_by uuid,
  approved_at timestamptz,
  revoked_at timestamptz,
  provider_deleted_at timestamptz,
  provider_deletion_status text,
  test_audio_storage_path text,
  provider_idempotency_key text,
  operation_id text,
  operation_started_at timestamptz,
  operation_expires_at timestamptz,
  error_message text,
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_voice_profiles_profile on public.voice_profiles(profile_id);

-- 15. narrations — Generated expressive audio (separate from original recordings)
create table if not exists public.narrations (
  narration_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  memory_id uuid references public.memories(memory_id) on delete set null,
  voice_profile_id uuid references public.voice_profiles(voice_profile_id) on delete set null,
  text text not null,
  segments_metadata jsonb not null default '[]'::jsonb,
  language text not null default 'hi-IN',
  speaker text,
  speaker_type text not null default 'preset' check (speaker_type in ('preset', 'cloned')),
  style text,
  storage_path text,
  duration_seconds numeric(10, 2),
  status text not null default 'queued' check (status in ('queued', 'processing', 'completed', 'failed', 'deleted')),
  is_ai_generated boolean not null default true,
  provider_metadata jsonb not null default '{}'::jsonb,
  provider_idempotency_key text,
  operation_id text,
  operation_started_at timestamptz,
  operation_expires_at timestamptz,
  error_message text,
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_narrations_profile on public.narrations(profile_id, created_at desc);

-- 16. messages — Chat messages within a conversation
create table if not exists public.messages (
  message_id uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations(conversation_id) on delete cascade,
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  language text not null default 'en-IN',
  answer_status text check (answer_status in ('answered', 'insufficient_evidence', 'conflicting_evidence')),
  is_ai_generated boolean not null default false,
  narration_id uuid references public.narrations(narration_id) on delete set null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_messages_conversation on public.messages(conversation_id, created_at asc);

-- 17. message_sources — Validated citations attached to grounded answers
create table if not exists public.message_sources (
  id uuid primary key default gen_random_uuid(),
  message_id uuid not null references public.messages(message_id) on delete cascade,
  memory_id uuid not null references public.memories(memory_id) on delete cascade,
  recording_id uuid references public.recordings(recording_id) on delete set null,
  transcript_id uuid references public.transcripts(transcript_id) on delete set null,
  excerpt text not null,
  start_seconds numeric(10, 2),
  end_seconds numeric(10, 2),
  relevance_score numeric(6, 4),
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_message_sources_message on public.message_sources(message_id);

-- 18. jobs — PostgreSQL-backed background processing state
create table if not exists public.jobs (
  job_id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles(profile_id) on delete cascade,
  job_type text not null check (
    job_type in ('transcription', 'memory_extraction', 'voice_cloning', 'voice_test', 'narration', 'profile_deletion', 'recording_deletion')
  ),
  status text not null default 'queued' check (status in ('queued', 'processing', 'completed', 'failed', 'cancelled')),
  progress integer not null default 0 check (progress >= 0 and progress <= 100),
  idempotency_key text,
  payload jsonb not null default '{}'::jsonb,
  result jsonb,
  error_code text,
  error_message text,
  retry_count integer not null default 0,
  max_retries integer not null default 3,
  cancel_requested boolean not null default false,
  lease_owner text,
  lease_token text,
  lease_expires_at timestamptz,
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  started_at timestamptz,
  completed_at timestamptz,
  updated_at timestamptz not null default timezone('utc', now())
);

create unique index if not exists idx_jobs_idempotency
  on public.jobs(profile_id, job_type, idempotency_key)
  where idempotency_key is not null;
create index if not exists idx_jobs_status on public.jobs(status, created_at);

-- 19. audit_logs — Sensitive actions & outcomes (no raw secrets/audio)
create table if not exists public.audit_logs (
  audit_id uuid primary key default gen_random_uuid(),
  profile_id uuid,
  actor_user_id uuid not null,
  action text not null,
  resource_type text not null,
  resource_id uuid,
  outcome text not null check (outcome in ('success', 'failure', 'denied')),
  request_id text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_audit_logs_profile on public.audit_logs(profile_id, created_at desc);

-- updated_at triggers
do $$
declare
  tbl text;
begin
  foreach tbl in array array[
    'profiles', 'family_members', 'interviews', 'recordings',
    'memories', 'entities', 'events', 'conversations',
    'voice_profiles', 'narrations', 'jobs'
  ]
  loop
    execute format('drop trigger if exists trg_%I_updated_at on public.%I', tbl, tbl);
    execute format(
      'create trigger trg_%I_updated_at before update on public.%I for each row execute function public.set_updated_at()',
      tbl, tbl
    );
  end loop;
end;
$$;

-- Row Level Security (RLS) — defense in depth alongside FastAPI checks
create or replace function public.has_profile_access(p_profile_id uuid, p_roles text[] default array['owner','editor','viewer'])
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1
    from public.family_members fm
    where fm.profile_id = p_profile_id
      and fm.user_id = auth.uid()
      and fm.role = any(p_roles)
  );
$$;

alter table public.profiles enable row level security;
alter table public.family_members enable row level security;
alter table public.consents enable row level security;
alter table public.interviews enable row level security;
alter table public.interview_messages enable row level security;
alter table public.recordings enable row level security;
alter table public.transcripts enable row level security;
alter table public.memories enable row level security;
alter table public.memory_chunks enable row level security;
alter table public.entities enable row level security;
alter table public.memory_entities enable row level security;
alter table public.events enable row level security;
alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.message_sources enable row level security;
alter table public.voice_profiles enable row level security;
alter table public.narrations enable row level security;
alter table public.jobs enable row level security;
alter table public.audit_logs enable row level security;

-- Read/write policies (backend uses service_role which bypasses RLS after explicit checks)
drop policy if exists "profiles_select_member" on public.profiles;
create policy "profiles_select_member" on public.profiles
  for select using (public.has_profile_access(profile_id));
drop policy if exists "family_members_select_own" on public.family_members;
create policy "family_members_select_own" on public.family_members
  for select using (user_id = auth.uid() or public.has_profile_access(profile_id, array['owner']));
drop policy if exists "consents_select_member" on public.consents;
create policy "consents_select_member" on public.consents
  for select using (public.has_profile_access(profile_id));
drop policy if exists "interviews_select_member" on public.interviews;
create policy "interviews_select_member" on public.interviews
  for select using (public.has_profile_access(profile_id));
drop policy if exists "recordings_select_member" on public.recordings;
create policy "recordings_select_member" on public.recordings
  for select using (public.has_profile_access(profile_id));
drop policy if exists "transcripts_select_member" on public.transcripts;
create policy "transcripts_select_member" on public.transcripts
  for select using (public.has_profile_access(profile_id));
drop policy if exists "memories_select_member" on public.memories;
create policy "memories_select_member" on public.memories
  for select using (public.has_profile_access(profile_id));
drop policy if exists "memory_chunks_select_member" on public.memory_chunks;
create policy "memory_chunks_select_member" on public.memory_chunks
  for select using (public.has_profile_access(profile_id));
drop policy if exists "entities_select_member" on public.entities;
create policy "entities_select_member" on public.entities
  for select using (public.has_profile_access(profile_id));
drop policy if exists "events_select_member" on public.events;
create policy "events_select_member" on public.events
  for select using (public.has_profile_access(profile_id));
drop policy if exists "conversations_select_member" on public.conversations;
create policy "conversations_select_member" on public.conversations
  for select using (public.has_profile_access(profile_id));
drop policy if exists "messages_select_member" on public.messages;
create policy "messages_select_member" on public.messages
  for select using (public.has_profile_access(profile_id));
drop policy if exists "voice_profiles_select_member" on public.voice_profiles;
create policy "voice_profiles_select_member" on public.voice_profiles
  for select using (public.has_profile_access(profile_id));
drop policy if exists "narrations_select_member" on public.narrations;
create policy "narrations_select_member" on public.narrations
  for select using (public.has_profile_access(profile_id));
drop policy if exists "jobs_select_member" on public.jobs;
create policy "jobs_select_member" on public.jobs
  for select using (public.has_profile_access(profile_id));
drop policy if exists "audit_logs_select_owner" on public.audit_logs;
create policy "audit_logs_select_owner" on public.audit_logs
  for select using (public.has_profile_access(profile_id, array['owner']));

-- Private Storage Buckets (never public!)
insert into storage.buckets (id, name, public)
values ('original-recordings', 'original-recordings', false)
on conflict (id) do update set public = false;

insert into storage.buckets (id, name, public)
values ('generated-audio', 'generated-audio', false)
on conflict (id) do update set public = false;

-- Keyword + fuzzy search (excludes unreviewed/rejected memories by default).
-- Words are split on whitespace and punctuation so Devanagari vowel signs stay attached.
-- A passage needs only SOME of the question's words; question words and fillers are ignored.
create or replace function public.search_memory_chunks(
  p_profile_id uuid,
  p_query text,
  p_limit integer default 20,
  p_verified_only boolean default true
)
returns table (
  chunk_id uuid,
  memory_id uuid,
  recording_id uuid,
  transcript_id uuid,
  text text,
  language text,
  start_seconds numeric,
  end_seconds numeric,
  score double precision
)
language sql
stable
set search_path = public, extensions
as $$
  with terms as (
    select distinct word
    from regexp_split_to_table(lower(p_query), '[[:space:].,!?;:"''()।॥-]+') as word
    where word <> ''
      and word <> all (string_to_array(
        'a an the is are am was were be been did do does have has had you your i me my we our he him his she her they them their it its '
        'of in on at to for from with about and or but what when where who whom why how which tell can could would '
        'क्या कब कहाँ कहां कौन कैसे क्यों किस किसने आप आपका आपकी आपके आपने मैं मेरा मेरी मेरे वह वो वे उन उनका उनकी उनके उन्होंने '
        'था थी थे है हैं हो का की के को में से पर और या तो ने भी हुआ हुई हुए कोई कुछ बारे बताइए बताओ', ' '))
  ),
  scored as (
    select
      mc.chunk_id, mc.memory_id, mc.recording_id, mc.transcript_id,
      mc.text, mc.language, mc.start_seconds, mc.end_seconds,
      coalesce((
        select count(*) filter (
          where t.word = any (regexp_split_to_array(lower(mc.text), '[[:space:].,!?;:"''()।॥-]+'))
        )::double precision / nullif(count(*), 0)
        from terms t
      ), 0) as overlap,
      word_similarity(lower(p_query), lower(mc.text))::double precision as fuzzy
    from public.memory_chunks mc
    join public.memories m on m.memory_id = mc.memory_id
    where mc.profile_id = p_profile_id
      and (not p_verified_only or m.verification_status = 'verified')
  )
  select
    s.chunk_id, s.memory_id, s.recording_id, s.transcript_id,
    s.text, s.language, s.start_seconds, s.end_seconds,
    s.overlap * 0.75 + s.fuzzy * 0.25 as score
  from scored s
  -- Fuzzy similarity alone must be strong, or unrelated passages would count as evidence.
  where s.overlap > 0 or s.fuzzy >= 0.6
  order by score desc
  limit p_limit;
$$;

-- Transactional profile + owner membership creation (prevents inaccessible orphan profiles)
create or replace function public.create_profile_with_owner(
  p_display_name text,
  p_full_name text,
  p_preferred_language text,
  p_date_of_birth date,
  p_description text,
  p_owner_user_id uuid
)
returns public.profiles
language plpgsql
security definer
set search_path = public
as $$
declare
  v_profile public.profiles;
begin
  insert into public.profiles (
    display_name, full_name, preferred_language, date_of_birth, description, created_by, status
  )
  values (
    p_display_name, p_full_name, coalesce(p_preferred_language, 'hi-IN'), p_date_of_birth, p_description, p_owner_user_id, 'active'
  )
  returning * into v_profile;

  insert into public.family_members (profile_id, user_id, role)
  values (v_profile.profile_id, p_owner_user_id, 'owner');

  return v_profile;
end;
$$;

-- Postgres lets everyone execute new functions, and Supabase exposes them over the public API.
-- Only the backend may create profiles or search memories directly.
revoke execute on function public.create_profile_with_owner(text, text, text, date, text, uuid)
  from public, anon, authenticated;
grant execute on function public.create_profile_with_owner(text, text, text, date, text, uuid)
  to service_role;
revoke execute on function public.search_memory_chunks(uuid, text, integer, boolean)
  from public, anon, authenticated;
grant execute on function public.search_memory_chunks(uuid, text, integer, boolean)
  to service_role;

-- Newer Supabase projects do not grant table access to API roles automatically.
-- Only the backend (service_role) reads and writes; the frontend goes through the API.
grant usage on schema public to service_role;
grant select, insert, update, delete on all tables in schema public to service_role;
