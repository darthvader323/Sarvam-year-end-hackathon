# THE LAST HUMAN

> A multilingual, evidence-grounded personal legacy platform powered by **Sarvam AI** (`Saaras v4`, `Sarvam 105B`, `Mayura`, `Instant Voice Cloning`, and `Bulbul v4 Pro`).

Built for the **Sarvam Year-End Hackathon**.

---

## Overview

**THE LAST HUMAN** helps families preserve a loved one's stories, wisdom, and voice responsibly. Instead of generating ungrounded personas, every answer is retrieved from immutable, consent-gated source recordings and verified memories — honestly returning `insufficient_evidence` when the archive does not support a claim.

### Key Capabilities

- **Adaptive Guided Interviews** — Category-based multilingual interview flows (`childhood`, `family`, `education`, `friendships`, `career`, `relationships`, `traditions`, `life_milestones`, `life_lessons`, `hopes_and_aspirations`) with Hindi and English starter prompts.
- **Multilingual Transcription (`Saaras v4`)** — Supports `transcribe`, `verbatim`, `codemix`, `translate`, and `translit` modes while preserving immutable original recordings and verbatim transcripts.
- **Structured Memory Extraction & Life Graph (`Sarvam 105B`)** — Extracts structured memories, entities (`person`, `place`, `organization`, `other`), and timeline events with fact certainty (`explicit`, `approximate`, `inferred`, `uncertain`) and verification workflow (`needs_review`, `verified`, `rejected`).
- **Evidence-Grounded Q&A (`Sarvam 105B` + `Mayura`)** — Cross-language retrieval (English ↔ Hindi via `mayura:v1`) runs before generation; every cited `memory_id` is validated against the backend-retrieved set. Unsupported or contradictory questions return `insufficient_evidence` or `conflicting_evidence`.
- **Consent-Gated Voice Cloning & Expressive Narration (`Bulbul v4 Pro`)** — Independent, append-only versioned consents for `story_storage` and `voice_cloning` are enforced server-side before recording, transcription, extraction, voice cloning, or audio synthesis. Narration supports validated emotion tags and automatic sentence-boundary chunking (`<= 500` chars per request).
- **Direct Private Storage Uploads** — Short-lived signed upload and playback URLs for private Supabase Storage buckets with ownership, path, and size verification.
- **Family RBAC & Security** — Supabase Auth JWT verification (`HS256` secret or `RS256`/`ES256` JWKS) with `owner`, `editor`, and `viewer` roles on every resource endpoint.
- **Resilient Background Jobs** — Persisted async job runner with `Idempotency-Key` deduplication, bounded transient retries, lease recovery on restart, progress tracking, and cancellation.

---

## Architecture

```text
backend/
├── main.py                      # FastAPI app factory, middleware, routers, lifespan recovery
├── requirements.txt             # Python dependencies
├── Dockerfile                   # Python 3.12-slim container image with ffmpeg
├── .env.example                 # Safe environment variable template
├── core/                        # Config, Supabase client, DI container, JWT auth, errors, logging, middleware
├── models/                      # Domain enums, interview categories, supported Bulbul emotion tags
├── migrations/
│   └── 001_initial_schema.sql   # 19-table PostgreSQL schema, pg_trgm, FTS/GIN, RLS, RPCs & storage buckets
├── repositories/                # Repository interface + in-memory (dev/test) & Supabase (prod) implementations
├── prompts/                     # System/task prompts (interview, cleaning, memory extraction, grounded chat)
├── services/                    # Backend-only Sarvam AI adapters + retrieval, chat, audit, storage, deletion
├── workers/                     # Background job runner & task handlers
├── schemas/                     # Pydantic v2 request/response contracts
├── routes/                      # Versioned FastAPI routers (/api/v1) + system health routes
└── tests/                       # Comprehensive pytest suite (auth, consent, extraction, reliability, adapters)
```

### Sarvam AI Integrations (Backend-Only)

| Service | Default Model Config | Responsibility |
| --- | --- | --- |
| `SaarasService` | `saaras:v4` | Speech-to-text (`transcribe`, `verbatim`, `codemix`, `translate`, `translit`) |
| `SarvamLLMService` | `sarvam-105b-conversations` | Adaptive interview follow-ups, transcript cleaning, memory extraction, grounded Q&A |
| `MayuraService` | `mayura:v1` | Cross-language query translation for bilingual retrieval |
| `VoiceCloningService` | Sarvam Voice Cloning API | Consent-gated voice profile creation, test synthesis, approval, and revocation/deletion |
| `BulbulProService` | `bulbul:v4-pro` | Expressive storytelling narration with emotion-tag validation & chunking |

> **Security Note:** Never expose `SARVAM_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET` to any client/frontend bundle.

---

## Database Schema (Supabase / PostgreSQL)

[`backend/migrations/001_initial_schema.sql`](backend/migrations/001_initial_schema.sql) provisions **19 tables** with Row-Level Security (RLS), `pg_trgm`, `tsvector` full-text search with GIN indexes, private storage buckets (`original-recordings`, `generated-audio`), and helper RPCs (`has_profile_access`, `search_memory_chunks`, `create_profile_with_owner`):

- **Identity & Governance:** `profiles`, `family_members`, `consents`, `audit_logs`
- **Capture & Transcripts:** `interviews`, `interview_messages`, `recordings`, `transcripts`
- **Knowledge & Life Graph:** `memories`, `memory_chunks`, `entities`, `memory_entities`, `events`
- **Conversations & Grounding:** `conversations`, `messages`, `message_sources`
- **Voice, Audio & Async Ops:** `voice_profiles`, `narrations`, `jobs`

---

## API Overview

All responses follow standard JSON envelopes (`{ data, meta }`, `{ data, meta.pagination }`, or `{ error }`) with `X-Request-ID` tracing and UTC ISO 8601 timestamps.

### System (Root)
- `GET /health` — Liveness probe
- `GET /ready` — Readiness probe

### Versioned Endpoints (`/api/v1`)
| Domain | Endpoints |
| --- | --- |
| **Profiles** | `POST /profiles`, `GET /profiles`, `GET /profiles/{profile_id}`, `PATCH /profiles/{profile_id}`, `DELETE /profiles/{profile_id}` |
| **Consent** | `GET /profiles/{profile_id}/consent`, `POST /profiles/{profile_id}/consent`, `DELETE /profiles/{profile_id}/consent/{consent_type}` |
| **Interviews** | `GET /interviews/categories`, `POST /interviews`, `GET /interviews/{interview_id}`, `POST /interviews/{interview_id}/next-question`, `POST /interviews/{interview_id}/complete` |
| **Recordings & Transcription** | `POST /recordings`, `POST /recordings/{recording_id}/upload-url`, `POST /recordings/{recording_id}/complete-upload`, `GET /recordings/{recording_id}`, `GET /recordings/{recording_id}/audio-url`, `DELETE /recordings/{recording_id}`, `POST /recordings/{recording_id}/transcribe`, `GET /recordings/{recording_id}/transcript` |
| **Memories** | `POST /recordings/{recording_id}/extract-memories`, `GET /memories`, `GET /memories/search`, `GET /memories/{memory_id}`, `PATCH /memories/{memory_id}`, `POST /memories/{memory_id}/verify`, `GET /memories/{memory_id}/sources`, `DELETE /memories/{memory_id}` |
| **Life Graph & Timeline** | `GET /timeline/{profile_id}`, `GET /entities/{profile_id}`, `GET /memories/{memory_id}/events` |
| **Grounded Chat** | `POST /chat/{profile_id}/conversations`, `GET /chat/{profile_id}/conversations`, `GET /chat/conversations/{conversation_id}`, `POST /chat/conversations/{conversation_id}/messages`, `DELETE /chat/conversations/{conversation_id}` |
| **Voice Cloning** | `POST /voices/create`, `GET /voices/{voice_profile_id}`, `POST /voices/{voice_profile_id}/test`, `POST /voices/{voice_profile_id}/approve`, `DELETE /voices/{voice_profile_id}` |
| **Narration** | `POST /narration`, `GET /narration/{narration_id}`, `GET /narration/{narration_id}/audio-url`, `DELETE /narration/{narration_id}` |
| **Background Jobs** | `GET /jobs/{job_id}`, `POST /jobs/{job_id}/cancel` |

Interactive OpenAPI documentation is available at `http://localhost:8000/docs` once the server is running.

---

## Getting Started

### Local Development (In-Memory Mode)

By default, `backend/.env.example` sets `STORAGE_BACKEND=memory`, so you can run the API and test suite locally without Supabase credentials.

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # On Windows cmd/PowerShell: copy .env.example .env
uvicorn main:app --reload --port 8000
```

### Production Configuration (Supabase + Sarvam AI)

1. Apply [`backend/migrations/001_initial_schema.sql`](backend/migrations/001_initial_schema.sql) in the Supabase SQL Editor.
2. Update `backend/.env` with:
   - `STORAGE_BACKEND=supabase`
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`
   - `SARVAM_API_KEY` (and adjust model IDs / `SARVAM_BULBUL_DEFAULT_SPEAKER` if needed)
   - `FRONTEND_URL` for CORS
3. Start the server or build with Docker:

```bash
cd backend
docker build -t the-last-human-backend .
docker run --env-file .env -p 8000:8000 the-last-human-backend
```

### Running Tests

```bash
cd backend
pytest -v
```

---

## Branch Workflow

- `main` — Repository root, `.gitignore`, and documentation baseline.
- `backend` — Modular FastAPI backend submitted in 3 structured commits for pull request review:
  1. **Foundation & Data Layer** (`core`, `models`, `migrations`, `repositories`, backend config/Dockerfile/docs)
  2. **AI Services & Workers** (`prompts`, `services`, `workers`)
  3. **API Surface & Tests** (`schemas`, `routes`, `main.py`, `tests`)
