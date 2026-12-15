# Project Progress

## Completed

- **Phase 0 â€” Repository and dataset assessment** (2026-12-14)
  - Inspected repository architecture, migrations, models, ingestion, analytics, LangGraph tools, Temporal workflows, simulation/actions, memory, frontend, evaluation and active documentation.
  - Inspected `datasets 1.zip`: 22 CSVs, 1,030 rows; all 22 CSV hashes and all declared row counts match the manifest.
  - Recorded verified findings and the target architecture in `docs/NOVAMART_MIGRATION_ASSESSMENT.md`.
- **Phase 1 â€” Domain model and database** (implementation complete; verified 2026-12-14)
  - Added 22 normalized NovaMart source tables with original string IDs, dataset-version/batch provenance, foreign keys, indexes, fixed-precision money columns and domain checks.
  - Added additive Alembic revision `6a1f2b3c4d5e`.
  - Verification: migration SQL generation produced 22 NovaMart `CREATE TABLE` statements; model/database focused pytest passed (6 tests); Ruff passed.
- **Phase 2 â€” Data ingestion** (implementation complete; verified 2026-12-14)
  - Replaced the prior event-only importer with a checksum-checked, typed, idempotent import into all 22 normalized historical tables.
  - Verified actual foreign keys and all 261 polymorphic inventory-movement references before writing. Ingestion records per-table inserted/updated/skipped counts and dataset/batch provenance.
  - Applied migration `6a1f2b3c4d5e` to the reachable local PostgreSQL database and loaded all 1,030 business records. Repeat import returned `ALREADY_LOADED`.
  - Independent live SQL counts total 1,030 rows. Gross paid revenue INR 208,763.80, successful refunds INR 21,346.20, net revenue INR 187,417.60, 114 paid orders, and average gross paid order value INR 1,831.26 matched the supplied validation report.
  - Verification: normalized model + ingestion tests passed (6 tests); corrupted CSV checksum is rejected without writes; Ruff passed. Authentication records remained unchanged in the ingestion test.
- **Phase 3 â€” Analytics** (implementation complete; verified 2026-12-14)
  - Added deterministic, date-aware NovaMart analytics for sales, stock/procurement, campaign performance, payments, customer experience/reviews/refunds, promotions and experiment coverage.
  - Added authenticated `GET /api/v1/dashboard/novamart`; sales revenue definitions, India business dates, no-profit rule, and causal/coverage limits are included in the response.
  - Verification: aggregate analytics match independent dataset/SQL values; business-date payment window gives 14 attempts, 7 failures, 50% failure rate; focused analytics/dashboard tests passed (4 tests); Ruff passed.

- **Phase 4 — Agent tools and investigation** (implementation complete; focused verification passed 2026-12-14)
  - Routed historical sales, inventory, marketing/promotions, payments, and support specialists to deterministic NovaMart analytics with dataset-version/batch provenance, metrics and explicit limitations. Added payment intent/routing; campaign findings include campaign-level ROAS and promotion codes; support findings identify product-linked reviews and tickets where source IDs exist.
  - Existing memory/reflection and root-cause policies remain in the graph. Payment attempts in simulated runs are reported as unavailable rather than fabricated.
  - Corrected default period resolution so simulated investigations use only their run's events; NovaMart historical rows no longer widen a simulation date range.
  - Verification: authenticated payment investigation completed through the API; specialists returned evidence across business domains; agent + analytics tests passed (17); Ruff passed.
- **Phase 5 — Simulation** (implementation complete; focused verification passed 2026-12-14)
  - Added authenticated simulation catalog endpoint for NovaMart products, stock locations, campaigns, currency and timezone. Starter scenarios now use INR and link to source product/warehouse/campaign IDs; generated event payloads preserve those links while remaining isolated by run.
  - Scenario creation validates linked source entities and rejects unknown products, campaigns or stock locations.
  - Verification: linked scenario → run → event API flow passed; seeded repeatability and historical-order isolation checks passed; simulation/dashboard tests passed (6); Ruff passed; frontend production build passed.

- **Phase 6 — Actions and workflows** (implementation complete; focused verification passed 2026-12-14)
  - Approved restock, reorder-level, campaign-pause and discount effects remain isolated to the selected simulation run and now preserve NovaMart product, warehouse and campaign IDs in execution events/results.
  - Four-eyes approval, payload/version integrity checks, expiration, RBAC, durable outbox dispatch and idempotent execution are implemented by the existing action/Temporal services.
  - Verification: action + Temporal workflow/outbox + linked simulation tests passed (11); Ruff passed.
- **Phase 7 — Memory** (implementation complete; focused verification passed 2026-12-14)
  - Added operator-only, owner-scoped `GET /api/v1/incidents` with evidence references and measured/unmeasured outcome history. Added an Incident memory workspace page.
  - Existing PostgreSQL incident/outcome records remain authoritative; Qdrant is used for explainable similarity retrieval. Failed indexing does not discard the saved record.
  - Verification: memory and action tests passed (8); unauthenticated/analyst access remains denied; frontend production build passed.

- **Phase 8 — Frontend** (implementation complete; verified 2026-12-14)
  - Overview now reads normalized NovaMart sales, inventory, campaign, payment, customer and promotion metrics rather than the retired canonical commerce summary. It shows INR, the source period, timezone and metric limits.
  - Assistant presents evidence findings in the conversational UI and supports optional date bounds that are persisted to Temporal investigations. Simulation starter selects NovaMart catalog IDs. Incident memory shows owner-scoped incidents and measured/unmeasured outcomes.
  - Verification: authenticated dashboard endpoint returned normalized metrics; linked simulation and memory API flows passed; frontend TypeScript and Vite production build passed.
- **Phase 9 — Evaluation and testing** (implementation complete; verified 2026-12-14)
  - Added five deterministic scenario checks derived from the supplied ground truth. Each asserts relevant domain evidence, NovaMart provenance, required limitations and unknown causal classification. Ground-truth causes are not loaded into production tables or logic.
  - The DeepEval runner remains optional for model-judge scores; it requires provider credentials and calibrated human references. No calibrated judge score is claimed.
  - Verification: full backend suite passed (68 tests, one local-Qdrant payload-index warning); five scenario checks passed as part of the suite; Ruff passed; frontend production build passed.
- **Phase 10 — Documentation and final review** (implementation complete; verified 2026-12-14)
  - Rewrote README and mentor/demo guides for the normalized NovaMart architecture, APIs, demo steps and honest data limitations. Marked the assessment as a historical baseline.
  - Confirmed the configured PostgreSQL source catalog contains only `novamart-synthetic-v1`. Repository scan found no old-source or old-currency references outside the ignored archive/lockfile scope.
  - No Git commits have been made; the user asked to be consulted before commits.

## Remaining external verification

- A live authenticated investigation completed through Temporal on 2026-12-14, but the running API container was stale and returned UNKNOWN with no NovaMart campaign source. Current graph code run directly against live PostgreSQL returned an evidence-backed MARKETING finding from `novamart-synthetic-v1`. Updated live Temporal remains unverified.
- Fresh Docker Compose rebuild was blocked at base-image metadata resolution because `registry-1.docker.io` DNS failed. Docker Engine access was available for service inspection; existing API, PostgreSQL and Temporal are reachable, but the API/worker containers are 21 hours old.
- DeepEval judge calibration is not complete; it requires human-reviewed references and optional provider configuration.
## Constraints and known limitations

- NovaMart is generated/synthetic data for one fictional store, INR and Asia/Kolkata, covering 2026-09-02 through 2026-11-30. It is not real EPAM customer data.
- Dataset source/license terms are not supplied in the archive; keep it local pending rights clarification.
- No Git commits have been made; the user asked to be consulted before commits.

## Assistant sales-answer repair (2026-12-14)

- Verified causes: planning collapsed most sales requests into one intent; the NovaMart adapter always narrated a generic summary; the report always added an unknown-cause statement and generic recommendation; the frontend rendered those for descriptive questions. The simulation generator creates inventory, campaign, and support events, but no order or payment events.
- Added distinct logical intents and data-derived sales views for summaries, total-sales definitions, category/product rankings, monthly/yearly trends, and refunds. Normalized foreign-key joins calculate distinct order counts, item quantity, ranking, share, and monthly/calendar-year amounts. Refunds are attributed to a product only for single-item orders.
- Delivered order totals include order discounts allocated to their item lines proportionally by line total; penny rounding remainder stays with the final line. Paid-before-refunds, paid-after-refunds, and delivered item sales remain separate metrics.
- Sales terms and date coverage are explicit. Partial months are labelled, month-to-month percentage change is shown only for exactly two adjacent fully covered months, and incomplete calendar years are labelled.
- SIMULATED sales now says unavailable without querying historical orders; COMBINED keeps historical evidence and simulation coverage separate. Duplicate findings are deduplicated by finding and evidence/source identity. Descriptive reports omit root-cause statements and generic recommendations.
- The Assistant UI now displays category/product/refund tables and monthly/yearly bar charts. Repaired mojibake in the frontend component.
- Added independent SQL comparisons and authenticated API regression questions, plus mode separation checks. The new tests cover the requested sales categories, top products, summary, totals, highest month, monthly change, category leader, refunds, refunded products, quantity leaders, and calendar-year totals.
- Verification: full backend suite passed (72 tests, one local-Qdrant payload-index warning); Ruff passed; frontend production build passed; frontend scan found no known mojibake markers. The ten requested question shapes were submitted through the authenticated Assistant analyze API in regression tests and matched independent SQL aggregates.
- No commit has been made.
