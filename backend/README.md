# THE LAST HUMAN — Backend API

FastAPI modular monolith implementing **API Documentation & Integration Contract v1.0** for **THE LAST HUMAN** — a multilingual, evidence-grounded personal legacy platform powered by **Sarvam AI** (`Saaras v4`, `Sarvam 105B`, `Mayura`, `Instant Voice Cloning`, and `Bulbul v4 Pro`).

## Features

- **Standard API Envelopes & Versioning (`/api/v1`)** — Consistent `{ data, meta }` / `{ data, meta.pagination }` / `{ error }` JSON envelopes, UTC ISO 8601 timestamps, UUID identifiers, `X-Request-ID` tracing, and structured JSON logging with secret redaction.
- **Supabase Auth JWT & Family RBAC** — Validates Supabase JWT signatures (`HS256` secret or `RS256`/`ES256` JWKS), issuer, expiry, and audience; enforces `owner` / `editor` / `viewer` permissions via `family_members` on every resource endpoint.
- **Independent Versioned Consent** — Append-only consent history for `story_storage` and `voice_cloning` checked server-side before recordings, transcription, extraction, cloning, or synthesis.
- **Direct Signed Private Uploads** — Generates short-lived signed upload and playback URLs for private Supabase Storage buckets; verifies object ownership, path, and size before accepting completion.
- **Sarvam AI Service Adapters (backend-only)** —
  - `SaarasService` (`saaras:v4`): `transcribe`, `verbatim`, `codemix`, `translate`, `translit` modes with real-only timestamps.
  - `SarvamLLMService` (`sarvam-105b-conversations`): adaptive interviews, structured memory extraction, transcript cleaning, and grounded Q&A.
  - `MayuraService` (`mayura:v1`): cross-language query translation for English-to-Hindi / Hindi-to-English retrieval.
  - `VoiceCloningService`: consent-gated voice profile creation, synthesis, approval, and revocation/deletion.
  - `BulbulProService` (`bulbul:v4-pro`): expressive storytelling with emotion tag validation and automatic sentence-boundary chunking (`<= 500` chars per request).
- **Evidence-Grounded Answers** — Retrieval runs before generation; every cited `memory_id` is validated against the backend-retrieved set; unsupported questions honestly return `insufficient_evidence`.
- **Immutable Source Material** — Verbatim transcripts and original recordings are never overwritten by memory edits or AI summaries.
- **Background Jobs** — Persisted jobs with `Idempotency-Key` deduplication, bounded transient retries, progress tracking, and cancellation.
- **Complete 19-Table PostgreSQL Migration** — [`migrations/001_initial_schema.sql`](migrations/001_initial_schema.sql) with `pg_trgm`, `tsvector` FTS + GIN indexes, RLS policies, private storage buckets, and `search_memory_chunks` RPC.

## Quick Start

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate  # Windows PowerShell
pip install -r requirements.txt
copy .env.example .env
uvicorn main:app --reload --port 8000
```

Interactive OpenAPI docs: `http://localhost:8000/docs`

> By default in `.env.example`, `STORAGE_BACKEND=memory` lets you run the API and tests immediately without Supabase credentials. Set `STORAGE_BACKEND=supabase`, configure `SUPABASE_*` and `SARVAM_API_KEY`, and apply `migrations/001_initial_schema.sql` in Supabase SQL Editor for production.

## Environment Variables

See [`.env.example`](.env.example). **Never expose `SARVAM_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET` to the frontend.**

## Running Tests

```bash
pytest -v
```
