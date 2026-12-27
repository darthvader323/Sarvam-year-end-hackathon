# The Last Human

Preserve a family member's stories, then ask about them in another language and
hear an answer backed by the original recording. Built on Sarvam AI.

## What it does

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

Each memory in the Archive can also be narrated, with Bulbul v4 Pro or a
consented cloned voice.

## Architecture

```
frontend/  Next.js, Tailwind, Motion    sign-in via Supabase Auth
backend/   FastAPI                     Sarvam APIs, job runner, permissions
Supabase   Postgres + private storage  schema in backend/migrations
```

The browser never sees the Sarvam key or the Supabase service role key.

## Setup

You need Python 3.12, Node 20.9 or newer, and FFmpeg on your PATH.

1. Run `backend/migrations/001_initial_schema.sql`, then `002_vector_search.sql`
   and `003_family_sharing.sql`, in the Supabase SQL editor.
2. Copy `backend/.env.example` to `backend/.env`; fill in the Supabase and Sarvam
   values and set `STORAGE_BACKEND=supabase`.
3. Copy `frontend/.env.example` to `frontend/.env.local`; fill in the Supabase URL
   and anon key.
4. Run `.\start.ps1`, then open http://localhost:3000.

## Tests

```
cd backend
.venv\Scripts\python.exe -m pytest -q
```

## Known limits

- Background jobs and rate limiting assume a single server process.
- The conversation waits for a pause before answering; you cannot talk over it
  (tap the face to skip).
- Spoken questions are sent to Sarvam for transcription and are not archived.
- Bulbul v4 Pro requires preview access on the Sarvam account.

## Credits

The agent face is [OrbUI Two Eyes](https://orbui.dev/components/two-eyes), MIT
licensed (see `frontend/lib/agent-LICENSE.txt`).
