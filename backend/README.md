# THE LAST HUMAN — Backend API

FastAPI modular monolith implementing **API Documentation & Integration Contract v1.0** for **THE LAST HUMAN** — a multilingual, evidence-grounded personal legacy platform powered by **Sarvam AI** (`Saaras v4`, `Sarvam 105B`, `Mayura`, `Instant Voice Cloning`, and `Bulbul v4 Pro`).

## Prerequisites

- **Python 3.12**
- **FFmpeg** on `PATH` (not a pip package; used by `services/audio.py` to split recordings over 30s and convert browser `webm` voice samples to WAV)

## Features

- **Standard API Envelopes & Versioning (`/api/v1`)** — Consistent `{ data, meta }` / `{ data, meta.pagination }` / `{ error }` JSON envelopes, UTC ISO 8601 timestamps, UUID identifiers, `X-Request-ID` tracing, and structured JSON logging with secret redaction.
- **Supabase Auth JWT & Family RBAC** — Validates Supabase JWT signatures (`HS256` secret or `RS256`/`ES256` JWKS), issuer, expiry, and audience; enforces `owner` / `editor` / `viewer` permissions via `family_members` on every resource endpoint.
- **Independent Versioned Consent** — Append-only consent history for `story_storage` and `voice_cloning` checked server-side before recordings, transcription, extraction, cloning, or synthesis.
- **Direct Signed Private Uploads** — Generates short-lived signed upload and playback URLs for private Supabase Storage buckets; verifies object ownership, path, and size before accepting completion.
- **Sarvam AI Service Adapters (backend-only, via `httpx`)** —
  - `SaarasService` (`saaras:v4`): `transcribe`, `verbatim`, `codemix`, `translate`, `translit` modes with word timestamps, `keyterms`, and automatic silence-aware splitting for audio over 30s.
  - `SarvamLLMService` (`sarvam-105b-conversations`): adaptive interviews, structured memory extraction, transcript cleaning, grounded Q&A, and companion conversation.
  - `MayuraService` (`mayura:v1`): cross-language query translation for bilingual retrieval.
  - `VoiceCloningService`: consent-gated voice profile creation, multipart streaming synthesis, approval, and revocation/deletion.
  - `BulbulProService` (`bulbul:v4-pro`): expressive storytelling with emotion tag validation, `language_code`, and sentence-boundary chunking (`<= 500` chars per request).
- **Evidence-Grounded Answers & Companion Mode** — Retrieval runs before generation; every cited `memory_id` is validated against the backend-retrieved set; unsupported questions return `insufficient_evidence`. Companion mode adds conversational spoken replies with streaming sentence-by-sentence audio playback and non-archived voice question transcription.
- **Immutable Source Material** — Verbatim transcripts and original recordings are never overwritten by memory edits or AI summaries.
- **Background Jobs** — Persisted jobs with `Idempotency-Key` deduplication, bounded transient retries, lease recovery, progress tracking, and cancellation.
- **Complete 19-Table PostgreSQL Migration** — [`migrations/001_initial_schema.sql`](migrations/001_initial_schema.sql) with `pg_trgm`, `tsvector` FTS + GIN indexes, RLS policies, private storage buckets, and `search_memory_chunks` RPC.

## API Route Groups

- **System (root):** `GET /health`, `GET /ready`
- **Profiles (`/api/v1/profiles`):** CRUD plus private portrait `GET`/`POST /{profile_id}/photo`
- **Consent (`/api/v1/profiles/{profile_id}/consent`):** view, grant, and revoke consents
- **Interviews (`/api/v1/interviews`):** categories, create, inspect, next question, complete
- **Recordings (`/api/v1/recordings`):** list, create, upload/audio URLs, complete upload, delete, transcribe, get/save transcript
- **Memories (`/api/v1/memories`):** extract from recording, list, search, get, update, verify, sources, delete
- **Life Graph (`/api/v1`):** `GET /timeline/{profile_id}`, `GET /entities/{profile_id}`, `GET /memories/{memory_id}/events`
- **Chat & Companion (`/api/v1/chat`):** conversations & messages, `POST /{profile_id}/transcribe` (not archived), `POST /{profile_id}/companion`, `GET /{profile_id}/speech/{speech_id}`
- **Voices (`/api/v1/voices`):** list, create, get, test synthesis, approve, delete
- **Narration (`/api/v1/narration`):** create, get, audio URL, delete
- **Jobs (`/api/v1/jobs`):** get status, cancel

## Quick Start

```bash
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1  # Windows PowerShell
pip install -r requirements.txt
copy .env.example .env
uvicorn main:app --reload --port 8000
```

Interactive OpenAPI docs: `http://localhost:8000/docs`

> By default in `.env.example`, `STORAGE_BACKEND=memory` lets you run the API and tests immediately without Supabase credentials. Set `STORAGE_BACKEND=supabase`, configure `SUPABASE_*` and `SARVAM_API_KEY`, and apply `migrations/001_initial_schema.sql` in the Supabase SQL Editor for live persistence.

## Environment Variables

See [`.env.example`](.env.example). **Never expose `SARVAM_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET` to the frontend.**

## Docker (Optional)

```bash
cd backend
docker build -t the-last-human-backend .
docker run --env-file .env -p 8000:8000 the-last-human-backend
```

`.dockerignore` excludes `.env`, `.venv/`, caches, and `tests/` from the image build context.

## Running Tests

```bash
cd backend
.venv\Scripts\python.exe -m pytest -q
```
