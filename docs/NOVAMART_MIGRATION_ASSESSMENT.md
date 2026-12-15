# NovaMart Migration Assessment

**Assessment date:** 2026-12-14  
**Dataset inspected:** `C:\Users\ShaikAlishaMuskaan\Downloads\datasets 1.zip`  
**Purpose:** Record the repository and dataset state before further NovaMart implementation.

> This is a point-in-time baseline from before implementation. Some gaps below have since been addressed; see `progress.md` for current phase status and verification.

## Executive summary

The project has working foundations for authentication, a modular FastAPI application, SQLAlchemy/Alembic, LangGraph investigations, Temporal workflows, simulated actions, PostgreSQL/Qdrant incident memory, and a React frontend. A NovaMart-specific importer has also been started.

The application is not yet a normalized NovaMart operations system. Its core commerce schema and analytics still follow the previous order/product source shape. The NovaMart importer verifies the archive files, then stores a small subset in those canonical commerce tables and represents many of the operational domains as simulation events. This makes the current data useful for limited demonstrations, but it prevents those domains from behaving as complete historical, database-backed NovaMart records. The dashboard only reports a small sales summary, there is no incident-memory page, .

The archive itself passed the checks performed for this assessment: all 22 CSV SHA-256 values match the manifest, all 22 row counts match, and the total is 1,030 records. The supplied PostgreSQL aggregate figures were read from the validation report but were not independently recalculated from an imported database during this assessment. The files describe generated/synthetic data for one fictional EPAM Store, INR, Asia/Kolkata, 2026-09-02 through 2026-11-30; they are not real EPAM customer transactions.

## Verified dataset inventory

| CSV table | Rows | Columns observed |
|---|---:|---|
| stores | 1 | id, name, timezone, currency, created_at |
| categories | 5 | id, store_id, name |
| products | 25 | id, store_id, category_id, name, sku, price, is_active |
| customers | 30 | id, store_id, email, name, created_at |
| orders | 120 | id, store_id, customer_id, order_number, status, total_amount, ordered_at, promotion_id, campaign_id, discount_amount |
| order_items | 180 | id, order_id, product_id, quantity, unit_price, line_total |
| payments | 136 | id, order_id, payment_method, status, amount, paid_at, attempted_at, failure_reason |
| refunds | 10 | id, order_id, customer_id, amount, status, created_at, reason, processed_at |
| warehouses | 2 | id, store_id, name, location |
| inventory | 50 | id, product_id, warehouse_id, quantity_on_hand, reorder_level, updated_at |
| inventory_movements | 261 | id, inventory_id, movement_type, quantity, reference_type, reference_id, created_at |
| suppliers | 5 | id, store_id, name, lead_time_days |
| purchase_orders | 10 | id, store_id, supplier_id, status, expected_delivery, created_at, received_at |
| purchase_order_items | 20 | id, purchase_order_id, product_id, quantity, unit_cost |
| campaigns | 5 | id, store_id, name, channel, status, start_date, end_date, budget, target_roas |
| campaign_metrics | 75 | id, campaign_id, metric_date, spend, impressions, clicks, conversions, attributed_revenue |
| promotions | 5 | id, store_id, code, discount_type, discount_value, start_at, end_at, campaign_id |
| experiments | 2 | id, store_id, name, status, start_at, end_at |
| experiment_variants | 4 | id, experiment_id, name, traffic_percentage |
| support_tickets | 18 | id, store_id, customer_id, order_id, status, priority, subject, created_at, resolved_at, category, product_id, satisfaction_rating |
| ticket_messages | 36 | id, ticket_id, sender_type, message, created_at |
| reviews | 30 | id, store_id, customer_id, product_id, rating, review_text, created_at |

The manifest declares the same counts and checksums. ZIP inspection calculated the CSV SHA-256 values and row counts independently; no checksum or count mismatch was found. The archive includes `datasets/configs/novamart-v1.json`, the manifest, a validation report, and five ground-truth scenarios. The supplied validation report declares gross revenue INR 208,763.80, net revenue INR 187,417.60, 114 paid orders, and average paid order value INR 1,831.2614; these remain reference values until independently reproduced from the CSVs/SQL.

## Current implementation assessment

| Area | Existing implementation (verified) | Required NovaMart changes | Reusable components |
|---|---|---|---|
| Database | SQLAlchemy models and Alembic migrations exist. `commerce.py` has dataset provenance plus customer, seller, product, order, order item, payment and review shapes modeled on the prior source. Simulation records are stored separately. | Add normalized tables for all 22 NovaMart CSV entities, preserve their string IDs, model real foreign keys/unique constraints/indexes and INR decimals. Keep users, auth, workflow, audit, memory and simulation data intact. Stop forcing NovaMart historical operations through the old commerce shape. | SQLAlchemy base/session, UUID internal IDs, provenance entities, PostgreSQL, Alembic, simulation/action tables. |
| Ingestion | Generic catalog/staging utilities exist. `novamart_loader.py` checks manifest CSV hashes/counts and performs relationship checks, then loads a subset of commerce facts and translates operational records into simulation events. The expected input is an extracted directory under `data/incoming/novamart-v1/datasets/...`; the archive has not been found extracted in the repository during this inspection. | Import the 22 files into normalized historical tables idempotently. Validate all declared and actual relationships, value domains, dates, totals, config checksum and source provenance. Report inserted/updated/skipped counts and failures. Keep supplied ground truth out of production data. | Archive verification, deterministic source IDs, ingestion metadata/batches, relationship validation helpers, CLI entry point. |
| Analytics | `analytics/commerce.py` provides sales summary, trends and category GMV for the legacy canonical order model; dashboard uses these functions. Simulation-domain evidence is computed separately from event payloads. | Build tested SQL analytics on the 22 normalized tables: orders/gross/net/refunds (with definitions), products/categories, inventory/movements/procurement, campaigns/ROAS, payments, support/reviews/quality, promotions and experiments. Avoid profit claims: `unit_cost` exists only on purchase-order items and may not be complete or temporally suitable for product COGS. | Decimal arithmetic, source/date scoping, metric/evidence contracts, query boundary helpers. |
| Agents | LangGraph has supervisor/planning, sales, inventory, marketing, support, memory and reflection nodes. Tools are read-only and evidence-backed, but historical tools cover legacy sales/review data and several operational domains primarily use simulation events. No dedicated payment specialist is present. | Add database-backed NovaMart evidence tools and payment analysis; decide whether product quality remains a support subdomain. Restrict factual metrics to deterministic SQL, route all five scenarios, preserve uncertainty and source provenance. | Graph state/contracts, bounded reflection, deterministic domain routing, Groq planning/reflection with provider handling, LangSmith trace hooks. |
| Simulation | Scenario/run/event tables and deterministic generators exist for products, inventory, campaigns and support. Simulated actions are run-scoped with typed payloads and approval workflow. The imported NovaMart dataset was initially wrapped as a simulation run. | Make historical and generated records distinct. Let scenarios reference real NovaMart product/warehouse/campaign identifiers; build bounded what-if scenarios for relevant domains and do not mutate historical rows. Use INR/Asia-Kolkata defaults, and define combined-mode provenance precisely. | Run isolation, seedable generators, action approval, Temporal workflow, audit records. |
| Memory | PostgreSQL records incidents/outcomes; Qdrant indexes Sentence Transformer embeddings. A memory agent can retrieve similar incidents, but no user-facing incident history page exists in the frontend. | Ensure stored incidents reference NovaMart entities, evidence and provenance, distinguish proposed/approved/executed actions and measured outcomes, expose explainable retrieval and add a history page. | PostgreSQL source of truth, Qdrant similarity index, embeddings, ownership and role protections, outcome versioning. |
| Frontend | React/Vite pages exist for overview, assistant, simulations, actions and team access. The overview currently displays a small sales KPI set. Assistant supports historical/simulated/combined modes and uses a conversational summary with collapsible evidence, but lacks a date-range control. Simulation setup initially used generic entities and was not linked to NovaMart identifiers. No incident-memory page exists. | Align all views with EPAM Store, INR and India dates. Add domain dashboards, date and run selection, factual report sections, specialist participation, measured values, limits and similar incidents. Use NovaMart IDs/entities in scenario/action flows. Add incident history and plain-language explanations. | Authenticated shell, API client, role-gated navigation, report evidence contracts, responsive React layout. |
| Evaluation | pytest fixtures cover auth, analytics, agents, actions, workflow, memory and simulation. A versioned evaluation case set and deterministic report checks exist. The case set did not initially prove coverage of all five supplied NovaMart scenarios. A DeepEval runner exists. | Add fixture import/analytics tests against independent SQL expectations, NovaMart five-scenario evidence and uncertainty checks, simulation immutability/reproducibility, action/RBAC checks and meaningful DeepEval criteria. Never load ground-truth answers into production agent logic. | pytest suite/fixtures, evaluation schema/check runner, DeepEval and LangSmith integration points. |

## Cross-cutting findings

- Authentication uses JWT RS256, bcrypt, and the three roles `ADMIN`, `OPS_MANAGER`, and `ANALYST`; preserve these controls.
- PostgreSQL, SQLAlchemy, Alembic, FastAPI, React, LangGraph, Groq, Sentence Transformers, Qdrant, Temporal, LangSmith, DeepEval, uv and Docker Compose are configured in the repository.
- Historical and simulated data contracts exist, but the current NovaMart importer crosses the boundary by representing its import as a simulation run.
- The repository now selects the NovaMart archive as its only business dataset. Application identity, workflow, audit, incident-memory and simulation records remain separate from historical source tables.
- Current docs describe NovaMart as synthetic, but some implementation claims exceed the normalized data actually available. Update docs after behavior is implemented and verified.
- Dataset rights/source attribution are not included in the ZIP. Keep the data local and do not redistribute the archive without confirming rights.

## Proposed target architecture

Keep a modular monolith. Load each NovaMart CSV into a normalized, dataset-versioned historical table. Keep application identity, investigations, conversations, audit, incidents and action proposals in their existing application tables. Keep what-if outputs in run-scoped simulation tables/events, with explicit links to NovaMart entity IDs. Analytics query normalized historical rows or one selected simulation run through typed domain services. LangGraph routes to deterministic, read-only tools; the Supervisor produces a structured evidence report and reflection identifies gaps. Temporal owns durable investigation/action approval progression, while PostgreSQL remains the durable business and audit store. Qdrant is only the incident similarity index; PostgreSQL remains memory truth. The React app reads domain API contracts and makes provenance/data mode visible in plain language.

No new microservices or infrastructure are required for this redesign.

## Phased implementation plan and acceptance gates

| Phase | Work | Exit evidence |
|---|---|---|
| 0 — Assessment | Inspect repo, archive schemas/checksums/counts, existing behavior and mismatches; record target design. | This assessment checked in locally; no code changes based on unverified CSV assumptions. |
| 1 — Domain model/database | Add normalized NovaMart relational tables and migration without deleting auth or application state. | Migration upgrade/downgrade review; schema and FK tests; existing auth tests pass. |
| 2 — Ingestion | Extract locally; implement idempotent 22-table load, full validation, logs and summary. | Counts and checksums match; FK audit clean; reimport has no duplicates; auth rows unchanged. |
| 3 — Analytics | Add deterministic metrics by domain. | Each critical KPI matches independent SQL/hand calculation on the dataset. |
| 4 — Agent tools/investigation | Add domain tools, routing, evidence, missing-data reflection and scenario coverage. | Five provided scenarios return relevant DB evidence with no unsupported causal conclusions. |
| 5 — Simulation | Use NovaMart entities for reproducible what-if runs while preserving historic rows. | Seed repeatability and immutable historical data demonstrated. |
| 6 — Actions/workflows | Bind approved actions to simulation-run entities and Temporal/audit. | RBAC, four-eyes approval, replay/idempotency and run isolation checks pass. |
| 7 — Memory | Record complete incident/outcome and retrieve explainably. | DB/Qdrant indexing, retrieval and outcome lifecycle checks pass. |
| 8 — Frontend | Align dashboard, assistant, simulation/actions and memory views. | Frontend build passes and manual demo flows use NovaMart/INR/date conventions. |
| 9 — Evaluation | Run unit/integration, scenario and LLM evaluations. | Recorded results for all defined evaluation gates; failures fixed or documented. |
| 10 — Documentation/final review | Align docs and fresh setup instructions to verified behavior. | Repository scan for legacy source assumptions; setup and end-to-end walkthrough reviewed. |

## Initial delivery order

1. Phase 1: introduce the normalized tables additively, avoiding destructive edits to existing auth/application tables.
2. Phase 2: extract the supplied archive to the ignored local dataset directory and load all source rows as historical data.
3. Continue through Phases 3–10 only after each preceding phase has reviewable implementation and verification evidence.

Git commits are intentionally omitted. The user previously asked that commits happen only after asking them.
