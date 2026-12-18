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

## 3. Demonstrate simulations and the run event log

Sign in as an `ADMIN` or `OPS_MANAGER`. Open **Simulations**, choose **Create starter version**, then **Generate isolated run**. The starter scenario links a NovaMart product and warehouse, and a campaign when one is available. Point out the generated run ID, seed, event count, and coverage; each run is isolated from imported historical tables.

Select **Inspect** on the new run. Expand an event payload to show its type, entity, timestamp, and provenance. This is also where an approved action is verified: return after action execution, refresh the run event log, and find the **Approved action** `inventory.movement` event. Expand **Inspect action result** and show `movement_type: approved_restock`, `units_delta`, and the matching `action_proposal_id`.

## 4. Demonstrate four-eyes action approval

Use two separate authorized accounts (or two separate browser profiles). In the proposer session, open **Action approvals**, select the completed run, leave the action type as **Restock a product**, enter a positive quantity and a short reason, then submit. Show that the proposal is **PENDING_APPROVAL** and is tied to that run.

In the second operator's session, open **Action approvals** and approve the pending proposal. Return to the proposer session: the queue refreshes the status while the worker runs. Wait for **EXECUTED** before claiming success. The proposal shows the reviewer and terminal status; go back to **Simulations** and inspect the same run's approved restock event. This adapter only changes simulated run data; it does not call a live store API. If it stays **APPROVED**, check that Temporal and the Temporal worker are healthy before continuing the demo.

## 5. Save an investigation to incident memory

In **Assistant**, select **Simulation only** and the run you just used. Ask an inventory question within its coverage, wait for **Answer ready**, then expand **See supporting details** to show the run provenance and evidence IDs. Enter an accurate action/follow-up note and choose **Save incident and actions**. The saved record starts with **Outcome not measured**; do not imply that the restock caused a result.

Open **Incident memory** and refresh. Show the incident, its simulated origin, period, and indexing status. If the vector index is **FAILED**, the incident facts are still saved in PostgreSQL; use **Retry indexing** after Qdrant and the embedding model are available. For a measured outcome, open **Record measured outcome** only when you have an observed value, a valid evidence ID, and the time it was measured. The saved measure creates a new memory version; it still does not establish causality.

## What to capture for a mentor review

Capture the selected mode and period, domain finding and evidence source, run ID and event payload, action proposal and distinct approver, terminal status, and incident outcome/indexing status. Use safe IDs only. Never include passwords, bearer tokens, private keys, provider API keys, or raw customer messages in screenshots.

## Runtime verification status

Verification on 2026-12-17: all 73 backend tests pass, Ruff passes, and the frontend production build succeeds. The API readiness endpoint reports `ready` with database `ok`. Durable API-to-Temporal checks completed for the December 16 simulation run. “Why did sales drop yesterday?” correctly reported that sales increased; “Compare yesterday’s sales with last week” correctly reported that the matching prior weekday was outside run coverage instead of substituting a trailing average. The saved reports were retrieved through the API. The configured Groq model had reached its daily request limit; deterministic planner and reflection fallbacks allowed the workflows to complete. This local verification does not establish live-store integrations or real business outcomes. Start the stack with `--env-file .env` as shown in the operations runbook so JWT settings are available.
