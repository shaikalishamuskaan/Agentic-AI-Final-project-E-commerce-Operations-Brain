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

## Backend checks

```powershell
Set-Location backend
uv sync --all-groups
uv run ruff check .
uv run pytest
```

## Frontend checks

```powershell
Set-Location frontend
npm ci
npm run build
```

The API and UI are intentionally small at this phase. Business functionality
will be added only in its corresponding approved roadmap phase.
