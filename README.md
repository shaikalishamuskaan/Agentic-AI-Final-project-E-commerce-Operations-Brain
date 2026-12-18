# AI E-commerce Operations Brain

A local, evidence-first operations assistant built around the synthetic NovaMart v1 dataset. The app answers business questions from normalized historical records, investigates across domains, proposes simulation-only actions for a separate human approver, and recalls saved incidents.

For a plain-language explanation of the whole project, its layered architecture, flows, data modes, dataset, and ER overview, read the [Project Guide](PROJECT_GUIDE.md). The detailed architecture is in [HLD_v3.md](HLD_v3.md), and the database/API implementation details are in [LLD_v3.md](LLD_v3.md).

## What happens when someone asks a question

1. React sends an authenticated request to FastAPI.
2. The investigation is saved to PostgreSQL with an outbox record.
3. Temporal starts a durable workflow and invokes the LangGraph investigation.
4. The supervisor routes to domain specialists. Specialists use deterministic SQL analytics for sales, inventory, campaigns/promotions, payments, customer support and memory.
5. Reflection checks for missing evidence and unsupported claims. The API returns a structured report with findings, source provenance, metrics and limitations.
6. Actions follow a separate path: a typed proposal targets a simulation run, another authorized user approves it, and Temporal applies one idempotent simulated effect. Historical source rows are never changed.

## Local setup

Prerequisites: Python 3.13, uv, Node.js/npm, and Docker Compose. Copy `.env.example` to `.env`, configure local credentials and a matching RS256 key pair, then start services:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml up --build -d
docker-compose --env-file .env -f infra/docker/docker-compose.yml exec api uv run alembic upgrade head
Invoke-WebRequest -UseBasicParsing http://localhost:8000/health/ready
```

Create the first administrator once, after migrations, by setting `BOOTSTRAP_ADMIN_*` values in `.env`:

```powershell
Set-Location backend
uv run python -m app.auth.bootstrap_admin
```

Remove the bootstrap password from `.env` after the account is created. Open the app at `http://localhost:5173`; Swagger is at `http://localhost:8000/docs`.

## NovaMart data

The selected input is the user-provided archive extracted under `data/incoming/novamart-v1/`. It contains 22 CSVs and 1,030 rows. The importer verifies the manifest checksums, row counts and relationships, then stores records in 22 normalized PostgreSQL tables as historical data. Ground-truth answers are excluded from production queries.

The archive does not state its license or original creator. Keep it local for the non-commercial prototype until those terms are confirmed. The data describes one fictional store, INR and Asia/Kolkata, from 2026-09-02 to 2026-11-30. It is not real EPAM data and cannot support live, regional or multi-year claims.

If a fresh database needs loading, create an administrator first, then run from `backend`:

```powershell
uv run python -m app.ingestion.cli load-novamart
```

Import is checksum-verified and idempotent. It does not create a simulation run. The current PostgreSQL source catalog contains NovaMart only.

## Product views

- **Overview** reads the NovaMart dashboard: net paid sales, orders, AOV, stock warnings, campaign ROAS, payment failures, customer ratings and promotion orders. It shows the date range and metric limitations.
- **Assistant** supports historical investigations with optional explicit date bounds and displays a plain-English summary, domain findings, evidence and uncertainty. Operators can also choose a simulation run for simulated or combined investigations.
- **Simulations** starts a deterministic what-if run with inventory, simulated daily sales/payment aggregates, campaigns and support events. The starter scenario links source product, warehouse and campaign IDs; all generated outcomes remain run-scoped and separate from the synthetic source dataset.
- **Action approvals** shows typed proposals and their approval/execution status. The submitter cannot approve their own proposal.
- **Incident memory** lists saved operator incidents and whether outcomes were measured. Similarity is context; it is not proof that a previous action caused an outcome.

Sample questions include “Which categories had the most paid sales?”, “What payment failure reasons were recorded?”, “Which products need a stock review?”, and “What sales were associated with FESTIVE20?”. State the period when asking; the complete available date range is shown in the Overview.

## Useful API routes

- `GET /api/v1/dashboard/novamart`
- `POST /api/v1/investigations` and `GET /api/v1/investigations/{id}/report`
- `GET /api/v1/simulations/catalog`, `POST /api/v1/simulations/scenarios`, `POST /api/v1/simulations/runs`
- `/api/v1/action-proposals` for propose, approve and execute operations
- `POST /api/v1/incidents/learn`, `GET /api/v1/incidents`, and `POST /api/v1/incidents/{id}/outcomes`

All protected routes require a bearer token. Temporal keeps investigations and actions durable; PostgreSQL is authoritative. Qdrant is the incident similarity index. LangSmith is optional observability. There is no live store, campaign, payment or support adapter.

## Verification

From `backend`:

```powershell
uv sync --all-groups
uv run ruff check .
uv run pytest
```

From `frontend`:

```powershell
npm ci
npm run build
```

The five archive scenarios have a deterministic evaluation that checks relevant domain evidence, source provenance, limitations and that causal conclusions remain unknown. Optional DeepEval judges require provider credentials and calibrated human references; passing unit tests is not an LLM quality certification.

See [the mentor walkthrough](docs/MENTOR_WALKTHROUGH.md), [the demo runbook](docs/DEMO_RUNBOOK.md), [the operations runbook](docs/OPERATIONS_RUNBOOK.md), and [the original migration assessment](docs/NOVAMART_MIGRATION_ASSESSMENT.md).

## Current boundaries

This is a local prototype, not a production service. Historical data is synthetic and only covers three months. Inventory has a latest snapshot rather than daily balances. Campaign attribution and time overlap do not establish causality. Profit and lost demand are not estimated. Approved actions affect only simulation records. Fresh Docker setup depends on Docker Hub and package registry access.
