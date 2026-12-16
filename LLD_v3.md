# AI E-commerce Operations Brain
## Low-Level Design (LLD)

**Document version:** 3.1 (as-built)
**Status:** Implementation-aligned detail
**Updated:** 2026-12-16
**Parent:** [HLD_v3.md](HLD_v3.md)

---

## 1. Purpose and implementation rules

This document records the current repository contracts: modules, routes, graph, workflows, persistence model, data lineage, UI, and operational behavior. The application is a local prototype. “Historical” in request APIs means stored source rows; the only selected source is synthetic NovaMart data. This distinction must be preserved in user-facing copy and analysis.

The implementation uses typed API/domain contracts, deterministic database analytics, explicit data provenance, owner and role checks, and simulated-only actions. Groq may classify/reflection-review a request but does not calculate authoritative business metrics. Agents do not execute actions or issue arbitrary SQL.

## 2. Repository map

```text
backend/
  app/main.py                       FastAPI factory, health/readiness, exception mapping
  app/api/v1/                       versioned router composition, auth, users, simulations
  app/agents/                       typed contracts, planner, LangGraph, tools, tracing, API
  app/actions/                      action registry, payload validation, proposal lifecycle, API
  app/analytics/                    generic commerce analytics, NovaMart analytics, mode clauses
  app/auth/                         password/JWT/refresh-cookie and role dependencies
  app/conversations/                private messages and durable investigation enqueue
  app/dashboard/                    generic overview and NovaMart dashboard APIs
  app/database/models/              SQLAlchemy models for application, source, simulation, memory
  app/ingestion/novamart_importer.py checksum/manifest validation and typed idempotent source load
  app/memory/                       incident API, PostgreSQL learning records, embeddings, Qdrant retrieval
  app/simulation/                   source-linked scenarios, runs, deterministic event generation
  app/workflows/                    Temporal investigation/action workflows and outbox dispatcher
  alembic/versions/                 application schema migrations
frontend/src/
  App.tsx                           role-aware pages and UI workflows
  lib/api.ts                        API, identity, investigation, and incident types/client
  styles.css                        application styles
infra/docker/docker-compose.yml    local runtime services
 data/catalog/sources.json         reviewed source metadata and limitations
 data/incoming/novamart-v1/        local user-provided archive (not necessarily tracked)
```

The frontend uses React 19, TypeScript, Vite, Tailwind's Vite integration, and project CSS. The FastAPI and Temporal worker share one Python package and database model set, but run in separate processes.

## 3. UI surface and role gates

| Path | Page | Access in current UI |
|---|---|---|
| `/` | Overview/dashboard | Authenticated users |
| `/assistant` | Private conversations, investigations, evidence and reports | Authenticated users |
| `/simulations` | Scenario/run catalog and events | Admin, Ops Manager |
| `/actions` | Draft, submit, approve/reject, cancel, execution status | Admin, Ops Manager |
| `/memory` | Incident history and measured-outcome form | Admin, Ops Manager |
| `/users` | User management | Admin |

The Assistant allows an Admin/Ops Manager to select Historical, Simulation only, or Historical + simulation and an optional date range. Nonhistorical modes require a completed run. Completed reports show agent workflow, findings, evidence/metrics, limitations, and recommendations. An Admin/Ops Manager can save an investigation as an incident after adding an action/follow-up note. Incident memory allows appending later measured outcomes with evidence IDs and a local date/time converted to a timezone-aware ISO timestamp.

## 4. HTTP API inventory

All application APIs are under `/api/v1`. FastAPI's generated OpenAPI UI is available at `/docs` when the API is running.

| Router | Implemented endpoints |
|---|---|
| Health | `GET /health`, `GET /health/ready` |
| Auth | `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` |
| Users (Admin) | `POST /users`, `GET /users`, `GET /users/{user_id}`, `PATCH /users/{user_id}` |
| Conversations | `POST /conversations`, `GET /conversations`, `GET /conversations/{id}`, `PATCH /conversations/{id}`, `GET /conversations/{id}/messages`, `POST /conversations/{id}/messages` |
| Investigations | `POST /investigations` (durable), `GET /investigations/{id}`, `GET /investigations/{id}/report`, `POST /investigations/analyze` (synchronous/non-persisted) |
| Dashboard | `GET /dashboard/overview` (generic canonical commerce), `GET /dashboard/novamart` (normalized NovaMart) |
| Simulations | `POST/GET /simulations/scenarios`, `GET /simulations/catalog`, `POST/GET /simulations/runs`, `GET /simulations/runs/{id}`, `GET /simulations/runs/{id}/events`, `POST /simulations/runs/{id}/events/{event_id}/enrich-narrative` |
| Action proposals | `POST/GET /action-proposals`, `GET/PATCH /action-proposals/{id}`, `POST /{id}/submit`, `POST /{id}/approve`, `POST /{id}/reject`, `POST /{id}/cancel` |
| Incident memory | `GET /incidents`, `POST /incidents/learn`, `POST /incidents/{id}/outcomes`, `POST /incidents/learning-documents/{document_id}/index` |

The NovaMart importer is a CLI, not an HTTP route. Application schema changes use Alembic; the API startup command does not automatically upgrade the schema.

## 5. Application persistence and ER model

PostgreSQL is authoritative for account, conversation, workflow, business-source, simulation, action, audit, and memory records. `OutboxEvent.aggregate_id` is polymorphic and has no FK to a single aggregate table. Temporal owns its own service persistence and is not represented by application Alembic tables. Qdrant points are a derived index and can be rebuilt from learning documents.

### 5.1 Core application, workflow, simulation, action, and memory ER

```mermaid
erDiagram
    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    USERS ||--o{ INVESTIGATIONS : requests
    CONVERSATIONS o|--o{ INVESTIGATIONS : groups
    INVESTIGATIONS ||--o{ AGENT_RUNS : records
    INVESTIGATIONS ||--o| INVESTIGATION_REPORTS : produces
    USERS ||--o{ SIMULATION_SCENARIOS : creates
    SIMULATION_SCENARIOS ||--o{ SIMULATION_RUNS : runs
    USERS ||--o{ SIMULATION_RUNS : owns
    SIMULATION_RUNS ||--o{ SIMULATION_EVENTS : contains
    SIMULATION_RUNS ||--o{ SIMULATION_ACTION_RESULTS : receives
    INVESTIGATIONS o|--o{ ACTION_PROPOSALS : motivates
    USERS ||--o{ ACTION_PROPOSALS : proposes
    SIMULATION_RUNS ||--o{ ACTION_PROPOSALS : scopes
    ACTION_PROPOSALS ||--o{ ACTION_APPROVALS : receives
    ACTION_PROPOSALS ||--o{ ACTION_EXECUTIONS : executes
    ACTION_APPROVALS ||--o| ACTION_EXECUTIONS : authorizes
    USERS ||--o{ ACTION_APPROVALS : decides
    USERS ||--o{ ACTION_EXECUTIONS : runs
    INVESTIGATIONS o|--o{ INCIDENTS : referenced_by
    USERS ||--o{ INCIDENTS : records
    SIMULATION_SCENARIOS o|--o{ INCIDENTS : scenario_context
    INCIDENTS ||--o{ INCIDENT_OUTCOMES : measures
    INCIDENTS ||--o{ INCIDENT_LEARNING_DOCUMENTS : indexes
    USERS o|--o{ AUDIT_EVENTS : actor

    USERS {
      uuid id PK
      string email UK
      string role
      boolean is_active
    }
    CONVERSATIONS {
      uuid id PK
      uuid owner_id FK
      string title
    }
    MESSAGES {
      uuid id PK
      uuid conversation_id FK
      string role
      json metadata
    }
    INVESTIGATIONS {
      uuid id PK
      uuid conversation_id FK
      uuid requested_by FK
      string data_mode
      uuid simulation_run_id
      datetime period_start
      datetime period_end
      string status
    }
    AGENT_RUNS {
      uuid id PK
      uuid investigation_id FK
      string agent_name
      int iteration
      json input_summary
      json output_summary
    }
    INVESTIGATION_REPORTS {
      uuid id PK
      uuid investigation_id FK
      string schema_version
      json report_json
    }
    OUTBOX_EVENTS {
      uuid id PK
      string event_type
      uuid aggregate_id
      string dedupe_key UK
      string delivery_status
      int attempts
    }
    SIMULATION_SCENARIOS {
      uuid id PK
      string scenario_key
      string scenario_version
      json configuration
    }
    SIMULATION_RUNS {
      uuid id PK
      uuid scenario_id FK
      string status
      int seed
      string baseline_source_id FK
    }
    SIMULATION_EVENTS {
      uuid id PK
      uuid simulation_run_id FK
      string event_type
      datetime occurred_at
      json payload
    }
    SIMULATION_ACTION_RESULTS {
      uuid id PK
      uuid simulation_run_id FK
      string action_type
      json before_state
      json after_state
    }
    ACTION_PROPOSALS {
      uuid id PK
      uuid investigation_id FK
      uuid proposed_by FK
      uuid simulation_run_id FK
      string action_type
      json payload
      string payload_hash
      int version
      string status
    }
    ACTION_APPROVALS {
      uuid id PK
      uuid proposal_id FK
      uuid approver_id FK
      string decision
      string payload_hash
    }
    ACTION_EXECUTIONS {
      uuid id PK
      uuid proposal_id FK
      uuid approval_id FK
      uuid executor_id FK
      uuid simulation_run_id FK
      string idempotency_key
      string status
    }
    INCIDENTS {
      uuid id PK
      uuid investigation_id FK
      uuid requested_by FK
      string title
      json domains
      json record_origins
      string root_cause_classification
    }
    INCIDENT_OUTCOMES {
      uuid id PK
      uuid incident_id FK
      string status
      json measured_outcome
      json evidence_refs
      datetime measured_at
    }
    INCIDENT_LEARNING_DOCUMENTS {
      uuid id PK
      uuid incident_id FK
      int learning_version
      uuid point_id UK
      string indexing_status
    }
    AUDIT_EVENTS {
      uuid id PK
      uuid actor_id FK
      string action
      string resource_type
      string resource_id
    }
```

Refresh tokens are stored as hashes in `refresh_tokens`. `audit_events` has an optional actor for system-recorded lifecycle events. `outbox_events` is committed with the state change that needs durable dispatch.

### 5.2 Source lineage, generic commerce tables, and NovaMart ER

`dataset_sources` has one-to-many `dataset_versions`; versions have one-to-many `ingestion_batches`. Generic canonical records store `dataset_source_id`, `dataset_version_id`, `ingestion_batch_id`, `source_record_id`, `record_origin`, and optional `simulation_run_id`. `source_entity_maps` records reviewed source-to-canonical identity mapping. The current NovaMart importer writes its 22 normalized tables with version/batch lineage; it does not currently populate generic canonical tables.

```mermaid
erDiagram
    DATASET_SOURCES ||--o{ DATASET_VERSIONS : versions
    DATASET_VERSIONS ||--o{ INGESTION_BATCHES : loaded_in
    DATASET_SOURCES ||--o{ SOURCE_ENTITY_MAPS : maps
    DATASET_VERSIONS ||--o{ SOURCE_ENTITY_MAPS : versioned
    DATASET_VERSIONS ||--o{ NOVAMART_STORES : provenance
    INGESTION_BATCHES ||--o{ NOVAMART_STORES : imported_by
    DATASET_SOURCES ||--o{ CUSTOMERS : source
    DATASET_SOURCES ||--o{ SELLERS : source
    DATASET_SOURCES ||--o{ PRODUCTS : source
    DATASET_SOURCES ||--o{ COMMERCE_ORDERS : source
    DATASET_SOURCES ||--o{ ORDER_ITEMS : source
    DATASET_SOURCES ||--o{ COMMERCE_PAYMENTS : source
    DATASET_SOURCES ||--o{ COMMERCE_REVIEWS : source
    DATASET_VERSIONS ||--o{ CUSTOMERS : version
    DATASET_VERSIONS ||--o{ SELLERS : version
    DATASET_VERSIONS ||--o{ PRODUCTS : version
    DATASET_VERSIONS ||--o{ COMMERCE_ORDERS : version
    DATASET_VERSIONS ||--o{ ORDER_ITEMS : version
    DATASET_VERSIONS ||--o{ COMMERCE_PAYMENTS : version
    DATASET_VERSIONS ||--o{ COMMERCE_REVIEWS : version
    CUSTOMERS ||--o{ COMMERCE_ORDERS : places
    COMMERCE_ORDERS ||--o{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : item
    SELLERS ||--o{ ORDER_ITEMS : fulfills
    COMMERCE_ORDERS ||--o{ COMMERCE_PAYMENTS : payment
    COMMERCE_ORDERS ||--o{ COMMERCE_REVIEWS : review
    NOVAMART_STORES ||--o{ NOVAMART_CATEGORIES : has
    NOVAMART_STORES ||--o{ NOVAMART_CUSTOMERS : has
    NOVAMART_STORES ||--o{ NOVAMART_WAREHOUSES : has
    NOVAMART_STORES ||--o{ NOVAMART_SUPPLIERS : has
    NOVAMART_STORES ||--o{ NOVAMART_CAMPAIGNS : has
    NOVAMART_STORES ||--o{ NOVAMART_EXPERIMENTS : has
    NOVAMART_STORES ||--o{ NOVAMART_PRODUCTS : sells
    NOVAMART_CATEGORIES ||--o{ NOVAMART_PRODUCTS : classifies
    NOVAMART_CUSTOMERS ||--o{ NOVAMART_ORDERS : places
    NOVAMART_CAMPAIGNS ||--o{ NOVAMART_CAMPAIGN_METRICS : measures
    NOVAMART_CAMPAIGNS o|--o{ NOVAMART_PROMOTIONS : supports
    NOVAMART_PROMOTIONS o|--o{ NOVAMART_ORDERS : applies
    NOVAMART_CAMPAIGNS o|--o{ NOVAMART_ORDERS : attributed_to
    NOVAMART_ORDERS ||--o{ NOVAMART_ORDER_ITEMS : contains
    NOVAMART_PRODUCTS ||--o{ NOVAMART_ORDER_ITEMS : sold_as
    NOVAMART_ORDERS ||--o{ NOVAMART_PAYMENTS : paid_by
    NOVAMART_ORDERS ||--o{ NOVAMART_REFUNDS : refunded_by
    NOVAMART_CUSTOMERS ||--o{ NOVAMART_REFUNDS : receives
    NOVAMART_PRODUCTS ||--o{ NOVAMART_INVENTORY : stocked_as
    NOVAMART_WAREHOUSES ||--o{ NOVAMART_INVENTORY : holds
    NOVAMART_INVENTORY ||--o{ NOVAMART_INVENTORY_MOVEMENTS : changes
    NOVAMART_SUPPLIERS ||--o{ NOVAMART_PURCHASE_ORDERS : supplies
    NOVAMART_PURCHASE_ORDERS ||--o{ NOVAMART_PURCHASE_ORDER_ITEMS : contains
    NOVAMART_PRODUCTS ||--o{ NOVAMART_PURCHASE_ORDER_ITEMS : replenishes
    NOVAMART_EXPERIMENTS ||--o{ NOVAMART_EXPERIMENT_VARIANTS : defines
    NOVAMART_CUSTOMERS ||--o{ NOVAMART_REVIEWS : authors
    NOVAMART_PRODUCTS ||--o{ NOVAMART_REVIEWS : receives
    NOVAMART_ORDERS ||--o{ NOVAMART_SUPPORT_TICKETS : concerns
    NOVAMART_CUSTOMERS ||--o{ NOVAMART_SUPPORT_TICKETS : opens
    NOVAMART_PRODUCTS o|--o{ NOVAMART_SUPPORT_TICKETS : relates_to
    NOVAMART_SUPPORT_TICKETS ||--o{ NOVAMART_TICKET_MESSAGES : contains

    DATASET_SOURCES {
      string source_id PK
    }
    DATASET_VERSIONS {
      uuid id PK
      string dataset_source_id FK
      string version_label
    }
    INGESTION_BATCHES {
      string batch_id PK
      uuid dataset_version_id FK
      string status
    }
    CUSTOMERS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      string source_record_id
    }
    SELLERS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      string source_record_id
    }
    PRODUCTS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      string source_record_id
    }
    COMMERCE_ORDERS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      uuid customer_id FK
      string source_record_id
    }
    ORDER_ITEMS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      uuid order_id FK
      uuid product_id FK
      uuid seller_id FK
    }
    COMMERCE_PAYMENTS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      uuid order_id FK
      decimal payment_value
    }
    COMMERCE_REVIEWS {
      uuid id PK
      string dataset_source_id FK
      uuid dataset_version_id FK
      uuid order_id FK
      int review_score
    }
    NOVAMART_STORES {
      string id PK
      uuid dataset_version_id FK
      string ingestion_batch_id FK
      string currency
      string timezone
    }
    NOVAMART_CATEGORIES {
      string id PK
      string store_id FK
      string name
    }
    NOVAMART_CUSTOMERS {
      string id PK
      string store_id FK
      string email
    }
    NOVAMART_EXPERIMENTS {
      string id PK
      string store_id FK
      string status
    }
    NOVAMART_EXPERIMENT_VARIANTS {
      string id PK
      string experiment_id FK
      decimal traffic_percentage
    }
    NOVAMART_SUPPLIERS {
      string id PK
      string store_id FK
      int lead_time_days
    }
    NOVAMART_WAREHOUSES {
      string id PK
      string store_id FK
      string location
    }
    NOVAMART_CAMPAIGNS {
      string id PK
      string store_id FK
      string channel
      string status
    }
    NOVAMART_CAMPAIGN_METRICS {
      string id PK
      string campaign_id FK
      date metric_date
      decimal spend
      int clicks
    }
    NOVAMART_PRODUCTS {
      string id PK
      string store_id FK
      string category_id FK
      decimal price
    }
    NOVAMART_PROMOTIONS {
      string id PK
      string store_id FK
      string campaign_id FK
      datetime start_at
    }
    NOVAMART_ORDERS {
      string id PK
      string store_id FK
      string customer_id FK
      string campaign_id FK
      string promotion_id FK
      datetime ordered_at
      decimal total_amount
    }
    NOVAMART_ORDER_ITEMS {
      string id PK
      string order_id FK
      string product_id FK
      int quantity
      decimal line_total
    }
    NOVAMART_PAYMENTS {
      string id PK
      string order_id FK
      string status
      decimal amount
      datetime paid_at
    }
    NOVAMART_REFUNDS {
      string id PK
      string order_id FK
      string customer_id FK
      string status
      decimal amount
    }
    NOVAMART_INVENTORY {
      string id PK
      string product_id FK
      string warehouse_id FK
      int quantity_on_hand
    }
    NOVAMART_INVENTORY_MOVEMENTS {
      string id PK
      string inventory_id FK
      string reference_type
      string reference_id
    }
    NOVAMART_PURCHASE_ORDERS {
      string id PK
      string store_id FK
      string supplier_id FK
      string status
    }
    NOVAMART_PURCHASE_ORDER_ITEMS {
      string id PK
      string purchase_order_id FK
      string product_id FK
      int quantity
    }
    NOVAMART_REVIEWS {
      string id PK
      string store_id FK
      string customer_id FK
      string product_id FK
      int rating
    }
    NOVAMART_SUPPORT_TICKETS {
      string id PK
      string store_id FK
      string customer_id FK
      string order_id FK
      string product_id FK
      string status
    }
    NOVAMART_TICKET_MESSAGES {
      string id PK
      string ticket_id FK
      datetime created_at
    }
```

`novamart_inventory_movements.reference_type/reference_id` is a validated polymorphic reference to inventory, order-item, or purchase-order-item records; it is not a conventional single-column FK. The diagram abbreviates common `dataset_version_id` and `ingestion_batch_id` provenance columns on normalized entities after showing them explicitly on the store table. Canonical entities retained in the schema are `customers`, `sellers`, `products`, `commerce_orders`, `order_items`, `commerce_payments`, and `commerce_reviews`.

### 5.3 Important constraints and indexes

- Unique constraints protect user email, source/version labels, source records per version, scenario key/version, simulation event key per run, action idempotency per run, and learning version per incident.
- Simulation events enforce allowed event types and `record_origin='SIMULATED'`; actions/results retain `simulation_run_id`.
- Source and metric money fields use fixed precision; ratings, counts, discounts, and status values have model-level checks.
- Order, payment, review, stock, campaign-date, owner/status, incident, and workflow lookup indexes are defined in SQLAlchemy models and migrations.
- Referential deletion behavior is restrictive for source records and scenarios; simulation event rows cascade from a run, while action results are retained with their run.

## 6. Ingestion and analytics implementation

### 6.1 Import command and transaction boundary

Run the importer from the repository with the configured Python environment:

```powershell
uv run --directory backend python -m app.ingestion.cli load-novamart
```

`--data-root` can override the default archive directory. The CLI requires an existing Admin account, creates/validates the source/version/batch, and calls `load_novamart_dataset` inside one SQLAlchemy transaction. It verifies checksums and counts against the manifest, checks the validation report, and enforces table/field contracts and foreign keys before applying rows. Typed conversion and inserts/upserts run inside the caller transaction; any error rolls back the load. Rows are keyed by stable source ID. A previously loaded identical batch returns `ALREADY_LOADED`.

The older Olist-specific loader and source-catalog entry were removed. The generic canonical commerce schema remains in the application; removing that schema or its rows is not part of this source-loader behavior.

### 6.2 Analytics routes and tool behavior

- `get_novamart_analytics(session, start, end_exclusive)` reads normalized `novamart_*` tables and returns date window, store, currency, source coverage, metric groups, and limitations.
- `GET /dashboard/novamart` exposes those aggregates.
- `GET /dashboard/overview` calls generic `get_sales_summary` against canonical commerce records and supports the provenance helper for selected data mode/run.
- Each investigator domain tool returns `Finding`, `EvidenceReference`, and `MetricObservation` contracts. Metrics use dates and dimensions; evidence carries dataset/version/batch or simulation-run references and limitations.
- Findings are observations or explicit `UNKNOWN` coverage gaps. Revenue attribution is not causal proof; no profit is inferred without cost history.

## 7. Investigation contracts and LangGraph

### 7.1 Request and planner

`InvestigationRequest` includes `question` (3–4,000 chars), `data_mode`, optional `simulation_run_id`, paired optional date bounds, and `max_additional_cycles` from 0 to 2. Historical requests cannot include a run ID; Simulation and Combined requests require one. Periods must be ordered and no longer than 366 days.

`build_investigation_plan` resolves the date interval using business-time/source coverage, applies rule-based domain routing and intent classification, and optionally asks Groq for a structured draft when both key and model are configured. Deterministic domain cues remain authoritative where detected. A configured Groq planner error fails the investigation activity; reflection/model-review errors fall back to deterministic review.

Domains: `GENERAL`, `SALES`, `INVENTORY`, `MARKETING`, `PAYMENTS`, `SUPPORT`, `MEMORY`.
Intents include sales summary/total/ranking/category/trend/refund, performance/risk/customer/payment, cross-domain, general, and unsupported requests.

### 7.2 Graph state and node flow

State is `InvestigationState`: investigation ID, typed request, plan, accumulated findings/completed domains, reflection result/cycle count, root-cause assessment, recommendations, report, and status. Runtime context contains the session factory, authenticated actor, and settings; these service objects are not serialized as graph state.

```mermaid
flowchart TD
    S([START]) --> V[validate request and selected run access]
    V --> P[supervisor: plan domains, intent, period]
    P -->|selected domain fan-out| A[parallel specialist nodes]
    P -->|no selected domain| R[reflection]
    A --> R[reflection and evidence-gap review]
    R -->|bounded additional domains| X[increment cycle and dispatch additional specialists]
    X --> R
    R -->|no more work or cycle limit| C[root-cause assessment]
    C --> AP[action planning: recommendations only]
    AP --> BR[build typed report and activity trail]
    BR --> E([END])
```

The specialists are graph nodes around scoped tools, not separate deployable services. The Memory specialist calls `retrieve_similar_incidents`; Sales, Inventory, Marketing, Payments, and Support call the appropriate operation. On historical mode, if normalized NovaMart store data exists, these specialists use NovaMart findings; otherwise they use generic tools or explicit unavailable findings by domain. Combined mode invokes historical and run-scoped operations separately. Simulation-only Sales and Payments read run-scoped `sales.daily` and `payment.daily` events when present, and return explicit unavailable findings for older runs that lack those event types.

Reflection sees statements, classifications, evidence IDs, metrics, dimensions, periods, and limitations. It may request additional configured domains and cannot rewrite a finding. The graph caps extra cycles at two. Root-cause analysis is skipped unless intent is `CROSS_DOMAIN_ROOT_CAUSE`. Action planning is gated by action/recommendation language and produces guidance; it never calls the action service. The final report includes all findings, agent activity, source coverage, metrics, limitations, missing information, and candidates/recommendations.

## 8. Temporal, outbox, and persisted statuses

### 8.1 Durable investigation

Conversation message creation writes user message, investigation (`QUEUED`), and `INVESTIGATION_START` outbox event in one DB transaction. The dispatcher claims pending events with a five-minute lease, skip-locked row selection, and at-least-once delivery. It uses deterministic `business-investigation:{id}` workflow IDs and retries dispatch with backoff, with a bounded attempt count. The workflow activities load/validate, set `RUNNING`, call LangGraph, persist agent-run activity and JSON report, then set `COMPLETED`; terminal activity failure is recorded as `FAILED` with a failure category. The frontend polls status and fetches report once complete.

`POST /investigations/analyze` bypasses this lifecycle: it calls LangGraph inline and returns a report without creating the durable investigation/report rows.

### 8.2 Action approval workflow

Proposal status lifecycle is `DRAFT -> PENDING_APPROVAL -> APPROVED -> EXECUTED`, with alternate `REJECTED`, `CANCELLED`, `EXPIRED`, or `FAILED` terminal states. Submit and decisions write outbox events with proposal ID/version. `ActionApprovalWorkflow` waits for a decision up to 24 hours, expires the proposal on timeout, then invokes a bounded-retry execution activity only after approval. The service locks and revalidates proposal state, payload schema/hash/version, expiry, selected run ownership/status, and idempotency before writing simulation effects and audit state. A proposer cannot approve/reject their own proposal.

Outbox event kinds currently include investigation start, action-approval start, and action decisions. Failed delivery is retried with delay; after the bounded retry policy the event is marked failed for operator inspection.

## 9. Simulation and action contracts

### 9.1 Simulation records

Scenario configuration stores date/duration, currency, product links, optional stock location/campaign links, ticket rate, and support categories. Catalog API returns current NovaMart products, stock locations, campaigns, currency, and timezone. Service validation rejects unknown linked IDs. Runs store scenario version, seed, generator version, owner, selected baseline source, and lifecycle timestamps. Event types are constrained to:

- `inventory.snapshot`
- `inventory.movement`
- `sales.daily`
- `payment.daily`
- `product.funnel`
- `campaign.metric`
- `campaign.status`
- `support.ticket`
- `support.event`

The deterministic generator links emitted payloads back to source product/warehouse/campaign IDs when configured. It emits daily simulated sales/payment aggregates and a modeled product funnel from fulfilled synthetic demand, alongside inventory, campaign, and support events. These are modeled outcomes rather than customer-level transactions. Run events are isolated; simulated effects do not update NovaMart source tables or canonical history. Observed product-view/session events and experiment variant outcomes are not generated. The run list API returns the first and last event business dates plus event counts by type, so the UI can show each run's date coverage and available domains.

### 9.2 Action registry

| Action | Key payload fields | Stored effect |
|---|---|---|
| `RESTOCK_PRODUCT` | run ID, product key, positive quantity, reason | inventory movement/snapshot effect |
| `PAUSE_CAMPAIGN` | run ID, campaign key, reason | campaign status event |
| `UPDATE_REORDER_LEVEL` | run ID, product key, nonnegative level, reason | inventory configuration/result effect |
| `CREATE_SUPPORT_TICKET` | run ID, category, description, priority, optional customer ref | support ticket event |
| `APPLY_SIMULATED_DISCOUNT` | run ID, product keys, percentage/fixed value, currency, validity dates | discount event/result scoped to run |

Payload models forbid unknown keys and validate bounds. Canonical payload JSON is hashed. Execution checks selected run and source-linked entities, proposal version/hash and separate approver, writes `ActionExecution`, audit, `SimulationEvent`, and `SimulationActionResult` with idempotency enforcement.

## 10. Incident memory implementation

`IncidentLearningInput` validates title (1–200), summary (1–8,000), 1–5 domains, one/two record origins, optional investigation/scenario/run, paired date bounds, severity/status, and root-cause evidence consistency. A simulated origin requires a simulation run ID; a run ID is not allowed for historical-only origin. Default root cause is `UNKNOWN`; it cannot include a cause summary or refs. Default outcome is `NOT_MEASURED`; this cannot contain measured values, refs, or a timestamp.

A measured outcome requires a nonempty JSON value, at least one evidence reference with `evidence_id`, and timezone-aware `measured_at`. It is appended to `incident_outcomes` and creates a new learning document version. Qdrant upsert is retriable; PostgreSQL remains authoritative. `GET /incidents` returns at most the latest 100 ordered by creation time; non-Admin rows are filtered to the requester. Incident memory retrieval filters by requested origin and, for simulated evidence, the selected simulation run, then verifies owner and provenance after Qdrant search.

The Assistant UI adds an operator-entered actions/follow-up note to the incident summary. The Incident memory UI accepts metric/value/unit, evidence ID/note, and measured-at time. The UI’s evidence reference is stored with the submitted outcome. Similarity ranking is only candidate relevance and reports preserve the measured/unmeasured distinction.

## 11. Authentication, authorization, and audit contracts

- Roles are `ADMIN`, `OPS_MANAGER`, and `ANALYST`; role values are static enums.
- Access JWTs are returned from login/refresh; refresh token is HTTP-only, `SameSite=Strict`, path-scoped to `/api/v1/auth`, and rotated/revoked in DB.
- Admin-only routes cover user management. Incident learning/outcome routes require Admin or Ops Manager. Action proposal mutation/decisions require Admin/Ops Manager; an independent eligible actor must decide. Simulation routes require Admin/Ops Manager.
- Conversation/message/investigation reads verify ownership; Admin access is broadened by explicit code paths, not by client route visibility.
- Error responses avoid leaking resource existence for unauthorized owner-scoped resources.
- Audit rows store actor, action, resource, request ID, and before/after metadata. Secrets and message bodies should not be sent into trace metadata.

## 12. Dates, currency, and metrics

- API date windows are inclusive start and exclusive end. Both bounds must be supplied together when explicit; request maximum is 366 days.
- Relative dates are resolved to business dates using `Asia/Kolkata` for NovaMart and available source/run coverage. Timestamps are compared using UTC-aware bounds.
- Currency uses source currency; NovaMart is INR. Money model fields use SQL `NUMERIC`; analytics use `Decimal` and stringify in reports.
- Paid sales, successful refunds, net paid sales, delivered item sales, and campaign-attributed revenue have distinct definitions. Product margins/profit are not reported because full cost history is unavailable.
- The code includes product-level review counts and average ratings, inventory on-hand/reorder/late-PO metrics, campaigns (impressions/clicks/conversions/spend/attributed revenue), promotions, payment attempts/failures, refunds, tickets, and experiment definitions. Experiment variant outcomes are absent; experiment lift is not estimated.
- A report labels period, business timezone, source datasets, and limitations. No-source/partial coverage must remain visible.

## 13. API request/response highlights

- Investigation `POST` accepts question, data mode, run ID when needed, optional paired date bounds, and max extra cycles. Durable routes return investigation ID/status/polling URL; report endpoint is valid after completion.
- Conversation message creation accepts content plus data mode, run, and date range; it returns message metadata with investigation ID/workflow status.
- Proposal requests carry action type, typed JSON payload including `simulation_run_id`, optional investigation reference. Approval decisions carry expected proposal version and payload hash.
- Incident learning accepts title, summary, domains, origins, optional investigation ID, period, root-cause assessment, optional run, and outcome fields. Outcome endpoint accepts measured value, evidence refs, and timezone-aware time.
- Standard FastAPI validation errors return 422; application exceptions use stable error code/message/request ID envelopes.

## 14. Observability and operational configuration

Request middleware assigns/carries request IDs. Structured logs record event names and error categories. LangSmith is optional and graph tracing hides inputs/outputs by default. Configuration includes database URL, JWT keys/algorithm/expiry, bootstrap Admin, optional Groq key/model, optional LangSmith key/project/endpoint, Qdrant URL/key/collection, embedding model/dimension, and Temporal address/namespace/task queue.

Compose health dependencies gate API on PostgreSQL and frontend on API readiness. `/health/ready` checks PostgreSQL only. Temporal server uses its own PostgreSQL service. Temporal worker runs both registered workflows and the outbox dispatcher. Local source data is mounted read-only into API at `/data/incoming/novamart-v1` in Compose; the CLI default outside the container is repository `data/incoming/novamart-v1`.

## 15. Current limitations recorded for future work

- The source is synthetic despite being queried in `HISTORICAL` mode; keep that distinction explicit in the UI and reporting.
- No Olist-specific importer/catalog entry remains; canonical commerce tables remain and are not equivalent to Olist-specific source storage.
- Generic `/dashboard/overview` and normalized `/dashboard/novamart` are separate data paths and can show different coverage.
- The source archive has no product-view/session stream, and its inventory snapshot cannot establish lost demand or stock-out impact on real sales. Simulation has a modeled funnel only; it is not observed customer behavior.
- Simulation emits modeled daily order/payment aggregates, but not customer-level sessions or experiment variant outcomes. The aggregates support simulated sales/payment comparisons; they do not measure real recovery or causal discount lift.
- Region analysis, calibrated anomaly detection, provider integrations, multi-tenant access, public ingestion, backup/restore automation, and production availability targets are not implemented. Current two-standard-deviation checks are short-window screening heuristics only.
