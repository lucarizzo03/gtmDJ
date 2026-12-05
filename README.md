# gtmDJ

A booking pipeline for emerging DJs. gtmDJ pulls booking inquiries from **Instagram DMs** and
**Gmail**. An AI agent (Claude) sorts out the real gig leads, extracts the details (date,
venue, city, fee, set length) and **drafts** replies. The DJ edits a draft and clicks **Send**.
Nothing goes out without that click. The app tracks every lead through the pipeline, records
booked gigs, and shows career stats: reply speed, conversion, fees and cities played.

```
backend/   FastAPI + SQLAlchemy + Alembic (uv), Claude agent, Gmail + Instagram connectors
frontend/  Next.js (App Router) + Tailwind, Supabase Auth
```

## How it works

1. **Ingest.** The worker polls Gmail every 2 minutes (incremental via `history.list`). Instagram DMs
   arrive through the Meta webhook (`/webhooks/meta`), with a 30-minute conversation backfill as a
   safety net.
2. **Agent** (`backend/app/agent/`). For each thread with new inbound messages:
   triage (is this a gig?), then extract booking details, then advance the stage
   (new → qualifying → negotiating), then write a **pending draft**. `booked` and `lost` are only
   ever *suggested*; the DJ confirms them. Leads that go quiet after the DJ replies get a
   follow-up draft (daily job).
3. **Send.** The only send path is `POST /drafts/{id}/send`. It runs when the DJ clicks Send,
   sends exactly the text they submitted, and can't fire twice. A test makes sure the agent
   package can't import a send path.
4. **Instagram window.** Meta allows replies within 24h of the last inbound DM, or within 7 days
   using the `HUMAN_AGENT` tag. After that, the UI disables Send and offers Copy so the DJ can
   reply in the Instagram app.

## Setup

### 1. Accounts you need
- **Supabase** project: Auth (email/password, optionally Google) + Postgres.
- **Google Cloud** OAuth client with the Gmail API enabled. Scopes: `gmail.readonly`,
  `gmail.send`. While the app is unverified, add your Gmail address as a test user.
  `gmail.readonly` is a restricted scope, so public launch needs Google's verification and
  security assessment.
- **Meta** app with *Instagram API with Instagram Login*. Permissions:
  `instagram_business_basic`, `instagram_business_manage_messages`. Subscribe the webhook to
  `messages`. In dev mode, add the DJ's Instagram Professional account as a tester. Going
  public needs App Review.
- **Anthropic** API access (`ant auth login` locally, or `ANTHROPIC_API_KEY`).

### 2. Backend
```bash
cd backend
cp .env.example .env        # fill in values
uv sync
uv run alembic upgrade head # creates tables + enables RLS on Supabase
uv run uvicorn app.main:app_factory --factory --reload --port 8000
uv run python -m app.worker # in a second terminal
```
Meta needs a public HTTPS URL for webhooks. Locally, use a tunnel (e.g. `cloudflared`/`ngrok`)
and set `BACKEND_URL` to it.

### 3. Frontend
```bash
cd frontend
cp .env.example .env.local  # fill in values
npm install
npm run dev                 # http://localhost:3000
```

## Tests
```bash
cd backend && uv run pytest          # all external services are mocked
cd frontend && npm test && npm run lint && npm run typecheck
```
