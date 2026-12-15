# Local operations runbook

This runbook covers the Compose development deployment. It is not a production
disaster-recovery plan or an availability guarantee.

## Start and verify

From the repository root, ensure `.env` contains local database credentials,
matching RS256 keys, and the required provider settings. LangSmith is optional;
set `LANGSMITH_TRACING=true` and a tracing API key to enable sanitized traces.
Then start the stack and apply application migrations:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml up --build -d
docker-compose --env-file .env -f infra/docker/docker-compose.yml exec api uv run --frozen alembic upgrade head
Invoke-WebRequest -UseBasicParsing http://localhost:8000/health/ready
```

Readiness must report `status: ready` and `database: ok`. Confirm the frontend
at `http://localhost:5173`, Temporal at `localhost:7233`, and Qdrant at
`http://localhost:6333`. Do not publish a LangSmith key or JWT private key in
logs, screenshots, shell transcripts, or support requests.

## Graceful stop

Stop accepting work before stopping the API and worker. Leave Temporal and its
database running until in-flight workflows finish or are deliberately allowed
to resume on the next start:

```powershell
docker-compose --env-file .env -f infra/docker/docker-compose.yml stop api temporal-worker
docker-compose --env-file .env -f infra/docker/docker-compose.yml stop frontend
docker-compose --env-file .env -f infra/docker/docker-compose.yml stop temporal qdrant postgres temporal-postgres
```

Use `down` without `-v` to remove containers while retaining named data volumes.
Never use `down -v` as a routine stop command; it deletes the local databases
and Qdrant index.

## Backup

Create backups in a private directory with sufficient free space. Coordinate a
quiet period: stop the API and Temporal worker first, then dump the application
PostgreSQL database, Temporal PostgreSQL database, and Qdrant collection
snapshot. Keep the three backups from the same quiet period together and record
the application revision and Alembic head next to them. PostgreSQL backups
contain credentials, customer data, and business records; protect and encrypt
them accordingly.

Example PostgreSQL custom-format dumps (PowerShell 7 preserves native binary
output redirection):

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force "backups/$stamp" | Out-Null
docker-compose --env-file .env -f infra/docker/docker-compose.yml exec -T postgres pg_dump -U app_user -d ecommerce_ops -Fc > "backups/$stamp/app.dump"
docker-compose --env-file .env -f infra/docker/docker-compose.yml exec -T temporal-postgres pg_dump -U temporal -d temporal -Fc > "backups/$stamp/temporal.dump"
```

Use `pg_restore --list` to verify each dump is readable. For the Qdrant backup,
create and download a snapshot for `incident_memory_v1` using the Qdrant
snapshot API and store it in the same directory. If Qdrant is lost, PostgreSQL
retains incidents and learning documents so vectors can be reindexed; similarity
search remains unavailable until reindexing completes.

## Recovery

Restore into a separate, empty database or isolated Compose project first. Do
not restore over the active volumes as a diagnostic step. Use `pg_restore` into
an empty target database, restore the matching Qdrant snapshot, and bring up the
Temporal database from the same backup set before starting the API and worker.
Run `alembic upgrade head`, then verify readiness and inspect a known completed
investigation and workflow before directing local users to the restored stack.

If only Qdrant is missing, keep the application database and reindex persisted
learning documents through the incident indexing endpoint. If the application
database is missing, do not pair a newer Temporal history with an older app
database; restore the coordinated backup set or start with a fresh isolated
development stack.

## Failure triage

- API not ready: inspect `docker-compose ... logs --no-color api`; check the
  PostgreSQL health status and migration head.
- Investigation remains `QUEUED`: check Temporal and worker health, then inspect
  the outbox dispatcher logs. A queued response means the API persisted work;
  it does not mean a workflow has started.
- Investigation is `FAILED`: use its safe failure category and correlate by
  request, investigation, and workflow IDs. Do not paste report content or
  credentials into external logs.
- Incident indexing fails: PostgreSQL remains authoritative; retry indexing
  after Qdrant and the embedding model are available.
- Action is not executed: inspect proposal status, approval identity/version,
  audit history, and Temporal workflow status. All action adapters are simulated.
- LangSmith project listing returns 403 for a tracing key: this key can emit
  traces but cannot read projects/runs. Inspect traces in the LangSmith UI or
  use a separately controlled read-capable key outside the application.

## Known limitations

- This is a local Compose deployment, not a production high-availability setup.
- NovaMart v1 is synthetic prototype data covering one fictional store for
  2026-09-02 through 2026-11-30; do not treat it as real company history.
- Observational correlations do not establish causes; recommendations are not
  guaranteed effects.
- Approved action effects modify only the selected simulation run. There are
  no live commerce, campaign, or support-system adapters.
- Qdrant stores derived vectors; PostgreSQL remains the authoritative incident
  and learning-document store.
- LangSmith traces omit inputs and outputs by default; a tracing-only key cannot
  read traces back through the API.
- Evaluation judge thresholds are candidates until reviewed against human
  labels. Do not use them as a release gate before calibration is documented.
