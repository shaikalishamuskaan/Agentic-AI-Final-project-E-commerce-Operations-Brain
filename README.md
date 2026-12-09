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
docker-compose -f infra/docker/docker-compose.yml up --build -d
```

The API health endpoint is `http://localhost:8000/health`; the Vite frontend is
at `http://localhost:5173`.

After the services are running, apply application-owned database migrations:

```powershell
docker-compose -f infra/docker/docker-compose.yml exec api uv run alembic upgrade head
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

## Frontend checks

```powershell
Set-Location frontend
npm ci
npm run build
```

The API and UI are intentionally small at this phase. Business functionality
will be added only in its corresponding approved roadmap phase.
