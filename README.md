# AI E-commerce Operations Brain

Local development scaffold for the modular-monolith application described in
the project specifications. This repository is being implemented in approved,
verifiable phases.

## Prerequisites

- Python 3.13
- uv
- Node.js and npm
- Docker Engine with the Docker Compose plugin (or `docker-compose`)

## Start the development services

Copy `.env.example` to `.env` and replace its local placeholders. From the
repository root, run:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml up --build -d
```

The API health endpoint is `http://localhost:8000/health`; the Vite frontend is
at `http://localhost:5173`.

After the services are running, apply application-owned database migrations:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml exec api uv run alembic upgrade head
Invoke-WebRequest -Uri http://localhost:8000/health/ready -UseBasicParsing
```

Configure `JWT_PRIVATE_KEY` and `JWT_PUBLIC_KEY` in `.env` with a matching RSA key pair in PEM format. Encode line breaks as `\n` in the environment values. The API signs access tokens with RS256. Keep the private key secret; only the API needs it. Refresh cookies use `HttpOnly`, `Secure` in non-local environments, and `SameSite=Strict`; this configuration intentionally does not use CSRF tokens.
To create the first administrator, set the three `BOOTSTRAP_ADMIN_*` values in
`.env`, then run this once after migrations:

```powershell
Set-Location backend
uv run python -m app.auth.bootstrap_admin
```

The bootstrap command refuses to run after any user exists. Remove the bootstrap
password from `.env` after the initial account is created. There is no public
registration endpoint.

## Backend checks

```powershell
Set-Location backend
uv sync --all-groups
uv run ruff check .
uv run pytest
```

## Dataset catalog and staging

Review available source records and license restrictions from `backend`:

```powershell
uv run python -m app.ingestion.cli catalog
```

After downloading Olist through Kaggle and extracting it under
`data/incoming/olist/`, stage an individual source CSV without changing the
downloaded file. Olist is licensed for non-commercial use only:

```powershell
uv run python -m app.ingestion.cli stage olist-brazilian-ecommerce `
  ..\data\incoming\olist\olist_orders_dataset.csv
```

The adapter preserves a checksum-verified raw copy, writes a profile and
idempotent batch manifest, stages valid rows, and quarantines rows missing
required source fields. After staging and reviewing all eight selected files,
apply the database migration and load canonical records:

```powershell
Set-Location backend
uv run alembic upgrade head
uv run python -m app.ingestion.cli load-olist
```

The canonical adapter keeps Olist timestamps as naive source-local values
because the source does not specify a timezone. Its sales summary groups by
source and currency, counts all order statuses, and calculates GMV from item
prices on delivered orders only; freight is excluded. Olist values remain BRL.
Olist has no reliable inventory, campaign, or support history, so those domains
remain unsupported. Olist use is restricted to non-commercial activity under
its recorded license.

## Isolated simulations

Simulation APIs are limited to `ADMIN` and `OPS_MANAGER` users. Create a
versioned scenario with `POST /api/v1/simulations/scenarios`, then start a run
with `POST /api/v1/simulations/runs` using its `scenario_id` and an integer
`seed`. Scenario configuration accepts a business start date, 1–90 day range,
currency, synthetic products and campaigns, and support ticket volume. Each run
stores separate events with `SIMULATED` origin, scenario/version, seed, run ID,
and generator version. Repeating the same scenario version and seed reproduces
the same structured events in a separate run; generated events never update
historical commerce rows.

Support tickets use deterministic template narratives by default. Optional
Groq enrichment is available through the run event narrative endpoint; set
`GROQ_API_KEY` and `GROQ_MODEL` in the backend environment to enable it. Only
controlled synthetic category and priority values are sent to Groq. Provider,
model, and prompt version are stored with the generated narrative.

To apply the additive simulation schema and rebuild the API container:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml run --rm api uv run alembic upgrade head
docker-compose --env-file .env -f infra/docker/docker-compose.yml up --build -d api
```

After logging in, create a scenario and run using the authenticated
`/api/v1/simulations/scenarios` and `/api/v1/simulations/runs` endpoints. Read
paginated run events from `/api/v1/simulations/runs/{run_id}/events`; pass
`event_type=support.ticket` to find support tickets for optional narrative
enrichment. Scenario version rows are immutable; make a new version when
changing the configuration. Run event records are stored separately from
historical commerce tables.

## Frontend checks

```powershell
Set-Location frontend
npm ci
npm run build
```

The first authenticated operations workspace and historical dashboard are
available. Investigation orchestration and AI-generated responses remain later
phase work.

## Phase 7 operations workspace

The Vite application at `http://localhost:5173` provides these authenticated
views:

- **Overview** reads `GET /api/v1/dashboard/overview` and labels each source,
  currency, date period, source timezone, business timezone, and metric version.
  Historical sources and currencies remain separate; an empty dataset is shown
  as `NO_DATA` instead of displaying fabricated values.
- **Assistant** stores private, owner-scoped conversations and user messages.
  Message history is available at `/api/v1/conversations/{id}/messages`. The
  investigation workflow is not connected yet, so the UI identifies saved
  messages as pending that later integration.
- **Simulations** is visible to `ADMIN` and `OPS_MANAGER` roles; **Team access**
  is visible only to `ADMIN`. The API continues to enforce these permissions.

The frontend keeps access tokens in memory, restores sessions through the
HttpOnly refresh cookie, and sends API requests through the Vite `/api` proxy.
To activate the source mounts on an existing Docker Compose deployment, run:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml up --build -d --force-recreate api frontend
```

## Phase 8 investigation graph

`POST /api/v1/investigations/analyze` runs the LangGraph investigation graph
synchronously and returns a typed, evidence-bearing report. It is a development
and evaluation endpoint: the report is not persisted, and it does not start a
durable workflow. Historical questions may omit dates to use detected source
coverage. Simulated or combined questions must include a run ID; run ownership
is checked by the API.

Example simulated request (send the access token from `/api/v1/auth/login` as a
Bearer token):

```json
{
  "question": "Did the sales decline coincide with inventory shortages or a paused campaign?",
  "data_mode": "SIMULATED",
  "simulation_run_id": "<run UUID>"
}
```

The Supervisor uses deterministic domain cues as the routing authority; a
configured Groq planner may help formulate investigation questions, but cannot
add unrelated domains when explicit cues match. Specialist calculations still
use read-only SQL/domain tools. Provider errors return an unavailable response;
the graph does not invent a completed report. Tool evidence includes source
version and ingestion batch for historical aggregates or run provenance for
synthetic events. Olist reviews are reported as feedback signals, not support
tickets; historical inventory and campaign findings remain unknown because
those source domains are absent.
