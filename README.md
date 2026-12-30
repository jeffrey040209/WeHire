# WeHire

WeHire is an AI-assisted recruitment platform for HR teams and hiring managers. It covers the whole hiring
flow: drafting a vacancy, receiving applications, screening resumes against a scorecard, running interviews and
collecting feedback, and sending offers through to hire. AI drafts, extracts and recommends; people approve every
vacancy configuration and every candidate decision.

## Features

| Area | What it does |
|---|---|
| Vacancies | Role brief, AI-drafted job description and level-specific scorecards, market salary research, approval by assigned HR or hiring managers, intake open/close and archiving. |
| Project documents | Staff upload project files; they are chunked and embedded (pgvector) so vacancy drafting can use company context. |
| Candidate portal | Sign-up, browse vacancies, apply, upload a resume, answer mandatory questions, take the built-in DISC and IQ tests. |
| Screening | Source-linked resume evidence, deterministic eligibility checks, weighted rubric points per level, AI recommendation, staff decision (shortlist, hold, reject). |
| Pipeline | Kanban board from uploaded to hired, with stages derived from the records (never stored by hand). |
| Interviews | Scheduling with Google Calendar and Meet, invitations from the staff member's Gmail, documents to collect, prep sheets, a question bank, a live "in progress" view. |
| Interview feedback | 1–4 rating forms per question and competency. Interviewers marked "gives feedback" rate; HR can view only. People without an account fill in a personal no-login link. Decision after each round: next round, offer, hold or reject. |
| Offers | Offer email from Gmail with attachments, reply-by tracking, accepted (hired) or declined. |
| Insight | Home dashboard, hiring funnel to hired, analytics, notifications, a read-only staff assistant, candidate discovery across earlier applicants. |
| Administration | Accounts, roles, vacancy assignments, applications, audit history. |

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, Motion, dnd-kit, Lucide icons |
| Backend API | Python 3.12, FastAPI, Uvicorn, Pydantic and pydantic-settings |
| Database | PostgreSQL 17 with the **pgvector** extension; SQLAlchemy 2 with Psycopg 3; Alembic migrations |
| Background jobs | A separate Python worker on PostgreSQL job leases with retries and audit records (no message broker) |
| AI orchestration | LangGraph and LangChain core over any OpenAI-compatible chat API (`LLM_BASE_URL`) |
| Embeddings and reranking | `model_service/`: FastAPI with PyTorch and Transformers running Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B |
| Documents | pypdf, pypdfium2, defusedxml, Pillow, OpenCV (PDF/DOCX parsing and OCR of scanned pages) |
| Integrations | Google OAuth, Gmail and Calendar (Meet links); Tavily for salary research |
| Auth | WeHire accounts with opaque cookie sessions, CSRF checks and rate limits |
| Tooling | uv (Python), npm (Node 24), Docker and Docker Compose, pytest, ESLint, TypeScript |

## How it fits together

```text
Browser ──HTTPS──> Web (Next.js :3012) ──/api/* forwarded──> API (FastAPI :8012) ──> PostgreSQL + pgvector
                                                               │         ▲
                                                               │         └── Worker ×N (background jobs, same DB)
                                                               ├──> Model service (:8020, embeddings and reranking)
                                                               └──> LLM API, Google APIs, Tavily
```

- The browser only talks to the web app. Calls to `/api/*` go to the same address and Next.js forwards them to the
  API (`frontend/next.config.ts`), so one public address serves everything and session cookies stay first-party.
- Only the web app needs to be public. The API, worker, model service and database stay on the private network.
- The API and worker use the same image and the same database; the worker picks up queued jobs (screening,
  document processing, AI drafting).
- Secrets (database URL, API keys, Google client secret, token keys) are server-only. Only `NEXT_PUBLIC_*`
  settings reach the browser.

## Repository layout

```text
backend/            FastAPI app, worker, Alembic migrations, tests (uv)
  app/api/routes/   HTTP endpoints
  app/services/     Business rules (screening, interviews, offers, feedback, ...)
  app/crud/         Database queries
  app/models/       SQLAlchemy models
  app/workers/      Background job worker and health check
  alembic/versions/ Database migrations
  scripts/          One-off commands (seed_admin)
frontend/           Next.js app (src/app pages, src/components, src/lib API clients)
model_service/      Local Qwen embedding and reranking service
compose.yaml        Local development stack
.env.example        Every setting, with comments
```

## Run locally

**Prerequisites:** Docker Desktop (or Docker Engine with Compose v2), [uv](https://docs.astral.sh/uv/), Node 24 with
npm, Python 3.12.

1. **Settings.** Copy the template and fill in private values (database password and matching `DATABASE_URL`,
   API keys, Google client):

   ```bash
   cp -n .env.example .env
   ```

2. **Start the stack** (PostgreSQL, API, worker, web; source reloads on save):

   ```bash
   docker compose up --build -d
   ```

3. **Apply migrations.** Migrations never run automatically, including on the first start:

   ```bash
   docker compose run --rm backend uv run --locked alembic upgrade head
   ```

4. **Start the model service** (natively, so it can use Apple MPS). Docker reaches it at `host.docker.internal:8020`:

   ```bash
   cd model_service && uv sync --locked && uv run --locked python run.py
   ```

   The models download on first start (about 2.5 GB). `LOCAL_MODEL_API_KEY` must match in both places (shared root `.env`).

5. **Create the first administrator**: set `BOOTSTRAP_TOKEN` (32+ random characters) in `.env`, restart the
   backend and open <http://localhost:3012/setup>, or use `scripts.seed_admin` (see Deploy). Clear the token afterwards.

| Service | Address |
|---|---|
| Web | <http://localhost:3012> |
| API docs | <http://localhost:8012/docs> |
| PostgreSQL | `127.0.0.1:54312` |

Everyday commands:

```bash
docker compose logs -f backend worker frontend      # logs
docker compose restart backend worker               # after backend code changes that need a restart
docker compose up -d backend worker                 # after changing .env
docker compose up --build -d backend                # after changing pyproject.toml / uv.lock
docker compose up --build -d frontend               # after changing package.json / package-lock.json
docker compose down                                 # stop (keeps the database volume)
```

Never use `docker compose down -v` or delete the `postgres_data` volume: that erases the database.

### Tests and checks

```bash
# Backend (from backend/). PostgreSQL tests are skipped unless TEST_DATABASE_URL points to a NEW, EMPTY database.
uv run --locked pytest -q

# Frontend (from frontend/)
npx tsc --noEmit
npm run lint
npm run build
```

### Sharing a local stack through a tunnel

For a quick demo through ngrok or Cloudflare Tunnel, forward port 3012, add the tunnel's exact `https://` address to
`CORS_ORIGINS`, set `NEXT_PUBLIC_ASSESSMENT_ORIGIN` to it, use `AUTH_COOKIE_SECURE=true` and run
`docker compose up -d backend frontend`. Never wildcard a tunnel domain in `CORS_ORIGINS`.

## Deploy (staging and production)

Use the same repository for both: branch `staging` deploys to staging, `main` to production. Each environment has
its own server settings (`.env`), its own database and its own secrets. `compose.yaml` is for local development
only; deployments use the `prod` images below.

### Build the images

Build once per release and use the same images in each environment; only settings differ.

```bash
docker build --target prod -t wehire-backend backend     # API and worker
docker build --target prod -t wehire-frontend frontend   # Next.js standalone server
docker build -t wehire-model-service model_service       # embeddings and reranking
```

`NEXT_PUBLIC_*` values and the `/api` forwarding target are fixed when the web image is built. The web image forwards
`/api` to `http://backend:8012`; pass `--build-arg INTERNAL_API_URL=…` if the API has another private address, and
`--build-arg NEXT_PUBLIC_ASSESSMENT_ORIGIN=https://<site>` for assessment links.

The model image downloads its weights on first start; add `--build-arg PRELOAD_MODELS=true` to bake them in (then set
`HF_HUB_OFFLINE=1`) when the server has no internet. Without preloading, mount a volume at `/opt/models`.

### Services to run

| Service | Image | Command | Port | Exposure | Notes |
|---|---|---|---|---|---|
| Web | wehire-frontend | default | 3012 | **Public, behind HTTPS** | Health: `/sign-in` |
| API | wehire-backend | default (uvicorn) | 8012 | Private | Health: `/health`. `WEB_CONCURRENCY` for more processes |
| Worker | wehire-backend | `python -m app.workers.process_jobs` | – | Private | Run `WORKER_REPLICAS` copies (3 today). Health: `python -m app.workers.healthcheck` |
| Model service | wehire-model-service | default | 8020 | Private | At least 8 GB memory; one container, one process |
| PostgreSQL 17 | e.g. `pgvector/pgvector:pg17` | – | 5432 | Private | Needs the **pgvector** extension, a persistent volume and backups |

### Settings

Start from `.env.example`. Values that differ from local development:

| Setting | Staging / production |
|---|---|
| `APP_ENV` | `production` |
| `CORS_ORIGINS` | `["https://<site address>"]` |
| `NEXT_PUBLIC_API_URL` | `/api` |
| `NEXT_PUBLIC_ASSESSMENT_ORIGIN` | `https://<site address>` |
| `INTERNAL_API_URL` | `http://backend:8012` (the API's private address) |
| `GOOGLE_REDIRECT_URI` | `https://<site address>/api/staff/google/callback` |
| `AUTH_COOKIE_SECURE` | `true` |
| `TRUSTED_PROXIES` | the web container plus the HTTPS proxy or load balancer in front of it |
| `DATABASE_URL` | the environment's own database, e.g. `postgresql+psycopg://wehire:<password>@postgres:5432/wehire_staging` |
| `LOCAL_MODEL_BASE_URL` | `http://model-service:8020` |
| `PIPELINE_TRACE` | `off` (`full` prints resume text and is refused in production) |
| New secrets per environment | `POSTGRES_PASSWORD`, `BOOTSTRAP_TOKEN`, `GOOGLE_TOKEN_KEY`, `LOCAL_MODEL_API_KEY` (32+ characters) |

Changing `GOOGLE_TOKEN_KEY` later disconnects every staff member's Google account.

### Deploy steps

1. Point the site address (DNS) at the server and put HTTPS in front of the web container.
2. Start PostgreSQL, then apply migrations before starting or restarting the API and worker, on every deploy.
   Run it as a one-off container on the same private network as the database (or as a one-off task in your
   orchestrator):

   ```bash
   docker run --rm --network <private network> --env-file .env wehire-backend alembic upgrade head
   ```

3. First deploy only: create the first administrator. Set the email and password at the top of
   `backend/scripts/seed_admin.py` (or use `/setup` with `BOOTSTRAP_TOKEN`). It is safe to rerun; it does nothing
   once an administrator exists. Change the password after the first sign-in.

   ```bash
   docker run --rm --network <private network> --env-file .env wehire-backend python -m scripts.seed_admin
   ```

4. Start the model service, API, workers and web. Check the health endpoints.
5. In Google Cloud Console (Google Auth Platform → Clients), add `GOOGLE_REDIRECT_URI` to the client's authorised
   redirect URIs and the domain to the consent screen. Without this, Connect Google, Gmail sending and Meet links fail.
6. Sign in, create staff accounts, connect Google, and send a test interview invite and feedback link to yourself.

Outbound network access needed: the LLM endpoint in `LLM_BASE_URL`, Google APIs, Tavily, and Hugging Face for the
first model download.

## Working rules

- **Branches:** work on `staging`; open a pull request from `staging` to `main` for production. Do not push to
  `main` directly.
- **Migrations:** add a new Alembic revision for every schema change (revision IDs ≤ 32 characters). Never edit a
  migration that has been applied anywhere, never reset a database, and apply migrations explicitly.
- **Secrets:** never commit `.env` or any `.env.*` file (only `.env.example`). Never prefix a secret with
  `NEXT_PUBLIC_`.
- **Deletes are soft:** records carry `deleted_at` and are hidden by a global filter; nothing user-facing is
  hard-deleted.
- **Dependencies:** pin versions; update `uv.lock` / `package-lock.json` and rebuild the affected image.
- **Imports** go at the top of each file, including tests.

## Product rules

- Assigned HR and assigned hiring managers can both approve vacancy configurations, scorecards, questionnaires and
  candidate decisions. AI never approves on anyone's behalf. Account and role management is administrator-only.
- Candidate inputs are final after the first successful submission per application: one resume, one set of
  mandatory answers, one DISC and one IQ result.
- A candidate can apply again to the same vacancy six calendar months after their latest application. Earlier
  attempts stay intact.
- Built-in DISC and IQ results describe the candidate, not the role, so a result from the last six months is reused
  across their other applications.
- DISC and IQ never affect eligibility, rubric points, recommendations or ranking.
- Rubric points come from resume evidence; they are not a hiring probability. Staff make every decision.
- The offer salary is recorded as agreed with the candidate; the salary research band is only a reference for
  drafting the vacancy.
