# The Last Human

Preserve a family member's stories in their own voice, bring in old letters and documents with Sarvam Document AI, ask about their life in another language, and hear answers grounded in the original source. Built on **Sarvam AI**.

## Live Deployment & Demo

- **Demo Video (YouTube):** [Watch the demo](https://youtu.be/uFlhHFDRVKI?si=twGb-lhZiFRs1OmZ)
- **Web App (Frontend):** https://sarvam-year-end-hackathon.amplify.app *(AWS Amplify Gen 3, auto-deployed from `main`)*
- **API Base URL (Backend):** https://h3exuc4ve6.execute-api.ap-southeast-2.amazonaws.com *(API Gateway HTTP v2 → ALB → ECS Fargate)*
- **Health Checks:** [`/health`](https://h3exuc4ve6.execute-api.ap-southeast-2.amazonaws.com/health) · [`/ready`](https://h3exuc4ve6.execute-api.ap-southeast-2.amazonaws.com/ready)

## Screenshots

### Landing & Sign In
| Landing Page *(scrolling golden-hour meadow)* | Sign In |
| :---: | :---: |
| ![The Last Human landing page](docs/screenshots/landing.png) | ![The Last Human sign-in page](docs/screenshots/login.png) |

### Family Dashboard & Memory Studio
| Family Dashboard | Studio *(Hindi prompt & Documents button)* |
| :---: | :---: |
| ![Family dashboard](docs/screenshots/family.png) | ![Studio tab with Hindi starter question and Documents button](docs/screenshots/studio.png) |

### Memory Archive & Voice Companion
| Memory Archive | Talk with \<name\> *(Voice Companion)* |
| :---: | :---: |
| ![Memory archive with approved stories](docs/screenshots/archive.png) | ![Talk with DADA voice companion](docs/screenshots/talk.png) |

### Life Graph *(Constellation & River of life)*
| Constellation | River of life |
| :---: | :---: |
| ![Life Graph constellation](docs/screenshots/life-graph.png) | ![Life Graph river of life](docs/screenshots/river-of-life.png) |

### Grounded Q&A *(Check the facts)*
![Check the facts with English answer and cited Hindi/English sources](docs/screenshots/check-the-facts.png)

---

## What It Does

The landing page opens with a **scrolling golden-hour voxel meadow** (`story-letter.tsx`, `story-particles.tsx`, `still-sunset-meadow.tsx`) leading into each family member's private workspace with **5 tabs** (Archive and Life Graph display cached results immediately when reopened):

1. **Studio** — Guided oral-history recording across **10 categories** (*Childhood, Family, Education, Friendships, Career, Relationships, Traditions, Life Milestones, Life Lessons, Hopes & Aspirations*), plus **Documents**:
   - Upload existing audio or record manually, then edit and approve the transcript (the original verbatim transcript is always preserved).
   - Run a **hands-free AI interview** that reads questions aloud, listens with silence detection, saves each answer, extracts memories in the background, and asks personalized follow-ups.
   - Starts in the person's `preferred_language` and supports **mid-interview spoken language switching** on explicit request (persisted on the interview, with an active language chip in the live UI).
   - **Documents:** Click **Documents** in Studio to upload a photo or PDF of a letter, diary, certificate, or note (up to 15 MB / 20 pages). **Sarvam Document AI** reads it; you label authorship (*Written by them*, *Written about them*, or *Official record*) and review/edit the extracted text. Pattern-based redaction hides identity and account numbers before saving. Memories then wait for approval like any recording. **Only their own recordings** shape voice cloning and speaking style — writing by someone else is never quoted as their words.
2. **Archive** — Search and filter extracted memories by category, decade, and verification status. Edit title/summary, listen to the original recording (or open the source document), narrate with Bulbul v4 Pro or a consented cloned voice, and approve, reject, or delete memories with centered `ConfirmDialog` popups.
3. **Life Graph** — Interactive **Constellation** and **River of life** views linking memories, people, and places across 6 life stages. Years are shown only when explicitly stated in the source.
4. **Talk** — Two conversation modes:
   - **Talk with \<name\>** *(voice-only)*: First-person AI portrayal built from recorded memories and speaking style, streamed in the person's approved cloned voice (or preset voice until approved) in the language the user speaks.
   - **Check the facts** *(typed)*: Evidence-grounded Q&A (`grounded-chat-v3`) with exact cited excerpts and one-click original audio playback. Users can pick any of the 10 output languages or leave it on **Answer in my language** (auto-detected). A dominant-script Mayura fallback ensures replies stay in the requested language even when the question or memories are in another script.
5. **Settings** — Manage profile details, portrait (with `<img>` decode fallback for mobile gallery JPEGs, isolated optional-photo errors, and proper oversized-image handling), `story_storage` / `voice_cloning` consent, cloned voice creation/testing/approval/deletion, and **family sharing** (owners invite relatives by email as `viewer`, `editor`, or `owner`; optional `SMTP_*` variables send invitation emails).

### Supported Languages (10)

Consistent support across interviews, mid-session switching, documents, voice-clone test phrases, typed script detection, small-talk replies, and insufficient-evidence fallbacks:

`hi-IN` (Hindi) · `en-IN` (English) · `bn-IN` (Bengali) · `ta-IN` (Tamil) · `te-IN` (Telugu) · `mr-IN` (Marathi) · `gu-IN` (Gujarati) · `kn-IN` (Kannada) · `ml-IN` (Malayalam) · `pa-IN` (Punjabi)

---

## Sarvam AI Integrations

All Sarvam API calls run exclusively on the backend (`httpx`), never in the browser:

| Service | Model / API | Endpoint | Role |
| --- | --- | --- | --- |
| `SaarasService` | `saaras:v4` | Speech-to-Text REST | Transcription (`transcribe`, `verbatim`, `codemix`, `translate`, `translit`), timestamps, `keyterms`, auto language detection, and chunking for recordings >29s |
| `DocumentAIService` | Document AI | `/doc-ai/v1/job` | OCR for printed/handwritten letters, diaries, certificates, and PDFs (up to 15 MB / 20 pages) with `Idempotency-Key` polling |
| `SarvamLLMService` | `sarvam-105b-conversations` | Chat Completions | Adaptive follow-up interviews (`interview-followup-v3` with explicit language switching), structured memory/entity/event extraction (recordings & documents), grounded Q&A (`grounded-chat-v3`), and Companion replies |
| `MayuraService` | `mayura:v1` | `/translate` | Concurrent, cached localization of Studio starter questions across all 10 languages, script-mismatch safeguards for mid-interview switches and Check the facts replies, and cross-language retrieval queries |
| `EmbeddingService` | `embeddinggemma-2` | `/v2/embeddings` | Multilingual semantic embeddings (`vector(768)` in Supabase `pgvector`) for finding memories by meaning |
| `BulbulProService` | `bulbul:v4-pro` (`shubh_hi_stories_mixed`) | `/text-to-speech` | Warm, expressive narration for interview questions and story answers with emotion tags and sentence-boundary chunking (`<= 500` chars) |
| `BulbulProService.stream()` | `bulbul:v3` (`shubh`) | `/text-to-speech/stream` | Low-latency linear16 PCM streaming fallback for real-time preset voice replies in Companion chat |
| `VoiceCloningService` | Instant Voice Cloning | `/voices/create`, `/voices/clone/stream` | Consent-gated voice cloning from a 5–20s sample (converts non-WAV uploads via FFmpeg) and 24 kHz linear16 mono PCM streaming synthesis |

---

## Architecture

### Production Deployment
- **Frontend:** AWS Amplify Gen 3 (`ap-southeast-2`), auto-deployed from GitHub `main` (`root: frontend`).
- **Backend API & Worker:** Separate AWS ECS Fargate services (`sarvam-backend-service` with `JOB_EXECUTION_MODE=api`, `sarvam-worker-service` for background jobs), fronted by API Gateway HTTP v2 → ALB, images in ECR, secrets in AWS Secrets Manager.
- **Database, Auth & Storage:** Supabase Mumbai (`ap-south-1`) with PostgreSQL + `pgvector`, JWT Auth, and private `original-recordings` / `generated-audio` buckets.
- **Performance & Production Hardening:** Batched entity reads, parallelized auth/profile/voice signed-URL calls, column projections, auth-gated `TTLCache` with invalidation on writes, thread-safe pooled `httpx` clients, graceful executor drain before closing HTTP pools, and verified-JWT + trusted-proxy (`TRUSTED_PROXY_HOPS`) rate limiting.

### Local Development
```text
frontend/   Next.js 16, React 19, Tailwind CSS v4, Motion   (Supabase Auth sign-in)
backend/    FastAPI modular monolith                        (Sarvam APIs, job runner, RBAC, consent)
Supabase    PostgreSQL + pgvector + Auth + private Storage  (4 SQL migrations)
start.ps1   Windows launcher for backend (:8000) + frontend (:3000)
```

> **Security:** The browser never receives `SARVAM_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, or `SUPABASE_JWT_SECRET`. Only `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY` belong in `frontend/.env.local`.

### Project Structure

```text
├── README.md
├── start.ps1
├── docs/screenshots/                # Live site screenshots embedded in README
├── backend/
│   ├── main.py                      # FastAPI app factory, middleware, routers, stale-job recovery
│   ├── requirements.txt             # Python 3.12 dependencies
│   ├── Dockerfile & .dockerignore   # Container image (bundles FFmpeg)
│   ├── .env.example                 # Safe backend env template
│   ├── core/                        # Config, Supabase client, DI, TTLCache, JWT auth, RBAC, errors, logging, rate limit
│   ├── models/                      # Domain enums, 10 interview categories, Bulbul emotion tags
│   ├── migrations/
│   │   ├── 001_initial_schema.sql   # 19-table schema, pg_trgm, FTS/GIN, RLS, RPCs & storage buckets
│   │   ├── 002_vector_search.sql    # pgvector extension, vector(768) embeddings & match_memory_chunks RPC
│   │   ├── 003_family_sharing.sql   # family_invites table & email columns
│   │   └── 004_documents.sql        # document_meta jsonb, 'document' recording type & 'document_reading' job type
│   ├── prompts/                     # Interview (v3), cleaning, extraction, grounded chat (v3) & companion prompts
│   ├── repositories/                # Repository protocol + in-memory & Supabase implementations
│   ├── schemas/                     # Pydantic request/response models
│   ├── services/                    # Sarvam adapters (incl. Document AI & redaction), audio, retrieval, chat, small talk, mailer
│   ├── workers/                     # Background job runner & task handlers (incl. document_reading)
│   ├── routes/                      # System + /api/v1 routers
│   └── tests/                       # Pytest suite (78 tests: auth, consent, documents, extraction, i18n, perf, usability)
└── frontend/
    ├── .env.example                 # Safe frontend env template
    ├── app/                         # Routes: /, /login, /reset, /family, /family/[id]
    ├── components/                  # 5 workspace tabs, Documents modal, live interview, scrolling meadow, ConfirmDialog
    ├── lib/                         # Typed API client (portrait fallback), 10-language helpers, voice streaming helpers
    └── public/                      # Static assets & credits
```

---

## API Overview

Interactive OpenAPI docs run at `http://localhost:8000/docs`. Responses use `{ data, meta }` / `{ error }` JSON envelopes with `X-Request-ID` tracing.

- **System (root):** `GET /health`, `GET /ready`
- **Profiles (`/api/v1/profiles`):** CRUD + private portrait `GET`/`POST /{profile_id}/photo`
- **Consent (`/api/v1/profiles/{profile_id}/consent`):** view, grant, revoke (`story_storage`, `voice_cloning`)
- **Family Sharing:** `GET`/`POST /api/v1/profiles/{profile_id}/members`, `PATCH`/`DELETE /{profile_id}/members/{member_id}`, `GET /api/v1/invites`, `POST /api/v1/invites/{invite_id}/accept|decline`
- **Interviews (`/api/v1/interviews`):** `GET /categories?language=...`, create, inspect, `POST /{interview_id}/next-question` (returns `language` + `language_switched`), `POST /{interview_id}/complete`
- **Recordings (`/api/v1/recordings`):** list, create, signed upload/audio URLs, complete upload, delete, transcribe, get/save transcript
- **Documents (`/api/v1/documents`):** list/create, `GET /{document_id}/file` (signed original URL), `POST /{document_id}/read` (Sarvam Document AI OCR job), `GET`/`DELETE /{document_id}`
- **Memories (`/api/v1`):** `POST /recordings/{recording_id}/extract-memories`, plus list, search, get, update, verify, sources, delete under `/memories`
- **Life Graph (`/api/v1`):** `GET /timeline/{profile_id}`, `GET /entities/{profile_id}`, `GET /memories/{memory_id}/events`
- **Chat & Companion (`/api/v1/chat`):** conversations & messages, `POST /{profile_id}/transcribe` (not archived), `POST /{profile_id}/companion`, `GET /{profile_id}/speech/{speech_id}`
- **Voices (`/api/v1/voices`):** list, create, get, test synthesis, approve, delete
- **Narration (`/api/v1/narration`):** create, get, signed audio URL, delete
- **Jobs (`/api/v1/jobs`):** get status, cancel

---

## Local Setup

### Prerequisites
- **Python 3.12**
- **Node.js 20.9+**
- **FFmpeg** on `PATH` (used by `backend/services/audio.py` to split recordings >29s and convert browser `webm` audio to WAV)

### Quick Start (Windows)
1. Run the SQL migrations **in order** in the Supabase SQL Editor:
   - [`backend/migrations/001_initial_schema.sql`](backend/migrations/001_initial_schema.sql)
   - [`backend/migrations/002_vector_search.sql`](backend/migrations/002_vector_search.sql)
   - [`backend/migrations/003_family_sharing.sql`](backend/migrations/003_family_sharing.sql)
   - [`backend/migrations/004_documents.sql`](backend/migrations/004_documents.sql)
2. Keep **Confirm email** enabled in Supabase Auth.
3. Copy [`backend/.env.example`](backend/.env.example) to `backend/.env`; fill in your Supabase and Sarvam credentials, set `STORAGE_BACKEND=supabase`, and optionally set `SMTP_*` for invitation emails (`CORS_EXTRA_ORIGINS` adds extra allowed preview origins).
4. Copy [`frontend/.env.example`](frontend/.env.example) to `frontend/.env.local`; fill in `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
5. Run `.\start.ps1`, then open `http://localhost:3000`.

### Manual Commands

**Backend** (set `STORAGE_BACKEND=memory` in `backend/.env` to run locally without Supabase):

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

### Docker (Backend)

[`backend/Dockerfile`](backend/Dockerfile) packages Python 3.12 + FFmpeg (`.dockerignore` excludes `.env`, `.venv/`, caches, and `tests/`):

```bash
cd backend
docker build -t the-last-human-backend .
docker run --env-file .env -p 8000:8000 the-last-human-backend
```

---

## Tests & Checks

```bash
# Backend (pytest — 78 tests)
cd backend
.venv\Scripts\python.exe -m pytest -q

# Frontend (TypeScript)
cd frontend
npx tsc --noEmit
```

### Verified Production Benchmarks (`ap-southeast-2` → `ap-south-1`)

Measured against the live Sydney ECS deployment (`sarvam-backend:6` → `sarvam-backend:9`, read-only, zero Sarvam spend; `:10` is currently live with PR #15 and migration `004`):

| Endpoint / Ramp | Before (`:6`) | After (`:9`) |
| --- | ---: | ---: |
| `GET /timeline/{id}` | 4,105–4,188 ms | **1,264 ms** cold / **574–1,345 ms** warm |
| `GET /profiles/{id}` | 1,929–1,930 ms | **935 ms** cold / **798–858 ms** warm |
| `GET /voices` | 1,839–1,969 ms | 1,719 ms cold / **837–1,353 ms** warm |
| `GET /recordings` | 1,078–1,083 ms | **798 ms** cold / **763–867 ms** warm |
| `GET /profiles` | 1,031–1,050 ms | **763 ms** cold / **772–775 ms** warm |
| Auth GETs `c=10` | 4.0 RPS · p50 1,766 ms · p95 5,016 ms | **8.2 RPS · p50 845 ms · p95 1,538 ms** |

Stress tests also verified: **0 duplicate executions** across 40 concurrent `JobRunner` jobs, **1 unique job / 19 hits** in a 20-thread idempotency race, lease recovery with stale-worker fencing, **180/180** auth/RBAC matrix matches, exact **`300×200 / 10×429`** per-user rate limiting, **505/505 `200 OK`** on production read-only ramps, and **7/7** live Sarvam API checks (including `bn` → `hi-IN` enforcement on `grounded-chat-v3`).

---

## Known Limits

- Live spoken Companion waits for a pause before replying (tap the face to skip/interrupt).
- Documents support up to 15 MB and 20 pages; ID/account-number hiding is pattern-based, so review extracted text before approving.
- Spoken questions in Talk are sent to Sarvam for transcription and are not archived.
- `bulbul:v4-pro` is REST-only (≤500 chars/request, preview access required); real-time preset voice chat uses `bulbul:v3` streaming for lower latency.
- Instant Voice Cloning quality depends heavily on a clean, unclipped source recording.
- Typed script auto-detection in **Check the facts** defaults Devanagari text without audio to `hi-IN` (shared with Marathi); use the language dropdown to explicitly select `mr-IN`.
- Cross-region database round trips (ECS Sydney ↔ Supabase Mumbai) remain the primary floor (~250–350 ms per uncached query).

## Credits

- Agent face: [OrbUI Two Eyes](https://orbui.dev/components/two-eyes), MIT licensed ([`frontend/lib/agent-LICENSE.txt`](frontend/lib/agent-LICENSE.txt)).
- Backdrop photo credit: [`frontend/public/hands-credit.txt`](frontend/public/hands-credit.txt).
