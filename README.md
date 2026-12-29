# The Last Human

Preserve a family member's stories, then ask about them in another language and hear an answer backed by the original recording. Built on **Sarvam AI**.

## What It Does

1. **Studio**: record a story with guided and follow-up questions, then correct and approve the
   transcript (the original is kept). Or take a hands-free interview that reads each question
   aloud, listens, and follows up on the answer; you approve its memories at the end.
2. **Archive**: review, search and filter the memories Sarvam 105B extracted.
3. **Life Graph**: a constellation of memories, people and places, and a river of life stages.
   Dates are shown only when they were recorded.
4. **Talk**: two kinds of conversation, one spoken and one typed.
   *Talk with them* is an AI portrayal in the first person, in their cloned voice
   once permitted; it chats freely, and facts about their life come from their
   memories and approved transcripts. *Check the facts* answers from reviewed
   material only, shows the source, and says when something was never recorded.
5. **Family**: in Settings an owner invites relatives by email as viewer, editor or owner; they accept or
   decline after signing in with that address. Set the `SMTP_*` values to email invitations. Keep "Confirm email" on in Supabase Auth.
   Existing databases also need `backend/migrations/003_family_sharing.sql`.
6. **Documents**: from the Studio, add a photo or PDF of a letter, diary, certificate or note. Sarvam
   Document AI reads it; you say who wrote it and correct the text; its memories then wait for approval
   like any other. Only their own recordings shape their voice and manner of speaking, and writing by
   someone else is never quoted as their words. Identity and account numbers are hidden in the text.
   Needs `backend/migrations/004_documents.sql`.

Each memory in the Archive can also be narrated, with Bulbul v4 Pro or a
consented cloned voice.

## Architecture

```text
frontend/   Next.js 16, React 19, Tailwind CSS v4, Motion   (Supabase Auth sign-in)
backend/    FastAPI modular monolith                        (Sarvam APIs, job runner, RBAC, consent)
Supabase    PostgreSQL (19 tables) + private storage        (backend/migrations/001_initial_schema.sql)
start.ps1   Windows launcher for backend (:8000) + frontend (:3000)
```

> **Security:** The browser never sees `SARVAM_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET`. Only `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY` go in `frontend/.env.local`.

### Sarvam AI Integrations (Backend-Only, via `httpx`)

| Service | Default Model | Role |
| --- | --- | --- |
| `SaarasService` | `saaras:v4` | Speech-to-text (`transcribe`, `verbatim`, `codemix`, `translate`, `translit`), word timestamps, `keyterms`, and silence-aware splitting for recordings over 30s |
| `SarvamLLMService` | `sarvam-105b-conversations` | Adaptive interviews, transcript cleaning, structured memory extraction, grounded Q&A, and companion conversation |
| `MayuraService` | `mayura:v1` | Cross-language query translation for bilingual retrieval |
| `VoiceCloningService` | Sarvam Voice Cloning API | Consent-gated voice cloning, multipart streaming synthesis, approval, and deletion |
| `BulbulProService` | `bulbul:v4-pro` | Expressive narration with emotion tags, `language_code`, and sentence-boundary chunking (`<= 500` chars) |

### Key Project Structure

```text
├── README.md
├── start.ps1
├── backend/
│   ├── main.py                      # FastAPI app factory, middleware, routers, stale-job recovery
│   ├── requirements.txt             # Python 3.12 dependencies
│   ├── Dockerfile & .dockerignore   # Optional container build (bundles FFmpeg)
│   ├── .env.example                 # Safe backend env template
│   ├── core/                        # Config, Supabase client, DI, JWT auth, RBAC, errors, logging, rate limit
│   ├── models/                      # Domain enums, interview categories, Bulbul emotion tags
│   ├── migrations/
│   │   └── 001_initial_schema.sql   # Re-runnable 19-table schema, pg_trgm, FTS/GIN, RLS, RPCs & buckets
│   ├── prompts/                     # Interview, cleaning, memory extraction, grounded chat & companion prompts
│   ├── repositories/                # Repository interface + in-memory & Supabase implementations
│   ├── schemas/                     # Pydantic request/response models
│   ├── services/                    # Sarvam adapters, audio helpers (FFmpeg/WAV), retrieval, chat, deletion, storage
│   ├── workers/                     # Background job runner & task handlers
│   ├── routes/                      # System + /api/v1 routers
│   └── tests/                       # Pytest suite (auth, consent, extraction, reliability, contracts, usability)
└── frontend/
    ├── .env.example                 # Safe frontend env template
    ├── app/                         # Routes: /, /login, /reset, /family, /family/[id]
    ├── components/                  # 7 workspace tabs, recorder/player, companion orb, backdrops
    ├── lib/                         # Typed API client, voice streaming helpers, shared types
    └── public/                      # Static assets & credits
```

## API Overview

Interactive OpenAPI docs are available at `http://localhost:8000/docs` when the backend is running. Responses use consistent `{ data, meta }` / `{ error }` JSON envelopes with `X-Request-ID` tracing.

- **System (root):** `GET /health`, `GET /ready`
- **Profiles (`/api/v1/profiles`):** CRUD + private portrait `GET`/`POST /{profile_id}/photo`
- **Consent (`/api/v1/profiles/{profile_id}/consent`):** view, grant, revoke (`story_storage`, `voice_cloning`)
- **Interviews (`/api/v1/interviews`):** categories, create, inspect, next question, complete
- **Recordings (`/api/v1/recordings`):** list, create, signed upload/audio URLs, complete upload, delete, transcribe, get/save transcript
- **Memories (`/api/v1`):** `POST /recordings/{recording_id}/extract-memories`, plus list, search, get, update, verify, sources, delete under `/memories`
- **Life Graph (`/api/v1`):** `GET /timeline/{profile_id}`, `GET /entities/{profile_id}`, `GET /memories/{memory_id}/events`
- **Chat & Companion (`/api/v1/chat`):** conversations & messages, `POST /{profile_id}/transcribe` (not archived), `POST /{profile_id}/companion`, `GET /{profile_id}/speech/{speech_id}`
- **Voices (`/api/v1/voices`):** list, create, get, test synthesis, approve, delete
- **Narration (`/api/v1/narration`):** create, get, signed audio URL, delete
- **Jobs (`/api/v1/jobs`):** get status, cancel

## Setup

### Prerequisites

1. Run `backend/migrations/001_initial_schema.sql`, then `002_vector_search.sql`,
   `003_family_sharing.sql` and `004_documents.sql`, in the Supabase SQL editor.
2. Copy `backend/.env.example` to `backend/.env`; fill in the Supabase and Sarvam
   values and set `STORAGE_BACKEND=supabase`.
3. Copy `frontend/.env.example` to `frontend/.env.local`; fill in the Supabase URL
   and anon key.
4. Run `.\start.ps1`, then open http://localhost:3000.
- **Python 3.12**
- **Node.js 20.9+**
- **FFmpeg** on `PATH` (not a pip package — used by `backend/services/audio.py` to split recordings over 30s and convert browser `webm` voice samples to WAV)

### Quick Start (Windows)

1. Run [`backend/migrations/001_initial_schema.sql`](backend/migrations/001_initial_schema.sql) in the Supabase SQL Editor.
2. Copy [`backend/.env.example`](backend/.env.example) to `backend/.env`; fill in the Supabase and Sarvam values and set `STORAGE_BACKEND=supabase`.
3. Copy [`frontend/.env.example`](frontend/.env.example) to `frontend/.env.local`; fill in `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
4. Run `.\start.ps1`, then open `http://localhost:3000`.

### Manual Commands

**Backend** (set `STORAGE_BACKEND=memory` in `backend/.env` to run locally without Supabase credentials):

```bash
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev                  # http://localhost:3000
```

Production build: `npm run build` followed by `npm run start`.

### Docker (Optional — Backend)

Docker is not required for local development, but [`backend/Dockerfile`](backend/Dockerfile) packages Python 3.12 + FFmpeg for container deployments (`.dockerignore` excludes `.env`, `.venv/`, caches, and `tests/`):

```bash
cd backend
docker build -t the-last-human-backend .
docker run --env-file .env -p 8000:8000 the-last-human-backend
```

## Tests

```bash
cd backend
.venv\Scripts\python.exe -m pytest -q
```

## Known Limits

- Background jobs and rate limiting assume a single server process.
- The spoken companion waits for a pause before answering; you cannot talk over it (tap the face to skip).
- A document can be up to 15 MB and 20 pages. Number hiding is pattern-based, so check the text.
- Spoken questions are sent to Sarvam for transcription and are not archived.
- Bulbul v4 Pro requires preview access on the Sarvam account.

## Credits

- Agent face: [OrbUI Two Eyes](https://orbui.dev/components/two-eyes), MIT licensed ([`frontend/lib/agent-LICENSE.txt`](frontend/lib/agent-LICENSE.txt)).
- Backdrop photo credit: [`frontend/public/hands-credit.txt`](frontend/public/hands-credit.txt).
