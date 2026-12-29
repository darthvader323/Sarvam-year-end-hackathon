<div align="center">

[![The Last Human: ask them while they can still answer](docs/poster.jpg)](https://sarvam-year-end-hackathon.amplify.app/)

### Keep your family's stories in their own voice, and ask about them years from now.

[**Open the app →**](https://sarvam-year-end-hackathon.amplify.app/) &nbsp;·&nbsp; [**Watch the story film**](https://cdn.jsdelivr.net/gh/darthvader323/Sarvam-year-end-hackathon@27203a721d82a38d1bf45cef774459045b635009/docs/demo/the-last-human-film.mp4) &nbsp;·&nbsp; [**Team demo on YouTube**](https://youtu.be/uFlhHFDRVKI?si=twGb-lhZiFRs1OmZ)

Built on **Sarvam AI** · 10 Indian languages · Consent before every recording

</div>

---

## The story

*A dramatised story, to show why this exists.*

Last Sunday, Meera's grandfather forgot the name of a shop.

He was telling her about his first bicycle, the one he bought in 1972 with his first railway salary. He has told that story a hundred times. This time he stopped in the middle: *"वो दुकान… क्या नाम था उसका…"* (that shop… what was it called…).

She had never written it down. She was always going to: after this deadline, after this week, tomorrow.

He is eighty-one. The stories are still there, but they have started to leave: a name, a street, a year. And it is not only the facts that go. It is how he says *beta*, and how he laughs just before the funny part.

So that evening she asked if she could keep them. He said, *"रख लो, बेटा। कहानियाँ रखने के लिए ही होती हैं।"* (Keep them. Stories are meant to be kept.)

The app asked him questions and he simply talked, in Hindi, the way he always has. One night, six hundred kilometres away, she missed him. So she asked him about the bicycle, and heard the answer.

Years later, a child will ask the same thing.

<div align="center">

[![Watch the 3-minute story film](docs/film-thumbnail.jpg)](https://cdn.jsdelivr.net/gh/darthvader323/Sarvam-year-end-hackathon@27203a721d82a38d1bf45cef774459045b635009/docs/demo/the-last-human-film.mp4)

<sub>A dramatised story with sample data. Every voice is synthetic. The product screens are the real app.</sub>

</div>

---

## Why it matters

Families lose their history quietly. Photographs survive; the voice explaining them does not. Recording apps give you a folder of audio files that nobody opens again, and typing up an elder's life is a job nobody finishes.

**The Last Human** does the work after the talking. The person just speaks, in their own language. The app writes it down, finds the memories inside it, places them on a timeline, and lets the family ask about them later, with the original recording behind the answer.

## How it works

```mermaid
flowchart LR
    A["They talk<br/>or you add a letter"] --> B["Sarvam writes<br/>it down"]
    B --> C["You check<br/>the words"]
    C --> D["Memories are<br/>found"]
    D --> E["Family approves<br/>each one"]
    E --> F["Ask, listen,<br/>explore"]
```

Nothing is used in an answer until someone in the family has approved it.

## Using it, step by step

1. **Sign up** at [sarvam-year-end-hackathon.amplify.app](https://sarvam-year-end-hackathon.amplify.app/) with your email, and confirm it.
2. **Add a family member.** Give their name, relationship, language and (optionally) a photograph, and confirm that they agreed to be recorded.
3. **Open Studio and start the interview.** Put the phone between you. It reads a question aloud, waits for them to finish, and asks a follow-up based on what they said. You can also record one story at a time or upload old audio.
4. **Check the transcript.** Fix names and places, then approve it, leave it for later, or reject it. The original recording is never altered.
5. **Add their papers.** Photograph a letter, diary page or certificate with **Documents**. Say whether they wrote it, it is about them, or it is an official record.
6. **Approve the memories** the app found. Reject anything it got wrong.
7. **Explore.** Browse the Archive, or walk through their life in the Life Graph.
8. **Talk.** Ask by voice and hear a reply in their style, or use **Check the facts** to type a question and see exactly which recording the answer came from.
9. **Invite the family.** Relatives join as viewers, editors or owners, and add the stories only they know.

## Features

| | What you get |
| --- | --- |
| 🎙️ **Guided interviews** | 10 life chapters, hands-free, with follow-up questions. They can switch language mid-conversation just by asking. |
| 📝 **Transcripts you control** | Verbatim original preserved; edit, approve, postpone or reject your copy. |
| 📄 **Letters and documents** | Photos and PDFs read by Sarvam Document AI. Identity and account numbers are hidden by pattern matching before saving. Writing by someone else is never quoted as the person's own words. |
| 🗂️ **Memory Archive** | Search and filter by category, decade and status; play the original recording or open the source document. |
| 🌌 **Life Graph** | A **Constellation** of memories, people and places, and a **River of life** across life stages. A year appears only if the source states it. |
| 🗣️ **Talk with them** | A voice companion built from their recorded memories and way of speaking, in their cloned voice once it is approved (a preset voice until then). |
| 🔎 **Check the facts** | Typed questions, answered from approved memories with the cited excerpt and one-click audio. It says plainly when they never told you. |
| 👨‍👩‍👧 **Family sharing** | Invite by email with viewer, editor or owner roles. |

## Trust comes first

A copy of someone's voice is a serious thing, so the app is built around their permission and the truth of what they said.

- **Consent first.** Story storage and voice cloning are separate permissions, and both can be revoked.
- **The family decides what is true.** Only approved memories reach an answer.
- **Sources stay attached.** Check the facts shows the words each answer came from.
- **It does not pretend.** Ask whether it is really them and it tells you it is an AI.
- **Private by default.** Recordings live in private storage and play through signed links; API keys stay on the server.

---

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

### Supported Languages (10)

Consistent support across interviews, mid-session switching, documents, voice-clone test phrases, typed script detection, small-talk replies, and insufficient-evidence fallbacks:

`hi-IN` (Hindi) · `en-IN` (English) · `bn-IN` (Bengali) · `ta-IN` (Tamil) · `te-IN` (Telugu) · `mr-IN` (Marathi) · `gu-IN` (Gujarati) · `kn-IN` (Kannada) · `ml-IN` (Malayalam) · `pa-IN` (Punjabi)

---

## For developers

Next.js 16 and React 19 on the front, a FastAPI modular monolith behind it, and Supabase for Postgres, `pgvector`, sign-in and private files.

<details>
<summary><b>Run it locally</b></summary>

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

## Tests & Checks

```bash
# Backend (pytest — 79 tests)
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

</details>

<details>
<summary><b>Architecture and project structure</b></summary>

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
├── docs/                            # Poster, story film and screenshots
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
│   └── tests/                       # Pytest suite (79 tests: auth, consent, documents, extraction, i18n, perf, usability)
└── frontend/
    ├── .env.example                 # Safe frontend env template
    ├── app/                         # Routes: /, /login, /reset, /family, /family/[id]
    ├── components/                  # 5 workspace tabs, Documents modal, live interview, scrolling meadow, ConfirmDialog
    ├── lib/                         # Typed API client (portrait fallback), 10-language helpers, voice streaming helpers
    └── public/                      # Static assets & credits
```

</details>

<details>
<summary><b>API reference</b></summary>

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

## Live Deployment & Demo

- **Demo Video (YouTube):** [Watch the demo](https://youtu.be/uFlhHFDRVKI?si=twGb-lhZiFRs1OmZ)
- **Web App (Frontend):** https://sarvam-year-end-hackathon.amplify.app *(AWS Amplify Gen 3, auto-deployed from `main`)*
- **API Base URL (Backend):** https://h3exuc4ve6.execute-api.ap-southeast-2.amazonaws.com *(API Gateway HTTP v2 → ALB → ECS Fargate)*
- **Health Checks:** [`/health`](https://h3exuc4ve6.execute-api.ap-southeast-2.amazonaws.com/health) · [`/ready`](https://h3exuc4ve6.execute-api.ap-southeast-2.amazonaws.com/ready)

</details>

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
- Film music: “Whispering wind” by zero-project (Jamendo), CC BY.
