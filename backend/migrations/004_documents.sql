-- Documents (letters, diaries, certificates) are a second kind of source beside recordings.
-- They share transcripts, memories, evidence, approval and deletion.
alter table public.recordings add column if not exists document_meta jsonb;

alter table public.recordings drop constraint if exists recordings_recording_type_check;
alter table public.recordings add constraint recordings_recording_type_check
  check (recording_type in ('interview', 'story', 'voice_sample', 'document'));

alter table public.jobs drop constraint if exists jobs_job_type_check;
alter table public.jobs add constraint jobs_job_type_check
  check (job_type in ('transcription', 'memory_extraction', 'voice_cloning', 'voice_test', 'narration', 'profile_deletion', 'recording_deletion', 'document_reading'));
