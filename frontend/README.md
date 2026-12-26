# The Last Human — Web App

Next.js 16 (React 19, Tailwind CSS v4, Motion) frontend for **The Last Human**.

## Prerequisites

- **Node.js 20.9+**
- Running backend API (default `http://localhost:8000/api/v1`)
- Supabase project (for Auth sign-in)

## Setup

```bash
cd frontend
npm install
cp .env.example .env.local   # On Windows PowerShell: copy .env.example .env.local
```

Set the public environment variables in `.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_SUPABASE_URL=https://<your-project>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<your-anon-key>
```

> Only the Supabase **anon / publishable** key belongs here. Never put the service role key or `SARVAM_API_KEY` in frontend env files.

## Commands

```bash
npm run dev     # Start dev server at http://localhost:3000
npm run build   # Production build
npm run start   # Serve the production build
```

From the repository root on Windows, you can also run `.\start.ps1` to launch both the backend and frontend together.

## Routes & Structure

- `app/page.tsx` — Landing page
- `app/login/page.tsx` & `app/reset/page.tsx` — Supabase Auth sign-in and password reset
- `app/family/page.tsx` — Family member list and profile creation
- `app/family/[id]/page.tsx` — Person workspace with 7 tabs: **Studio**, **Archive**, **Life Graph**, **Ask** (typed + spoken companion), **Keepsakes**, **Cinema**, and **Settings**
- `components/` — Tab views, audio recorder/player, companion orb (`two-eyes.tsx`), and visual backdrops
- `lib/` — Typed API client (`api.ts`), voice/streaming helpers (`voice.ts`, `voice-copy.ts`), and shared types (`types.ts`)
