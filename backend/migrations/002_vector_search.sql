-- Search by meaning: one embedding per searchable passage (Sarvam embeddinggemma-2, 768 numbers).
create extension if not exists vector with schema extensions;

alter table public.memory_chunks add column if not exists embedding extensions.vector(768);

-- Nearest passages for one person. An exact scan: a person has at most a few thousand passages.
create or replace function public.match_memory_chunks(
  p_profile_id uuid,
  p_embedding text,
  p_limit integer default 16,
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
  select mc.chunk_id, mc.memory_id, mc.recording_id, mc.transcript_id,
         mc.text, mc.language, mc.start_seconds, mc.end_seconds,
         1 - (mc.embedding <=> p_embedding::vector) as score
  from public.memory_chunks mc
  join public.memories m on m.memory_id = mc.memory_id
  where mc.profile_id = p_profile_id
    and mc.embedding is not null
    and (not p_verified_only or m.verification_status = 'verified')
  order by mc.embedding <=> p_embedding::vector
  limit p_limit;
$$;

notify pgrst, 'reload schema';
