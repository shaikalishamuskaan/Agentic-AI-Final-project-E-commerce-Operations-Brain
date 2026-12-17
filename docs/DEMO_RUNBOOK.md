# End-to-end demonstration runbook

Use the local prototype and its synthetic NovaMart records. The steps below keep historical business data read-only; actions write only to a selected simulation run. Swagger at `http://localhost:8000/docs` is useful when you need to show the API contract.

## 1. Check the running services

Start the stack and run database migrations as shown in `docs/OPERATIONS_RUNBOOK.md`. Confirm `/health/ready` reports a healthy database, open `http://localhost:5173`, and sign in. The Overview should show EPAM Store, INR, Asia/Kolkata, and coverage from 2026-09-02 through 2026-11-30.

## 2. Ask a historical business question

In Assistant, ask a question with a date range, for example:

> How did the Mega Electronics Campaign perform from 17 October through 15 November 2026?

Select Historical mode. Confirm the completed report contains campaign evidence from `novamart-synthetic-v1`, the selected period, INR values, and the attribution limitation. The observed campaign metrics do not prove the campaign caused sales.

Other useful questions include:

- What payment failure reasons were recorded from 5 November through 12 November 2026?
- Which product categories had the most paid sales in the available period?
- What paid orders were associated with FESTIVE20 from 16 November through 30 November 2026?
- Were there stock warnings or late purchase orders from 17 October through 31 October 2026?

The assistant reports only supported measurements. It does not claim a root cause from shared timing alone.

## 3. Run a controlled what-if scenario and action

As an `ADMIN` or `OPS_MANAGER`, open **Simulations** and create the starter scenario. It uses a real NovaMart product and warehouse, links a campaign when available, and creates new simulated events with a run ID and seed. Those events do not update the imported historical tables.

Open **Action approvals** and propose an action for that run. A different authorized user must approve the same proposal version and payload. After execution, verify the action status and event in the same run. Retrying the workflow is idempotent. The effect is simulated; it does not call a live store API.

## 4. Save and recall an incident

An authorized operator can save evidence through `POST /api/v1/incidents/learn`. Use outcome status `NOT_MEASURED` unless an outcome has been observed at a specific time with evidence. The **Incident memory** page lists owner-scoped incidents and clearly labels outcomes. A similar-incident response is contextual memory, not proof that the same cause or action will apply again.

## What to capture for a mentor review

Capture the selected mode and period, the domain finding and its evidence source, the action proposal and distinct approver, and the terminal status. Use safe IDs only. Never include passwords, bearer tokens, private keys, provider API keys, or raw customer messages in screenshots.

## Runtime verification status

Verification on 2026-12-17: all 73 backend tests pass, Ruff passes, and the frontend production build succeeds. The API readiness endpoint reports `ready` with database `ok`. Durable API-to-Temporal checks completed for the December 16 simulation run. “Why did sales drop yesterday?” correctly reported that sales increased; “Compare yesterday’s sales with last week” correctly reported that the matching prior weekday was outside run coverage instead of substituting a trailing average. The saved reports were retrieved through the API. The configured Groq model had reached its daily request limit; deterministic planner and reflection fallbacks allowed the workflows to complete. This local verification does not establish live-store integrations or real business outcomes. Start the stack with `--env-file .env` as shown in the operations runbook so JWT settings are available.
