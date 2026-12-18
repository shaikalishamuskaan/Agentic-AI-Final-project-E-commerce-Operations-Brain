# AI E-commerce Operations Brain
## High-Level Design (HLD)

**Document version:** 3.1 (as-built)
**Status:** Implementation-aligned architecture
**Updated:** 2026-12-16
**Companion:** [LLD_v3.md](LLD_v3.md)

---

## 1. Purpose and implementation boundary

AI E-commerce Operations Brain is a single-business operations application. Users ask questions in a private Assistant conversation. The system plans an investigation, calls domain-specific evidence tools, checks evidence coverage, optionally retrieves similar incidents, and returns a source-labelled report. Operators can create and approve simulated operational actions. No action writes to a live commerce, inventory, advertising, payment, or support platform.

The implemented backend is a modular FastAPI application. A separate Temporal worker runs durable investigations and action approval workflows. PostgreSQL is authoritative for application state and structured records. LangGraph performs bounded investigation orchestration. Qdrant stores the searchable incident-memory index; the incident record and outcomes remain in PostgreSQL.

This is an as-built document. It describes checked-in code and current local deployment, not the earlier proposed multi-public-dataset architecture. It distinguishes implemented behavior from constraints and gaps.

## 2. Current scope and limits

Implemented capabilities:

- Login, refresh, logout, three static roles, private conversations, audit events, and user administration.
- NovaMart source archive validation and import into 22 normalized domain tables.
- Date-aware NovaMart analytics for sales, inventory and procurement, campaigns and promotions, customer support and reviews, refunds, payments, and experiment definitions.
- Historical, simulation-only, and combined investigation modes with run-scoped simulation evidence.
- LangGraph planning, specialist routing, evidence reflection, bounded follow-up, root-cause assessment, recommendation generation, and report persistence.
- Durable Temporal execution for Assistant investigations and simulated action approval/execution.
- Incident memory with evidence-aware measured outcomes and semantic retrieval.
- Simulation scenarios, deterministic event generation, approved simulated actions, and run-scoped effects.
- React/TypeScript pages for Overview, Assistant, Simulations, Action approvals, Incident memory, and Team access.

Current limits:

- The only selected source archive is a user-provided, synthetic, fictional single-store dataset. Its original license is not stated. It must not be described as real EPAM or real store history; confirm redistribution rights before sharing the archive.
- The archive covers 2026-09-02 through 2026-11-30, uses INR and `Asia/Kolkata`, and has no valid region dimension for regional comparisons.
- The source rows are stored in NovaMart-specific normalized tables. The importer does not currently populate the generic canonical commerce tables. Those tables and their analytics remain in the code for generic/legacy use.
- In the application, NovaMart source rows are queried in `HISTORICAL` mode and findings use `HISTORICAL` record origin, even though the underlying archive is synthetic. “Historical” means stored source data in this implementation; it does not mean verified real business history.
- Simulation events cover inventory, generated sales/payment outcomes, campaign metrics/status, and support. Simulated sales/payment metrics are generated model outcomes, not actual transactions. Combined mode reports the synthetic NovaMart source and selected simulation run separately.
- Observed product clickstream, verified lost demand, region performance, experiment variant outcomes, causal inference, and live-system actions are not implemented as evidence sources. Simulation generates a modeled product funnel, which is explicitly not observed customer behavior.

## 3. Users and access

| Role | Implemented access |
|---|---|
| `ADMIN` | Application access; manage users; view data; investigate; use simulations, action approvals, and Incident memory. Admin can access user-owned operational resources. |
| `OPS_MANAGER` | View data; investigate; use simulations; propose/review actions subject to four-eyes checks; create and view own incidents. |
| `ANALYST` | View data and investigate. Simulation, Action approvals, Incident memory, and Team access are restricted by the current UI/backend role policies. |

Authentication is JWT access tokens plus an HTTP-only refresh cookie. Conversations and most investigations are owner-scoped. Admin has the broader access described in endpoint policies. The UI is not an authorization boundary; FastAPI services enforce roles and ownership.

## 4. System context and runtime architecture

```mermaid
flowchart LR
    U[Admin / Ops Manager / Analyst] --> FE[React + TypeScript web app]
    FE -->|REST /api/v1 with access token| API[FastAPI modular monolith]
    API --> AUTH[Auth and RBAC]
    API --> APP[Conversation, dashboard, simulation, action, memory services]
    APP --> PG[(Application PostgreSQL)]
    APP --> OB[(Transactional outbox in PostgreSQL)]
    OB --> WD[Temporal/outbox dispatcher in worker process]
    WD --> TS[Temporal server]
    TS --> TW[Temporal worker]
    TW --> IG[LangGraph investigation graph]
    TW --> AW[Action approval workflow]
    IG --> TOOLS[Typed domain evidence tools]
    TOOLS --> PG
    IG --> GROQ[Optional Groq planner/reflection]
    IG --> LS[Optional LangSmith traces]
    IG --> MEM[Incident retrieval]
    MEM --> EMB[Sentence Transformers embeddings]
    EMB --> Q[(Qdrant vector index)]
    MEM --> PG
    CLI[One-shot NovaMart importer] --> PG
    FILES[(Local NovaMart archive)] --> CLI
    SIM[Simulation service and generators] --> PG
    AW --> SIM
```

The Compose stack contains `postgres`, `temporal-postgres`, `temporal`, `qdrant`, `api`, `temporal-worker`, and `frontend`. PostgreSQL application migrations are run through Alembic as an operator/deployment step; the API container does not run migrations automatically. The importer is a CLI operation, not a public ingestion endpoint.

### Component responsibilities

| Component | Responsibility |
|---|---|
| React/Vite frontend | Login and role-aware pages; submit conversations; poll investigation status/report; display evidence; create incident notes, measure outcomes, and review action proposals. |
| FastAPI | Validate requests; authenticate and authorize; persist conversations, investigations, reports, approvals, memory records, and audit events; expose dashboards and simulation APIs. |
| PostgreSQL | Source of truth for users, conversations, workflows, business-source tables, simulation records, incident learning, proposals, approvals, execution, audit, and outbox. |
| Outbox dispatcher | Claim pending events with a lease and start Temporal workflows with deterministic IDs; retry or dead-letter after bounded attempts. |
| Temporal | Durable process coordination, retries, status waits, 24-hour action approval wait, expiration, and execution activity dispatch. |
| LangGraph | Plan domains, run typed specialist tools, reflect on evidence, request at most two additional cycles, assess causes only for cross-domain root-cause intent, prepare recommendations, and build a report. |
| Domain tools | Deterministic, scoped queries; NovaMart tools query normalized `novamart_*` tables. Existing generic tools query canonical commerce/simulation records. |
| Qdrant | Similar-incident candidate index only. Retrieval hydrates authoritative details and outcomes from PostgreSQL and applies owner/origin/run filters. |
| Groq / LangSmith | Optional model-assisted domain classification/reflection and optional trace export. Neither is required as a source of business facts. |

### Layered architecture

```mermaid
flowchart TB
    subgraph L1[1. User interface layer]
        USER[Admin / Ops Manager / Analyst]
        WEB[React + TypeScript web app<br/>Overview · Assistant · Simulations · Actions · Memory · Team]
        USER --> WEB
    end

    subgraph L2[2. API and security layer]
        API[FastAPI REST API]
        AUTH[Authentication · roles · ownership checks]
        API --> AUTH
    end

    subgraph L3[3. Application and workflow layer]
        APP[Conversation · dashboard · simulation · action · memory services]
        OUTBOX[Transactional outbox dispatcher]
        TEMPORAL[Temporal server and worker]
        ACTION_WORKFLOW[Action approval workflow]
        APP --> OUTBOX --> TEMPORAL
        TEMPORAL --> ACTION_WORKFLOW
    end

    subgraph L4[4. Domain and analytics layer]
        SUPERVISOR[LangGraph Supervisor agent<br/>plan question and route domains]
        SALES[Sales specialist agent]
        STOCK[Inventory specialist agent]
        MKT[Marketing specialist agent]
        PAYMENTS[Payments specialist agent]
        SUPPORT[Customer Support specialist agent]
        MEMORY[Incident Memory specialist agent]
        TOOLS[Typed, read-only domain tools<br/>deterministic SQL analytics]
        REFLECTION[Reflection agent<br/>check gaps, limits, contradictions]
        FOLLOWUP[Bounded follow-up router<br/>up to 2 additional cycles]
        RCA[Root-cause assessment<br/>cross-domain questions only]
        PLAN[Action Planning node<br/>recommendations only]
        REPORT[Structured evidence report]
        SIM[Simulation generators and approved action executor]
        ACTION_WORKFLOW --> SIM
        SUPERVISOR --> SALES
        SUPERVISOR --> STOCK
        SUPERVISOR --> MKT
        SUPERVISOR --> PAYMENTS
        SUPERVISOR --> SUPPORT
        SUPERVISOR --> MEMORY
        SALES --> TOOLS
        STOCK --> TOOLS
        MKT --> TOOLS
        PAYMENTS --> TOOLS
        SUPPORT --> TOOLS
        TOOLS --> REFLECTION
        MEMORY --> REFLECTION
        REFLECTION -->|evidence gaps| FOLLOWUP
        FOLLOWUP --> SALES
        FOLLOWUP --> STOCK
        FOLLOWUP --> MKT
        FOLLOWUP --> PAYMENTS
        FOLLOWUP --> SUPPORT
        FOLLOWUP --> MEMORY
        REFLECTION -->|review complete| RCA --> PLAN --> REPORT
    end

    subgraph L5[5. Data and integration layer]
        PG[(PostgreSQL<br/>source of truth)]
        QDRANT[(Qdrant<br/>similarity index)]
        EMBED[Sentence Transformers embeddings]
        MODEL[Optional Groq planner / reflection]
        TRACE[Optional LangSmith traces]
        IMPORT[One-shot NovaMart importer]
        ARCHIVE[(Local NovaMart CSV archive)]
        ARCHIVE --> IMPORT
    end

    WEB -->|REST + access token| API
    APP --> PG
    OUTBOX --> PG
    TOOLS --> PG
    MEMORY --> EMBED --> QDRANT
    MEMORY --> PG
    QDRANT --> MEMORY
    SIM --> PG
    TEMPORAL --> SUPERVISOR
    SUPERVISOR -. optional planning .-> MODEL
    REFLECTION -. optional review .-> MODEL
    SUPERVISOR -. optional trace .-> TRACE
    IMPORT --> PG

    classDef layer fill:#f3f6fb,stroke:#54708f,color:#102033
    class L1,L2,L3,L4,L5 layer
```

The layers describe responsibilities and dependencies, not separate microservices. The UI is a separate frontend service. FastAPI hosts the API and application services in one modular backend. The Temporal worker runs the outbox dispatcher, workflows, and activities; Temporal Server coordinates durable work. The LangGraph supervisor selects specialist nodes, which can run in parallel. Reflection may route at most two follow-up cycles before root-cause assessment, action planning, and report generation. Specialist tools read evidence and calculate metrics; they do not execute actions. PostgreSQL and Qdrant are separate services. Groq and LangSmith are optional integrations.

## 5. Data architecture and provenance

### NovaMart source load

The source catalog identifies `novamart-synthetic-v1`. The importer reads the configured archive under `data/incoming/novamart-v1`, verifies configuration and CSV checksums, declared row counts, the 22-table manifest, foreign keys, and polymorphic inventory movement references. Typed conversion and writes run inside one caller-owned database transaction with dataset-version and ingestion-batch lineage. Stable IDs/checksums make repeat loads idempotent; any import error rolls back the transaction.

The normalized tables are `novamart_stores`, `novamart_categories`, `novamart_customers`, `novamart_experiments`, `novamart_experiment_variants`, `novamart_suppliers`, `novamart_warehouses`, `novamart_campaigns`, `novamart_campaign_metrics`, `novamart_products`, `novamart_promotions`, `novamart_orders`, `novamart_order_items`, `novamart_payments`, `novamart_refunds`, `novamart_inventory`, `novamart_inventory_movements`, `novamart_purchase_orders`, `novamart_purchase_order_items`, `novamart_reviews`, `novamart_support_tickets`, and `novamart_ticket_messages`.

Generic provenance/canonical tables also remain: `dataset_sources`, `dataset_versions`, `ingestion_batches`, `source_entity_maps`, `customers`, `sellers`, `products`, `commerce_orders`, `order_items`, `commerce_payments`, and `commerce_reviews`. The current NovaMart importer writes the normalized NovaMart tables. `/dashboard/overview` and generic analytics use canonical commerce tables; `/dashboard/novamart` and the NovaMart specialist tools use normalized tables.

### Data modes

| Mode | Query behavior |
|---|---|
| `HISTORICAL` | Query available stored source rows. Current NovaMart specialist queries use the synthetic archive, whose findings are labelled `HISTORICAL`; interpret that label using the source disclaimer above. |
| `SIMULATED` | Query events for the selected completed simulation run. No other run or historical source is included. |
| `COMBINED` | Query source and selected-run evidence separately where the domain supports both. Reports retain evidence origin and do not merge unlike measures. |

`record_origin` describes evidence lineage; `data_mode` describes an investigation request. `COMBINED` is never a record origin. Each metric/evidence record carries its source or simulation-run context, date window, units/currency, and limitations where available.

## 6. Implemented end-to-end flows

### 6.1 Conversation investigation

```mermaid
sequenceDiagram
    actor User
    participant Web as React Assistant
    participant API as FastAPI
    participant PG as PostgreSQL
    participant D as Outbox dispatcher
    participant T as Temporal
    participant G as LangGraph
    participant Tool as Domain tools

    User->>Web: Ask question + mode, period, optional run
    Web->>API: POST /conversations/{id}/messages
    API->>PG: Save user message + investigation + outbox atomically
    API-->>Web: Message and investigation ID
    D->>PG: Lease pending INVESTIGATION_START
    D->>T: Start BusinessInvestigationWorkflow
    T->>PG: Validate request and requester/run access
    T->>G: Run graph activity
    G->>G: Apply rule plan and optional Groq classification
    par Selected specialists
        G->>Tool: Sales / Inventory / Marketing / Payments / Support
        Tool->>PG: Scoped deterministic queries
        PG-->>Tool: Rows and provenance
    and Memory specialist when selected
        G->>Tool: Retrieve similar incidents
        Tool->>PG: Hydrate incident and outcome facts
    end
    G->>G: Reflect, run bounded follow-up, assess root cause, prepare recommendations
    G-->>T: Typed evidence-backed report
    T->>PG: Persist agent activity and report, then mark complete
    Web->>API: Poll GET /investigations/{id}
    Web->>API: GET /investigations/{id}/report
    API-->>Web: Status and report
```

Assistant investigations are durable. `POST /api/v1/investigations/analyze` also exists for synchronous, non-persisted analysis. It does not create a durable report/outbox workflow.

### 6.2 Simulation and action approval

```mermaid
sequenceDiagram
    actor Proposer
    actor Reviewer
    participant UI as Web app
    participant API as FastAPI
    participant PG as PostgreSQL
    participant T as Temporal
    participant Sim as Simulation action service

    Proposer->>UI: Create scenario and run
    UI->>API: POST /simulations/scenarios, POST /simulations/runs
    API->>PG: Validate source-linked product/campaign and persist run/events
    Proposer->>UI: Draft action with simulation_run_id
    UI->>API: POST /action-proposals
    API->>PG: Save DRAFT, payload hash, audit event
    Proposer->>API: POST /{proposal_id}/submit
    API->>PG: PENDING_APPROVAL + outbox event
    T->>PG: Load proposal/version
    Reviewer->>API: POST /{proposal_id}/approve or /reject
    API->>PG: Enforce reviewer and payload version, then save decision, outbox, and audit
    T->>Sim: Execute only approved, unexpired action
    Sim->>PG: Append simulation event and action result for selected run
    API-->>UI: Show proposal and execution status
```

All five registered actions are simulation-only: `RESTOCK_PRODUCT`, `PAUSE_CAMPAIGN`, `UPDATE_REORDER_LEVEL`, `CREATE_SUPPORT_TICKET`, and `APPLY_SIMULATED_DISCOUNT`. A proposal is scoped to a run, has a validated typed payload and hash/version, expires after the approval window, cannot be approved by its proposer, and is revalidated at execution. No provider/live-system adapter is present.

### 6.3 Incident memory

An Admin/Ops Manager saves a completed investigation through `POST /api/v1/incidents/learn`. The UI records the question/report summary plus an operator-entered action/follow-up note; new records start with outcome `NOT_MEASURED`. The API stores Incident, outcome, and a versioned learning document in PostgreSQL, then attempts Qdrant indexing. An indexing failure does not erase the PostgreSQL record. An operator can append a measured outcome through `POST /api/v1/incidents/{id}/outcomes`; the request requires a nonempty measured value, one or more evidence IDs, and timezone-aware `measured_at`. The updated learning version is indexed. Memory searches Qdrant for candidates and hydrates incident facts/outcomes from PostgreSQL. Similarity is relevance, not proof of a repeated cause.

## 7. Agent and report policy

The graph domains are `GENERAL`, `SALES`, `INVENTORY`, `MARKETING`, `PAYMENTS`, `SUPPORT`, and `MEMORY`. The rule planner is deterministic baseline; when Groq is configured, a structured classifier may assist, while recognized deterministic domain cues remain authoritative. Selected specialist nodes are dispatched in parallel. The Reflection node checks findings, metrics, requested dates, and missing domain coverage. It may route at most two additional specialist cycles. When Groq reflection fails, deterministic reflection runs.

Root Cause Analysis only evaluates candidate causes for a `CROSS_DOMAIN_ROOT_CAUSE` request. Evidence is not promoted from association to cause without direct support. Action Planning provides recommendations only for action-oriented questions and never executes an action. The report stores its schema version, question, mode/run, timezone/window, source coverage, agent activity, findings, metrics, evidence references, root-cause candidates, recommendations, missing information, assumptions, limitations, and generation time.

## 8. Time, money, and metric controls

- Reporting dates use `Asia/Kolkata` for the NovaMart dataset; database instants are timezone-aware. Date intervals are start-inclusive and end-exclusive.
- The planner resolves relative dates against source/run coverage, requires paired explicit dates, and bounds a request to 366 days.
- Currency values use fixed-precision `NUMERIC` in source models and `Decimal` in analytics. Current NovaMart currency is INR.
- Revenue definitions and metric versions are returned with findings/dashboard data. Paid sales, delivered-item sales, refunds, and attributed campaign revenue are separate measures; none is profit.
- Data absence and source limitations are returned explicitly. Simulation-only orders/payments, lost demand, regional breakdowns, or campaign causal lift are not fabricated.

## 9. Security, privacy, and audit

- Access tokens are short-lived; refresh tokens are rotated and stored as hashes, with an HTTP-only, strict-samesite cookie.
- Route dependencies and service-level ownership checks enforce role and resource access.
- Action proposals, decisions, executions, user management, and selected conversation changes create audit records.
- LangSmith trace metadata contains correlation IDs, mode, model, and workflow identifiers; tracing is disabled unless configured and inputs/outputs are hidden by default.
- PostgreSQL is the authority for records. Qdrant is filtered by origin, run, and requester (except Admin access); stale or unauthorized point payloads are rechecked against PostgreSQL.
- Local dataset files are mounted read-only into the API container when the volume is configured. No external business write credentials are part of the initial action path.

## 10. Deployment and operations

Docker Compose runs the seven services listed in Section 4. The API exposes liveness at `/health` and PostgreSQL readiness at `/health/ready`; readiness does not assert Qdrant, Groq, or Temporal availability. The temporal-worker process runs Temporal workflows and the at-least-once outbox dispatcher. The frontend polls investigation status/report endpoints. Alembic migrations and the NovaMart import are explicit operator commands.

Configuration is loaded with Pydantic Settings from environment/`.env`: database, JWT, bootstrap account, optional Groq and LangSmith, Qdrant/embedding settings, and Temporal address/namespace/task queue. Secrets must not be committed. A missing optional Groq key selects rule planning/deterministic reflection; Qdrant/embedding failures limit incident-memory retrieval/indexing but preserve the PostgreSQL record where the memory service has committed it.

## 11. As-built gaps and follow-up boundaries

The current product is a local prototype using a user-provided synthetic archive and deterministic simulations. It does not yet provide live commerce connectors, public-source acquisition automation, multi-tenant isolation, regional evidence, observed product clickstream, verified lost-demand measurement, calibrated anomaly detection, A/B experiment outcomes, causal lift, or production SLA/backups/disaster recovery. Simulated funnel and anomaly results are demonstrative model outputs, not verified store behavior.
