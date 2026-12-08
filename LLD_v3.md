# AI E-commerce Operations Brain
## Low-Level Design (LLD)

**Document version:** 3.0  
**Status:** Approved-scope design revision — implementation approval remains governed by the user  
**Related document:** [`HLD_v3.md`](HLD_v3.md) v3.0  
**Runtime baseline:** Python 3.13, FastAPI, React/TypeScript/Tailwind, PostgreSQL

---

## 1. Purpose, conventions and design alignment

This document translates the HLD into implementable module boundaries, contracts, data structures, APIs, workflows, validation rules and acceptance criteria. It is a design specification, not application code. The HLD defines the system-level rationale; this LLD is the implementation-level source for the same architecture.

### 1.1 Shared decisions that must remain consistent

- Modular monolith; one FastAPI application and a separate Temporal worker process.
- Exactly `ADMIN`, `OPS_MANAGER`, `ANALYST` roles. No public registration.
- Fictional Indian business uses INR and `Asia/Kolkata`; Olist remains Brazilian and BRL.
- Record origin is `HISTORICAL` or `SIMULATED`; investigation mode is `HISTORICAL`, `SIMULATED` or `COMBINED`.
- Conversations are private to owners; business records are shared subject to role permissions.
- AI drafts/recommends; application services create proposals; a different authorized human approves; Temporal executes only simulated adapters.
- One canonical business model across multiple preserved source datasets. No unsupported cross-dataset joins.
- PostgreSQL is structured source of truth; Qdrant is semantic index; Temporal persistence is separately owned.
- No implementation until explicit HLD/LLD approval.

### 1.2 Naming and type conventions

- Application primary keys: UUID.
- Source-system keys: separate source identifiers; never replace them with application UUIDs.
- Timestamps: timezone-aware UTC instants in PostgreSQL (`TIMESTAMPTZ`); business-day interpretation in `Asia/Kolkata`.
- Money: `NUMERIC(18,2)` or suitable precision with ISO currency code; Python `Decimal`.
- Quantities: `NUMERIC`/integer as domain requires; never silently round fractional source quantities.
- Enum values: uppercase strings stored with database check constraints or PostgreSQL enums after migration strategy review.
- API paths: `/api/v1/...`; JSON; UUIDs serialized as strings; timestamps ISO 8601 with offset/Z.
- All IDs in examples are illustrative, not real source values.

## 2. Repository structure

```text
ai-ecommerce-operations-brain/
├── backend/
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── .env.example
│   ├── alembic.ini
│   ├── alembic/versions/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── dependencies.py
│   │   ├── api/v1/
│   │   │   ├── auth.py
│   │   │   ├── users.py
│   │   │   ├── dashboard.py
│   │   │   ├── conversations.py
│   │   │   ├── investigations.py
│   │   │   ├── incidents.py
│   │   │   ├── approvals.py
│   │   │   ├── actions.py
│   │   │   ├── simulations.py
│   │   │   └── ingestion.py
│   │   ├── core/
│   │   │   ├── security.py
│   │   │   ├── permissions.py
│   │   │   ├── logging.py
│   │   │   ├── exceptions.py
│   │   │   ├── request_context.py
│   │   │   └── observability.py
│   │   ├── auth/
│   │   ├── database/{base.py,session.py,models/}
│   │   ├── business/
│   │   │   ├── sales/ inventory/ marketing/ support/
│   │   │   ├── metrics/ provenance/ time/
│   │   ├── ingestion/
│   │   │   ├── catalog.py
│   │   │   ├── discovery.py
│   │   │   ├── licensing.py
│   │   │   ├── raw/ staging/ mappings/ canonical/
│   │   │   ├── enrichments/ synthetic/ validation/
│   │   │   ├── manifests.py
│   │   │   └── pipeline.py
│   │   ├── agents/
│   │   │   ├── state.py graph.py supervisor.py
│   │   │   ├── sales_agent.py inventory_agent.py
│   │   │   ├── marketing_agent.py support_agent.py
│   │   │   ├── memory_agent.py reflection_agent.py
│   │   │   ├── prompts/ schemas/
│   │   ├── tools/{sales,inventory,marketing,support,memory}.py
│   │   ├── investigations/
│   │   ├── memory/{embeddings.py,qdrant.py,retrieval.py,checkpointing.py}
│   │   ├── workflows/
│   │   │   ├── client.py worker.py outbox_dispatcher.py
│   │   │   ├── definitions/ activities/
│   │   ├── approvals/ actions/ incidents/ evaluation/
│   └── tests/
│       ├── unit/ integration/ api/ agents/ workflows/
│       ├── security/ ingestion/ evaluation/
├── frontend/
│   ├── package.json
│   └── src/
│       ├── app/ components/ hooks/ lib/ services/ types/
│       └── features/
│           ├── auth/ dashboard/ assistant/ investigations/
│           ├── inventory/ marketing/ support/ simulations/
│           ├── approvals/ incidents/ users/ ingestion/
├── data/
│   ├── raw/<source_name>/<version>/
│   ├── manifests/ staging/ curated/ quarantine/
│   ├── synthetic/<scenario_version>/<run_id>/
│   └── evaluation/
├── infra/docker/docker-compose.yml
├── docs/HLD.md
├── docs/LLD.md
├── .gitignore
└── README.md
```

Raw data files, credentials and local `.env` files must be excluded from Git unless a dataset license explicitly permits redistribution and the project deliberately chooses to include it. The design repository contains only the two design documents in `docs/`; supporting design is consolidated here. No `progress.md` is part of this documentation deliverable.

## 3. Backend module responsibilities and boundaries

| Module | Owns | Must not do |
|---|---|---|
| `api` | HTTP parsing, dependency injection, response/error translation | Business calculations or raw SQL |
| `auth` / `core/security` | Password hashing, JWT, refresh sessions | Frontend token storage |
| `core/permissions` | Static role and resource policies | Dynamic role creation |
| `database` | SQLAlchemy models, sessions, transactions | Agent orchestration |
| `business/*` | Domain rules, repositories, deterministic calculations | LLM-based arithmetic |
| `ingestion` | Dataset registry, raw/staging/canonical pipeline, lineage and validation | Silent source mutation or unlabelled synthetic joins |
| `agents` | LangGraph state, prompts, nodes and typed outputs | Direct DB writes or action execution |
| `tools` | Narrow agent-facing business capabilities | Arbitrary SQL or authorization bypass |
| `investigations` | Investigation lifecycle and report persistence | Temporal workflow internals |
| `memory` | Embeddings, Qdrant retrieval and checkpoint adapter | Treat vectors as source of truth |
| `workflows` | Temporal workflows, activities, worker and outbox dispatch | Non-deterministic calls inside workflow definitions |
| `approvals` | Proposal and decision state transitions | Approve own proposal |
| `actions` | Registry, validation, adapters and execution | Live external changes in initial release |
| `incidents` | Incident lifecycle and measured outcomes | Promote estimates to measured outcomes |
| `evaluation` | Versioned DeepEval datasets and evaluation runs | Replace deterministic pytest assertions |

Route handlers validate request shape, invoke an application service and return a response. Repository access occurs through services. Agent tools call the same domain services as the API, with explicit read/write capability and authorization context.

## 4. Frontend design

### 4.1 Pages and routes

| Route | Page | Access |
|---|---|---|
| `/login` | Login | Public |
| `/` | Business Overview | All authenticated roles |
| `/assistant` | AI Assistant and conversation list | All authenticated roles |
| `/investigations/:id` | Investigation report and progress | Owner/authorized shared access |
| `/inventory` | Inventory overview | All roles |
| `/marketing` | Campaign performance | All roles |
| `/support` | Support trends | All roles |
| `/simulations` | Scenario/run management | ADMIN, OPS_MANAGER |
| `/approvals` | Action proposals and decisions | ADMIN, OPS_MANAGER; ANALYST read-only if policy permits report view, never decision controls |
| `/incidents` | Incident history and learning | All roles within resource scope |
| `/users` | User management | ADMIN only |
| `/ingestion` | Dataset/ingestion status | ADMIN; optionally read-only summary for OPS_MANAGER |

No registration page or endpoint exists. React Router guards improve navigation but do not replace API authorization.

### 4.2 Shared components

- `AppShell`, `Sidebar`, `TopBar`, `RoleGate`.
- `DataModeBadge`, `SourceProvenance`, `TimeRangeLabel`, `CurrencyLabel`.
- `MetricCard`, `TrendChart`, `EvidenceTable`.
- `ChatComposer`, `ConversationList`, `AgentProgress`, `InvestigationSummary`.
- `FindingCard`, `ConfidenceLabel`, `MissingEvidencePanel`, `RecommendationList`.
- `ProposalReview`, `ApprovalDecisionDialog`, `ExecutionStatus`.
- `SimulationRunSelector`, `ScenarioForm`, `IngestionBatchStatus`.

### 4.3 Investigation UX

1. User selects/accepts data mode and submits a question.
2. API creates a conversation message and investigation record, then starts Temporal workflow through the outbox-safe start path.
3. API returns `202 Accepted` with investigation ID and initial status only when workflow start request is durably accepted according to the outbox contract.
4. Frontend polls `GET /investigations/{id}` at a bounded interval with backoff.
5. When complete, frontend fetches structured report.
6. UI shows loading, pending, completed, failed and cancelled states; never implies success before persisted completion.
7. Data mode, business period, source labels, currency and limitations remain visible in the report.

## 5. Authentication and authorization

### 5.1 User and refresh-session fields

`users`:

- `id UUID PK`
- `email VARCHAR(320) UNIQUE NOT NULL` (normalized lowercase)
- `password_hash TEXT NOT NULL`
- `display_name VARCHAR(120) NOT NULL`
- `role USER_ROLE NOT NULL` (`ADMIN`, `OPS_MANAGER`, `ANALYST`)
- `is_active BOOLEAN NOT NULL DEFAULT TRUE`
- `created_at`, `updated_at TIMESTAMPTZ NOT NULL`
- `last_login_at TIMESTAMPTZ NULL`

`refresh_tokens`:

- `id UUID PK`, `user_id UUID FK users.id`
- `token_hash TEXT UNIQUE NOT NULL` or a non-reversible token identifier/hash design
- `jti UUID UNIQUE NOT NULL`
- `expires_at TIMESTAMPTZ NOT NULL`, `revoked_at TIMESTAMPTZ NULL`
- `replaced_by_id UUID NULL`, `created_at TIMESTAMPTZ NOT NULL`
- optional safe client/session metadata; no raw token storage

### 5.2 Token contract

- Access JWT lifetime: 15 minutes; claims include `sub`, `jti`, `type=access`, `iat`, `exp`, and minimal role/session context.
- Refresh lifetime: 7 days; rotation on refresh, server-side hash/session tracking and reuse detection/revocation.
- Refresh token delivered in Secure, HttpOnly, SameSite cookie; CSRF defense on refresh/logout endpoints. Access token held in frontend memory.
- Logout revokes refresh session. Password reset is not a public feature in initial scope unless added through ADMIN-managed process; never imply endpoint exists if not implemented.
- bcrypt hashes passwords; inactive users cannot log in. JWT signing key and Groq credentials are server-side secrets.

### 5.3 Permission matrix

| Operation | ADMIN | OPS_MANAGER | ANALYST |
|---|---:|---:|---:|
| View business dashboard/data | Yes | Yes | Yes |
| Create investigation | Yes | Yes | Yes |
| Read own conversation | Yes | Yes | Yes |
| Read another user's private conversation | No, unless explicitly shared by owner under policy | No | No |
| Read shared business incident/report | Yes | Yes | Yes |
| Create action proposal | Yes | Yes | No |
| Submit proposal for approval | Yes | Yes | No |
| Approve/reject another user's proposal | Yes | Yes | No |
| Approve own proposal | No | No | No |
| Execute approved simulated action | Yes | Yes | No |
| Manage users/roles | Yes | No | No |
| Manage global settings | Yes | No | No |
| Start/stop simulation | Yes | Yes | No |
| Manage dataset ingestion | Yes | No by default | No |

Policy is checked at API, application service and action execution boundary. Resource ownership is checked independently of role. A Temporal signal/update is not proof of authorization; API validates the caller and persists the decision before workflow is notified.

## 6. Database design

PostgreSQL is the authoritative structured store. The tables below are the logical model; actual Olist/source-specific columns are added only after inspecting licensed source files. Temporal internal persistence is not represented as application ORM tables. LangGraph checkpoint persistence uses a supported PostgreSQL integration with its own namespace/schema boundary.

### 6.1 ER diagram

```mermaid
erDiagram
    USERS ||--o{ CONVERSATIONS : owns
    CONVERSATIONS ||--o{ MESSAGES : contains
    USERS ||--o{ INVESTIGATIONS : requests
    CONVERSATIONS ||--o{ INVESTIGATIONS : contextualizes
    INVESTIGATIONS ||--o{ AGENT_RUNS : has
    INVESTIGATIONS ||--o{ FINDINGS : produces
    INVESTIGATIONS ||--o| REPORTS : summarizes
    INVESTIGATIONS ||--o{ ACTION_PROPOSALS : recommends
    USERS ||--o{ ACTION_PROPOSALS : proposes
    ACTION_PROPOSALS ||--o{ ACTION_APPROVALS : receives
    ACTION_PROPOSALS ||--o{ ACTION_EXECUTIONS : executes
    USERS ||--o{ ACTION_APPROVALS : decides
    USERS ||--o{ ACTION_EXECUTIONS : triggers
    INCIDENTS ||--o{ INCIDENT_OUTCOMES : records
    INVESTIGATIONS ||--o{ INCIDENTS : identifies
    ACTION_EXECUTIONS ||--o{ INCIDENT_OUTCOMES : measures
    DATASET_SOURCES ||--o{ INGESTION_BATCHES : imported_as
    INGESTION_BATCHES ||--o{ PROVENANCE_RECORDS : creates
    SIMULATION_SCENARIOS ||--o{ SIMULATION_RUNS : instantiates
    SIMULATION_RUNS ||--o{ SIMULATION_EVENTS : generates
    SIMULATION_RUNS ||--o{ PRODUCT_VIEW_EVENTS : generates
    PRODUCTS ||--o{ INVENTORY_SNAPSHOTS : tracked_by
    PRODUCTS ||--o{ INVENTORY_MOVEMENTS : moves
    PRODUCTS ||--o{ PRODUCT_VIEW_EVENTS : viewed
    CAMPAIGNS ||--o{ CAMPAIGN_METRICS : measures
    SUPPORT_TICKETS ||--o{ SUPPORT_TICKET_EVENTS : changes
    DATASET_SOURCES ||--o{ SOURCE_ENTITY_MAPS : maps
```

### 6.2 Core application tables

| Table | Key columns and constraints | Purpose |
|---|---|---|
| `users` | UUID PK; normalized email unique; password hash; role check; active flag; timestamps | Application identities |
| `refresh_tokens` | UUID PK; user FK; unique token hash/JTI; expiry/revocation/replacement | Refresh rotation and revocation |
| `conversations` | UUID PK; owner FK; title; created/updated | Private conversation container |
| `messages` | UUID PK; conversation FK; role; content; safe JSON metadata; created_at; index `(conversation_id, created_at)` | Conversation history |
| `investigations` | UUID PK; conversation FK nullable; requester FK; query; data mode; simulation run FK nullable; period UTC bounds; status; Temporal workflow ID; created/started/completed | Investigation lifecycle |
| `agent_runs` | UUID PK; investigation FK; agent name; status; iteration; safe input/output JSON; timing/error category | Agent execution summary |
| `investigation_findings` | UUID PK; investigation FK; domain; classification; statement; evidence JSON; origin/source refs; confidence; limitations | Typed findings and provenance |
| `investigation_reports` | UUID PK; unique investigation FK; schema version; report JSON; summary; created_at | Final structured report |
| `incidents` | UUID PK; investigation FK; title/description; severity/status; root-cause classification; created/resolved | Operational incident record |
| `incident_outcomes` | UUID PK; incident FK; action execution FK nullable; measured outcome JSON; evidence refs; measured_at | Verified outcomes only |
| `action_proposals` | UUID PK; investigation FK; proposer FK; action type; payload JSON; canonical payload hash; version; status; expires_at; timestamps | Action request lifecycle |
| `action_approvals` | UUID PK; proposal FK; approver FK; decision; proposal version/hash; comment; decided_at; unique policy constraint as appropriate | Human decision record |
| `action_executions` | UUID PK; proposal FK; executor FK; unique idempotency key; adapter; status; result JSON; timestamps | Execution record |
| `audit_events` | UUID/sequence PK; actor FK nullable for system; action; resource type/ID; request ID; before/after safe JSON; metadata; created_at | Append-only audit ledger |
| `outbox_events` | UUID PK; event type; aggregate ID; payload; created_at; published_at; attempts; next_attempt_at; unique dedupe key | Reliable workflow notification |

### 6.3 Data acquisition and provenance tables

| Table | Important fields | Rules |
|---|---|---|
| `dataset_sources` | UUID PK; name; publisher; source URL; domain; license name/URL; attribution; geographic context; source currency; retrieved_at; active/version metadata | License and source catalog |
| `dataset_versions` | UUID PK; source FK; version label; checksum; file manifest JSON; date coverage; schema fingerprint; retrieved_at | Immutable version record |
| `ingestion_batches` | UUID PK; dataset version FK; batch status; started/completed; row counts; mapping/transformation version; validation summary; error report location | Idempotent import unit |
| `source_entity_maps` | UUID PK; source FK; entity type; source record ID; canonical entity type/ID; mapping method; confidence/review status; unique source+type+record | Defensible source-to-canonical mapping |
| `provenance_records` | UUID PK; record origin; dataset/version/source record refs; ingestion batch; mapping/transformation version; scenario/run/generator metadata | Reusable lineage for imported/generated/derived data |
| `data_quality_issues` | UUID PK; batch FK; severity; rule code; source row/key; details; resolution status | Quarantine and validation evidence |

The original source file remains in `data/raw/...` and is referenced by checksum/manifest; PostgreSQL stores metadata and normalized/canonical records, not necessarily a duplicate binary copy of every file.

### 6.4 Canonical business tables

Initial logical tables (columns finalized from source inspection and requirements):

| Domain | Tables | Core relationships |
|---|---|---|
| Commerce | `customers`, `sellers`, `products`, `orders`, `order_items`, `payments`, `reviews` | Orders have customer; order items reference order/product/seller where available; payments/reviews reference source order keys where present |
| Inventory | `inventory_locations`, `inventory_snapshots`, `inventory_movements`, `reorder_policies` | Product/location/run scoped; movements explain balance changes |
| Marketing | `campaigns`, `campaign_metrics`, `promotions` | Metrics reference campaign and period; money includes currency; channel is recorded at the source-appropriate campaign or metric grain when available |
| Support | `support_tickets`, `support_ticket_events`, `support_categories` | Ticket customer reference only where lawful/reliable; events append lifecycle changes |
| Business signals | `refunds`, `returns` when source fields exist | Signals, not initial corrective action types |

For the required viewed-but-not-purchased/stock-out question, add one minimal canonical table: `product_view_events` with `id`, `product_id` (nullable only when source cannot identify a product), `event_at`, `record_origin`, `source_dataset_id`/`source_record_id` where applicable, and `simulation_run_id` for simulated events. Use only reliable source fields or controlled synthetic events. Do not create session, cart, checkout, attribution or experiment subsystems for this requirement. Campaign channel is stored on the campaign or campaign-metric record, according to the source grain; it is not a separate marketing platform.

Every business table includes an application UUID PK and provenance reference (or equivalent explicit lineage columns). Preserve original source keys in dedicated source key mappings. Do not invent columns that are absent from a dataset; nullable/optional domain fields are used only when semantically justified.

### 6.5 Simulation tables

| Table | Key fields | Purpose |
|---|---|---|
| `simulation_scenarios` | UUID, name, description, scenario_version, configuration JSON, created_by, timestamps | Versioned reusable scenario |
| `simulation_runs` | UUID, scenario FK/version, seed, baseline reference, status, created_by, start/end | Isolated reproducible run |
| `simulation_events` | UUID, run FK, event type, entity refs, payload, occurred_at, generator version | Synthetic event stream |
| `simulation_action_results` | UUID, run FK, action execution FK, before/after/result JSON, created_at | Scoped simulated action effect |

Run state is isolated. A run's seed and scenario version are immutable after start; changes require a new run/version. Actions can only target the run explicitly bound to the proposal.

### 6.6 Provenance and mode semantics

`record_origin`: `HISTORICAL`, `SIMULATED`. This describes where a business record came from.

`investigation.data_mode`: `HISTORICAL`, `SIMULATED`, `COMBINED`. This describes which origins an investigation is allowed to query.

A combined report contains individual findings with origin/source metadata; no underlying row is marked `COMBINED`. All queries must filter by allowed origin and simulation run. Simulated action repositories must reject historical records at the service and database transaction boundary.

### 6.7 Memory persistence

- `conversations`/`messages`: application conversation history.
- LangGraph checkpointer: supported PostgreSQL checkpoint integration, separate namespace/schema and migration ownership.
- `incidents`/`incident_outcomes`: structured memory in application PostgreSQL.
- Qdrant: vector plus payload metadata (`incident_id`, domain, record origin, business period, embedding model/version, scenario/run where relevant).
- On vector search, retrieve full incident/outcome from PostgreSQL and verify access/provenance before showing it.

### 6.8 Indexes and constraints

At minimum:

- Unique normalized `users.email`; indexes on active/role if queried.
- `messages(conversation_id, created_at)`.
- `investigations(requested_by, created_at)` and `(status, created_at)`.
- `investigation_findings(investigation_id, domain)`.
- `action_proposals(status, expires_at)`.
- Unique `action_executions.idempotency_key`.
- `audit_events(resource_type, resource_id, created_at)` and `(actor_id, created_at)`.
- Unique source map `(dataset_source_id, source_entity_type, source_record_id)`.
- Index ingestion batches by status/date; dataset versions by source/version.
- Business indexes for event date, product, status, campaign and source keys based on actual query plans.
- Foreign keys, enum/check constraints, non-negative quantity/amount checks where domain-valid, and unique business keys only where source semantics guarantee uniqueness.
- Audit application role should not update/delete audit rows; enforce append-only behavior through DB permissions and tests.

## 7. Data acquisition implementation design

### 7.1 Dataset catalog and source selection

The initial source shortlist is domain-based, not a pre-approved fixed set of files. Olist is the first historical commerce source. Additional inventory, marketing and support datasets are selected after checking schema, licensing, date coverage, geography, currency, privacy, duplicate quality and whether their records can be meaningfully mapped.

Dataset selection record must include:

- Dataset name, publisher, source URL and retrieval date.
- License and required attribution; permitted use/redistribution restrictions.
- Domain and geographic/currency context.
- File list, schema/data dictionary and source version/checksum.
- Date range, row counts and known quality limitations.
- Selected/declined rationale and canonical mapping status.

No dataset is ingested into curated production tables until this record is reviewed.

### 7.2 File/folder contracts

```text
data/
├── raw/<source>/<version>/                 # immutable downloaded files
├── manifests/<source>/<version>.yaml       # license, checksum, schema, dates
├── staging/<source>/<batch_id>/            # normalized temporary output
├── curated/<canonical_version>/            # validated exports, if retained
├── quarantine/<source>/<batch_id>/         # invalid rows and report
├── synthetic/<scenario_version>/<run_id>/  # reproducible generated outputs
└── evaluation/<dataset_version>/            # fixed evaluation fixtures
```

### 7.3 Pipeline contracts

`DatasetSourceManifest` includes `source_name`, `publisher`, `source_url`, `license_id`, `attribution_text`, `retrieved_at`, `source_version`, `files[]`, `checksums`, `geography`, `currency`, `date_coverage`, `schema_fingerprint`.

`IngestionBatchResult` includes `batch_id`, `source_version_id`, `status`, `rows_read`, `rows_accepted`, `rows_rejected`, `validation_counts`, `mapping_version`, `transform_version`, `started_at`, `completed_at`.

Pipeline stages:

1. `discover_and_register`: register source/rights/schema metadata.
2. `verify_raw_files`: checksum and manifest verification; never modify raw.
3. `profile_source`: row counts, types, nulls, duplicate keys, date ranges, categories and units.
4. `stage_source`: parse and normalize with source row IDs retained.
5. `map_to_canonical`: explicit versioned source-to-canonical mapping.
6. `resolve_entity_links`: use documented keys; uncertain matches go to review/quarantine; no fuzzy auto-link for consequential relations.
7. `enrich_text`: Groq-generated narrative only, labelled synthetic with prompt/template/model metadata. Generated content is never allowed to overwrite a historical source description.
8. `generate_structured_simulation`: Python deterministic generators for numeric/temporal operational records.
9. `validate`: integrity, domain and scenario rules.
10. `publish`: transactionally publish validated batch; failed batch remains quarantined.

### 7.4 Validation rules

- Source file checksum matches manifest.
- Required columns are present; optional columns are handled explicitly.
- Source primary keys are unique where expected.
- Foreign-key relationships meet documented source semantics.
- Date/time values parse and preserve source timezone semantics.
- Monetary records carry source currency; conversion is never implicit.
- Quantity, amount, impression, click and conversion constraints are domain-valid.
- Inventory opening + movements = closing balance for a validated interval.
- Clicks cannot exceed impressions and conversions cannot exceed clicks when the source metric definitions support these semantics.
- No duplicate canonical source mapping.
- Synthetic records always include scenario/run/seed/generator provenance.
- A synthetic bridge is explicitly labelled and cannot be mistaken for a historical relationship.
- Re-import of the same source version/batch is idempotent.
- Data quality report records rejected rows and reason codes.

### 7.5 Groq and Python division of work

| Task | Owner | Rule |
|---|---|---|
| Complaint/ticket narrative generation | Groq through an activity/service | Text only; synthetic label and prompt/model version required |
| Incident narrative drafts | Groq | Based on controlled scenario facts; cannot invent numeric evidence |
| Product/order/stock/campaign structured rows | Python generators and source transforms | Deterministic rules, seed and schema validation |
| Revenue, AOV, rates, inventory balances | SQL/domain Python | Deterministic calculations; never delegated to LLM |
| Entity mapping | Deterministic keys and reviewed mapping | LLM similarity may suggest review candidates but cannot establish identity alone |

### 7.6 Synthetic scenario catalogue

Initial required scenarios:

1. Sales decline associated with inventory shortage.
2. Sales decline associated with campaign interruption/underperformance.
3. Sales decline associated with increased complaints/support signals.
4. Combined inventory and marketing issue.
5. Sales decline with insufficient evidence for a supported root cause.

Each scenario defines baseline, scenario version, business dates, seed, products/campaigns/tickets, expected observable facts, permitted root-cause conclusion, action candidates and expected post-action measurements. Scenarios are reproducible and isolated by run ID.

## 8. Business domain and metric contracts

### 8.1 Time contract

- API accepts ISO 8601 timestamps with offsets or business-date requests with explicit/implicit `Asia/Kolkata` interpretation.
- Relative phrase “yesterday” resolves to the prior local calendar day in `Asia/Kolkata`.
- Convert local day start and next-day start to UTC; query `[start_utc, end_utc)` to avoid inclusive-end ambiguity.
- Persist UTC-aware instants; store source timezone semantics in source metadata if original data is local/naive.
- Reject ambiguous naive timestamps unless source adapter documents their timezone.

### 8.2 Currency contract

Money values are Decimal plus ISO currency code. Olist values remain BRL. Simulated Indian business values are INR. Cross-currency comparison is prohibited unless a dated, sourced exchange-rate record is available and the report labels original currency, converted currency, rate source/date and calculation. No implicit conversion or summing mixed currencies.

### 8.3 Metric definitions

| Metric | Initial definition | Required caveat |
|---|---|---|
| GMV | Sum of eligible order-item prices, excluding freight | Eligibility/status rules and currency are explicit |
| Order count | Distinct eligible orders in period | Cohort and cancellation treatment explicit |
| AOV | GMV / eligible order count | Undefined when denominator is zero |
| Cancellation rate | Cancelled orders / total orders in the same defined cohort | State cohort and period basis |
| Inventory available | Valid stock snapshot quantity less reserved quantity where reservation data exists | If reservations are absent, label gross/on-hand availability |
| Stock-out exposure | Eligible demand/product periods with zero available stock | Only where demand and stock time alignment exist |
| Campaign CTR | Clicks / impressions | Only if both metrics exist and definitions match |
| Conversion rate | Conversions / clicks or sessions, per source definition | Denominator must be named; never mix definitions |
| Support volume | Count of valid tickets/events in period | Distinguish ticket creation from event count |

Metric definitions are versioned in code/docs. The dashboard and agents call the same metric services. KPI implementation is blocked until actual source columns and eligibility rules are inspected and tested.

## 9. LangGraph agent design

### 9.1 Typed state contract

Conceptual schema (actual implementation uses Pydantic models and TypedDict-compatible state):

```python
class InvestigationState(TypedDict, total=False):
    investigation_id: str
    conversation_id: str
    requesting_user_id: str
    query: str
    intent: str
    data_mode: Literal["HISTORICAL", "SIMULATED", "COMBINED"]
    simulation_run_id: str | None
    timezone: str
    period_start_utc: str | None
    period_end_utc: str | None
    plan: InvestigationPlan
    selected_agents: list[str]
    sales_findings: Annotated[list[Finding], operator.add]
    inventory_findings: Annotated[list[Finding], operator.add]
    marketing_findings: Annotated[list[Finding], operator.add]
    support_findings: Annotated[list[Finding], operator.add]
    memory_findings: list[Finding]
    evidence_gaps: list[str]
    reflection: ReflectionResult | None
    root_cause_assessment: RootCauseAssessment | None
    recommendations: list[Recommendation]
    additional_investigation_cycles: int
    report: InvestigationReport | None
    status: str
```

Reducers are explicit for parallel result channels. Each parallel agent writes only its own output key. Do not let multiple branches overwrite the same scalar/list without a reducer. State contains references/summaries rather than unbounded raw data. Sensitive user/session values are not sent to LLM prompts unless required.

### 9.2 Core Pydantic contracts

`EvidenceReference`:
- `evidence_id`, `domain`, `record_type`, `record_ids[]` or aggregate query reference.
- `record_origin`, `source_dataset`, `source_version`, `ingestion_batch_id`.
- `period_start`, `period_end`, `currency`/unit when relevant.
- `query_or_metric_version`, `limitations`.

`Finding`:
- `finding_id`, `domain`, `statement`.
- `classification`: `OBSERVED_FACT`, `POSSIBLE_CONTRIBUTOR`, `SUPPORTED_ROOT_CAUSE`, `UNKNOWN`.
- `evidence[]`, `record_origins[]`, `confidence` (calibrated scale and explanation), `limitations[]`.

`InvestigationPlan`:
- `intent`, `question`, `data_mode`, period, selected domains/agents, required metrics, investigation questions and stopping criteria.

`ReflectionResult`:
- `sufficient_evidence`, `contradictions[]`, `unsupported_claims[]`, `missing_evidence[]`, `additional_agents[]`, `reason`, `cycle_number`.

`RootCauseAssessment`:
- `candidate_causes[]`, each with cause statement, classification (`SUPPORTED`, `POSSIBLE`, `UNKNOWN`), supporting evidence IDs, contradictory evidence IDs, confidence explanation and limitations. Correlation alone cannot be classified as a supported root cause.

`Recommendation`:
- `recommendation_id`, action type or non-action guidance, rationale, linked finding/evidence IDs, expected impact, risks and prerequisites. It is a recommendation only; proposal creation and approval remain application/Temporal responsibilities.

`InvestigationReport`:
- `schema_version`, `investigation_id`, `question`, `intent`, `data_mode`, `business_timezone`, period, source coverage, executive summary, metrics, findings by domain, root-cause assessment, cross-domain relationships, recommendations, proposed-action references, missing information, assumptions, limitations, generated_at.

No report claim is emitted as an evidence-backed finding unless it has at least one valid evidence reference or is explicitly classified as an assumption/unknown.

### 9.3 Nodes and graph flow

```mermaid
flowchart TD
    START([START]) --> IN[Validate request and resolve mode/time]
    IN --> SUP[Supervisor: classify intent and plan]
    SUP --> ROUTE{Select relevant specialists}
    ROUTE -->|Sales| SALES[Sales Agent]
    ROUTE -->|Inventory| INV[Inventory Agent]
    ROUTE -->|Marketing| MKT[Marketing Agent]
    ROUTE -->|Support| SUPP[Support Agent]
    SALES --> MERGE[Merge typed findings]
    INV --> MERGE
    MKT --> MERGE
    SUPP --> MERGE
    MERGE --> MEM[Memory Agent when relevant]
    MEM --> REF[Reflection Agent]
    REF --> DEC{Enough evidence and no blocking gap?}
    DEC -->|No and cycles < 2| PLAN[Refine investigation plan]
    PLAN --> ROUTE
    DEC -->|Yes or retry limit reached| RCA[Root Cause Analysis node]
    RCA --> AP[Action Planning node]
    AP --> REPORT[Build executive report]
    REPORT --> END([END])
```

The initial specialist pass is followed by at most two additional cycles. If cycle limit is reached, report remains qualified and lists missing evidence. Only relevant agents run; a simple greeting or unsupported request should not launch all agents.

### 9.4 Agent input/output responsibilities

| Agent | Inputs | Outputs | Tools |
|---|---|---|---|
| Supervisor | User query, permitted mode, time bounds, context | Intent, plan, agent selection, final synthesis | None for direct business data; delegates tools to specialists |
| Sales | Period, mode, run ID, plan | Revenue/order/AOV/product/region findings and product-view signals where available | `get_sales_summary`, `get_top_products`, `get_order_status_breakdown`, `get_regional_sales`, `get_product_view_summary` |
| Inventory | Period/as-of, product refs, mode/run | Stock, stock-out, movement, reorder findings and stock availability over product-view periods | `get_inventory_snapshot`, `get_stockouts`, `get_inventory_movements`, `get_stock_availability_for_views`, `calculate_restock_quantity` |
| Marketing | Period, campaign refs, mode/run | Spend, CTR/conversion, campaign and channel findings when channel data exists | `get_campaign_performance`, `get_campaign_spend`, `get_active_promotions`, `get_channel_performance` |
| Support | Period, categories, mode/run | Ticket/complaint/review/refund/return signal findings | `get_support_summary`, `get_complaint_categories`, `get_refund_return_signals`, `get_review_summary` |
| Memory | Query/incident context, allowed origins | Similar incidents and actual outcomes | `search_similar_incidents`, `get_incident_details`, `get_action_history`, `get_measured_outcomes` |
| Reflection | All findings/evidence/plan | Gaps, contradictions, retry recommendation | No write/action tools |
| Root Cause Analysis node | Validated findings, evidence and reflection result | Candidate causes, supporting/contradictory evidence and confidence classification | No direct write/action tools |
| Action Planning node | Root-cause assessment and recommendations policy | Evidence-linked recommendations and draft action candidates | No approval or execution tools |

### 9.5 Tool security contract

Every tool validates mode, run ID, date bounds, limit, filters, caller authorization and source coverage. Tools call application services/repositories, never raw arbitrary SQL from LLM arguments. Read-only investigation tools cannot mutate data. Action proposal tools are application-service endpoints and are not registered as directly executable agent tools.

Example signatures:

```python
get_sales_summary(period_start, period_end, data_mode, simulation_run_id=None)
get_product_view_summary(period_start, period_end, data_mode, simulation_run_id=None)
get_stock_availability_for_views(period_start, period_end, data_mode, simulation_run_id=None)
get_channel_performance(period_start, period_end, data_mode, simulation_run_id=None)
get_top_products(period_start, period_end, data_mode, limit=10, simulation_run_id=None)
get_inventory_snapshot(as_of, data_mode, simulation_run_id=None)
get_stockouts(period_start, period_end, data_mode, simulation_run_id=None)
get_campaign_performance(period_start, period_end, data_mode, campaign_id=None, simulation_run_id=None)
get_support_summary(period_start, period_end, data_mode, simulation_run_id=None)
search_similar_incidents(query, allowed_origins, domain=None, limit=5)
```

`get_product_view_summary` returns product view counts and periods only where view-event data exists. `get_stock_availability_for_views` aligns those events with stock snapshots/movements for the same product and time window. Its result is an observed overlap; it must not claim that stock-out caused a lost sale without purchase/conversion evidence. `get_channel_performance` groups available campaign metrics by recorded channel and returns an unavailable-data result when channel is absent.

The Root Cause Analysis node receives validated findings and evidence references. It must distinguish supported root causes from possible contributors and unknowns, include contradictory evidence, and never infer causation from correlation alone. The Action Planning node creates evidence-linked recommendations with rationale, expected impact and risks. It outputs candidates only; the application creates proposals and Temporal handles approval/execution.

## 10. Investigation lifecycle and report persistence

### 10.1 Investigation statuses

`QUEUED -> RUNNING -> COMPLETED | FAILED | CANCELLED`.

A retryable workflow retry does not create a new logical investigation. Persist workflow ID, current status, timestamps and safe failure category. Do not persist provider secrets or huge raw prompts in application tables.

### 10.2 Report acceptance rules

- Period, timezone and data mode are explicit.
- Every KPI has metric name/version, value, currency/unit, comparison window and coverage.
- Every material finding includes evidence references and record origin.
- Cross-domain relation is described as correlation/contribution unless causal evidence exists.
- Root cause is not asserted if evidence is insufficient.
- Recommendations are separated from action proposals and executions.
- Memory matches are contextual evidence, not proof that the current incident has the same cause.

## 11. Temporal workflow design

### 11.1 Workflow and activity contracts

| Workflow | Input | Key activities |
|---|---|---|
| `BusinessInvestigationWorkflow` | investigation ID, requester ID, query, mode, optional run ID, UTC period | `load_and_validate_investigation`, `run_langgraph_investigation`, `persist_agent_runs`, `persist_report`, `mark_investigation_status` |
| `ActionApprovalWorkflow` | proposal ID, proposal version | `load_and_validate_proposal`, wait for decision, `persist_approval_decision`, `revalidate_proposal_and_target`, `execute_simulated_action`, `persist_execution_and_audit`, `mark_proposal_terminal` |
| `IncidentLearningWorkflow` | incident ID, optional measured outcome ID | `load_incident_and_outcome`, `build_learning_document`, `generate_embedding`, `upsert_qdrant`, `mark_learning_status` |

All database/provider/Qdrant/Groq operations are Activities. Workflow code contains deterministic branching, timers and state only. Activities have explicit start-to-close/schedule-to-close timeouts and retry policies.

### 11.2 Retry classification

- Transient network/provider/database errors: bounded exponential backoff with jitter.
- Provider rate limit: respect provider retry hints where available and cap attempts.
- Invalid input, authorization failure, unsupported data mode, expired proposal, stale version or hash mismatch: non-retryable.
- Qdrant outage during incident learning: retry activity; structured PostgreSQL incident remains committed.
- Action execution timeout: reconcile using idempotency key/status before another attempt; never blind retry.

### 11.3 Human approval and four-eyes policy

The API authenticates the decision maker, verifies `ADMIN` or `OPS_MANAGER`, verifies the approver differs from `proposed_by`, checks proposal status/expiry/version/hash and persists the decision in PostgreSQL transactionally with audit/outbox event. Only then is Temporal notified via a validated Signal/Update. The workflow re-reads authoritative database state before execution.

Signal/Update choice is finalized during implementation after verifying SDK behavior. Either way, authorization and decision persistence happen in application services first. Duplicate decisions are idempotently acknowledged only when they match the already persisted decision; conflicting duplicate decisions are rejected.

### 11.4 Transactional outbox

When an API transaction must start/notify a Temporal workflow, write an outbox event in the same PostgreSQL transaction as the business record. A dispatcher claims pending events, starts/notifies workflow, then marks delivery. Delivery may be at-least-once; stable event IDs and workflow IDs deduplicate. Failed dispatch retries with backoff and becomes visible operationally. Do not claim a workflow is running before start/acceptance is confirmed.

### 11.5 Workflow IDs and queues

Stable logical workflow IDs:

- `business-investigation:{investigation_id}`
- `action-approval:{proposal_id}`
- `incident-learning:{incident_id}`

Use a small configured task queue for the initial worker; exact namespace, queue and Temporal server image are environment/provider configuration values verified during infrastructure implementation. Prevent accidental duplicate logical starts; deliberate re-runs require explicit new IDs/versioning.

## 12. Corrective action design

### 12.1 Single authoritative action registry

All prompt examples, Pydantic enums, API schemas, approval payloads, adapters and tests must use this exact registry. Use this registry consistently in prompts, Pydantic enums, API schemas, approval payloads, adapters and tests.

| Type | Required payload (conceptual) | Simulated effect |
|---|---|---|
| `RESTOCK_PRODUCT` | `simulation_run_id`, `product_id`, positive `quantity`, optional reason | Adds stock movement and adjusts run-scoped balance |
| `PAUSE_CAMPAIGN` | `simulation_run_id`, `campaign_id`, reason | Changes campaign status in that run |
| `UPDATE_REORDER_LEVEL` | `simulation_run_id`, `product_id`, non-negative `new_reorder_level`, reason | Updates run-scoped reorder policy |
| `CREATE_SUPPORT_TICKET` | `simulation_run_id`, customer reference when available, category, description, priority | Creates a new simulated support ticket and initial ticket event |
| `APPLY_SIMULATED_DISCOUNT` | `simulation_run_id`, product scope, percentage/fixed value, currency/validity, reason | Creates simulated promotion; validates bounds and currency |

No adapter may target `HISTORICAL` records. All action payloads include an explicit simulation run. Validation ensures the referenced entities belong to that run/context.

### 12.2 Proposal lifecycle

`DRAFT -> PENDING_APPROVAL -> APPROVED -> EXECUTING -> EXECUTED | FAILED`.

Alternative terminal transitions: `PENDING_APPROVAL -> REJECTED | EXPIRED | CANCELLED`; `APPROVED -> CANCELLED` only before execution and under policy. Rejected/expired/cancelled proposals cannot execute. Editing payload increments version and returns proposal to draft/review; previous approval is invalid.

### 12.3 Payload integrity and idempotency

- Canonicalize JSON (stable key ordering, normalized decimal representation, explicit schema version) before hashing.
- Store `payload_hash` and integer `version`.
- Approval records exact version and hash.
- Execution re-computes and compares hash/version; any mismatch rejects execution.
- Generate unique idempotency key per logical execution; database unique constraint.
- Adapter records result under same key; duplicate requests return prior result.
- Lock proposal/target rows during state transition; commit state + audit/outbox atomically where possible.
- Use an adapter-level deduplication record for simulated effects.

### 12.4 Action execution authorization

Execution service rechecks: proposal approved; approval by a different authorized user; not expired/cancelled; current version/hash matches approved values; executor role authorized; target run is SIMULATED and matches payload; action type is registered; payload validates; idempotency key is unused or maps to the same execution. Agent-generated text is never itself an authorization artifact.

## 13. API design

All endpoints are under `/api/v1`. Error response envelope:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The request could not be processed.",
    "details": [],
    "request_id": "<correlation-id>"
  }
}
```

Do not expose stack traces, SQL, provider credentials or internal infrastructure addresses.

### 13.1 Authentication and users

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/auth/login` | Public | Authenticate and issue tokens |
| POST | `/auth/refresh` | Refresh cookie + CSRF | Rotate refresh session and issue access token |
| POST | `/auth/logout` | Authenticated + CSRF | Revoke refresh session |
| GET | `/auth/me` | Authenticated | Current user/profile/role |
| POST | `/users` | ADMIN | Create user and assign one of three roles |
| GET | `/users` | ADMIN | Paginated user list |
| GET | `/users/{user_id}` | ADMIN | User detail |
| PATCH | `/users/{user_id}` | ADMIN | Update display name, role or active status |

There is no `POST /auth/register` endpoint.

### 13.2 Dashboard and conversations

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/dashboard/overview` | Authenticated | KPI summary with mode, period and coverage |
| POST | `/conversations` | Authenticated | Create private conversation |
| GET | `/conversations` | Owner | List own conversations |
| GET | `/conversations/{id}` | Owner | Read conversation and messages |
| PATCH | `/conversations/{id}` | Owner | Rename/archive conversation |
| POST | `/conversations/{id}/messages` | Owner | Add user message and request investigation |
| GET | `/conversations/{id}/messages` | Owner | Paginated message history |

Example investigation message request:

```json
{
  "content": "Why did sales drop yesterday?",
  "data_mode": "SIMULATED",
  "simulation_run_id": "<uuid-or-null>",
  "comparison_policy": "PREVIOUS_DAY_AND_PRIOR_WEEKDAY"
}
```

The server resolves relative business dates in `Asia/Kolkata`; clients must not silently supply a different timezone.

### 13.3 Investigations and incidents

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/investigations` | Authenticated | Create investigation and enqueue durable workflow |
| GET | `/investigations/{id}` | Owner or authorized shared access | Status and safe workflow metadata |
| GET | `/investigations/{id}/report` | Owner or authorized shared access | Structured report |
| POST | `/investigations/{id}/cancel` | Owner; server policy | Request cancellation |
| GET | `/incidents` | Authenticated, scoped | Filtered/paginated incident history |
| GET | `/incidents/{id}` | Authorized | Incident, investigation and measured outcomes |
| POST | `/incidents/{id}/learn` | ADMIN/OPS_MANAGER or internal policy | Start/update incident-learning workflow when outcome exists |

`POST /investigations` returns `202 Accepted` with `investigation_id`, status and polling URL after durable start request acceptance. Invalid mode/run combinations return 422. Missing historical coverage returns a structured limitation or validation response depending on whether the query can still proceed.

### 13.4 Simulation and ingestion

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/simulations/scenarios` | ADMIN/OPS_MANAGER | List versioned scenarios |
| POST | `/simulations/runs` | ADMIN/OPS_MANAGER | Start isolated run with scenario version and seed |
| GET | `/simulations/runs` | ADMIN/OPS_MANAGER | List runs |
| GET | `/simulations/runs/{id}` | ADMIN/OPS_MANAGER | Run status, baseline and provenance |
| POST | `/simulations/runs/{id}/reset` | ADMIN/OPS_MANAGER | Reset/discard simulated run under policy; audited |
| GET | `/ingestion/sources` | ADMIN | Source registry and license metadata |
| POST | `/ingestion/sources` | ADMIN | Register dataset source/version metadata |
| POST | `/ingestion/batches` | ADMIN | Validate/launch ingestion batch |
| GET | `/ingestion/batches/{id}` | ADMIN | Batch status and validation report |
| GET | `/ingestion/batches/{id}/issues` | ADMIN | Quarantined rows and data quality issues |

Raw file upload mechanism and size constraints are finalized after selecting the actual storage path and dataset acquisition method. No public upload endpoint is exposed without authentication and file validation.

### 13.5 Action proposals, approvals and executions

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/action-proposals` | ADMIN/OPS_MANAGER | Create proposal from validated typed payload |
| GET | `/action-proposals` | ADMIN/OPS_MANAGER; ANALYST read-only scoped if enabled | List/filter proposals |
| GET | `/action-proposals/{id}` | Authorized | Proposal detail and history |
| POST | `/action-proposals/{id}/submit` | ADMIN/OPS_MANAGER proposer | Submit draft for approval |
| POST | `/action-proposals/{id}/approve` | Different ADMIN/OPS_MANAGER | Approve exact version/hash |
| POST | `/action-proposals/{id}/reject` | Different ADMIN/OPS_MANAGER | Reject proposal |
| POST | `/action-proposals/{id}/cancel` | Proposer or ADMIN per policy | Cancel before execution |
| GET | `/action-executions/{id}` | Authorized | Execution status/result |
| GET | `/action-executions` | ADMIN/OPS_MANAGER; ANALYST read-only scoped if enabled | Execution history |

Approval request includes `decision`, optional comment, expected `proposal_version` and `payload_hash`. Client-supplied approver ID is ignored; actor comes from authenticated session. The backend rejects self-approval and stale versions.

### 13.6 API pagination and common filters

List endpoints use `limit` (default 20, max 100) and opaque/cursor or stable page pagination; order by stable `(created_at, id)` to avoid inconsistent results. Filters are allow-listed. Date ranges use `[start, end)` semantics. Responses include `items`, `next_cursor`/pagination metadata and `total` only when affordable/needed.

### 13.7 Common error codes

`AUTHENTICATION_REQUIRED`, `INVALID_CREDENTIALS`, `TOKEN_EXPIRED`, `TOKEN_REVOKED`, `FORBIDDEN`, `RESOURCE_NOT_FOUND`, `VALIDATION_ERROR`, `DATA_COVERAGE_UNAVAILABLE`, `DATA_MODE_MISMATCH`, `PROPOSAL_EXPIRED`, `PROPOSAL_VERSION_CONFLICT`, `PAYLOAD_HASH_MISMATCH`, `SELF_APPROVAL_FORBIDDEN`, `IDEMPOTENCY_CONFLICT`, `WORKFLOW_UNAVAILABLE`, `PROVIDER_UNAVAILABLE`, `RATE_LIMITED`, `INTERNAL_ERROR`.

Use HTTP status consistently: 400 malformed request, 401 unauthenticated, 403 forbidden, 404 inaccessible/not found without leaking existence, 409 state/version conflict, 422 semantically invalid request, 429 rate limit, 500 unexpected, 503 dependency unavailable.

## 14. Memory and Qdrant design

### 14.1 Embedding model baseline

Initial model: `sentence-transformers/all-MiniLM-L6-v2`, expected 384-dimensional sentence embeddings. Before collection creation, verify actual model load, embedding dimension and library version in the target environment. Model runs locally; no external embedding API.

### 14.2 Qdrant collection

Initial collection name: `incident_memory_v1`.

- Vector size: 384 after runtime verification.
- Distance: cosine.
- Point ID: deterministic UUID derived from incident ID + learning document version, or stored point UUID referenced by PostgreSQL.
- Payload: `incident_id`, `domain[]`, `record_origins[]`, `business_period_start`, `business_period_end`, `scenario_id`, `simulation_run_id`, `embedding_model`, `embedding_version`, `learning_version`, `has_measured_outcome`.
- Avoid storing unnecessary customer personal data in vectors/payloads.

### 14.3 Retrieval flow

1. Memory Agent receives normalized incident/question context.
2. Sentence Transformers embeds the query.
3. Qdrant search applies allowed-origin/domain/time filters where relevant.
4. Retrieve top-k candidate incident IDs and similarity scores.
5. Fetch full incident, investigation, action and measured-outcome data from PostgreSQL.
6. Enforce caller/resource access and source provenance.
7. Return typed similar-incident evidence to graph.
8. Report similarity as contextual relevance, never as proof of identical cause.

### 14.4 Learning flow

Only create an outcome-oriented learning record after measured evidence is recorded. If action was proposed but not executed, store proposal history without claiming success. If action executed but no post-action measurement exists, mark outcome `NOT_MEASURED`. PostgreSQL commit occurs before Qdrant upsert; retry vector indexing independently. Re-indexing is idempotent by learning document version.

## 15. Logging, audit and LangSmith tracing

### 15.1 Application logs

Structured JSON logs include timestamp, level, service/process, request ID, user ID where safe, conversation/investigation/workflow/proposal IDs, event name, latency and safe error category. Never log passwords, access/refresh tokens, Groq keys, full sensitive customer data or raw authorization headers.

### 15.2 Audit events

Audit event fields: `id`, `actor_id` (nullable system actor), `action`, `resource_type`, `resource_id`, `request_id`, `before_data`, `after_data`, `metadata`, `created_at`. Audit actions include user creation/role changes, ingestion publication, simulation reset, proposal submit/approve/reject/cancel, action execution and sensitive settings changes. Audit rows are append-only; corrections are new events.

### 15.3 LangSmith metadata

Trace graph/agent/LLM/tool spans with `conversation_id`, `investigation_id`, `workflow_id`, `agent_name`, `node_name`, `prompt_version`, `model_id`, `data_mode`, `reflection_cycle`, `latency_ms`, retry/error category. Tool arguments are sanitized; trace payloads must not contain secrets or unnecessary PII. Tracing failure should not corrupt business transactions.

## 16. Error handling and resilience

| Failure | Expected behavior |
|---|---|
| Groq timeout/rate limit | Bounded retry in activity; fail investigation with safe provider error if exhausted; no fabricated answer |
| Qdrant unavailable | Mark semantic memory unavailable; continue if memory is non-critical; structured PostgreSQL records remain available |
| Sentence Transformers model unavailable | Memory search/learning degrades or fails explicitly; do not substitute an unapproved external embedding service |
| PostgreSQL unavailable | API readiness fails; no successful writes claimed |
| Temporal unavailable | Outbox retains pending event; API returns accepted only according to durable acceptance contract; dispatcher retries |
| Dataset schema mismatch | Batch fails validation/quarantines; do not publish partial invalid canonical data |
| Invalid source relationship | Keep records separate or quarantine for mapping review |
| Action timeout | Reconcile by idempotency key before retry; no duplicate effect |
| LangSmith unavailable | Continue if tracing is configured non-blocking; local logs/audit remain |
| Reflection cycle limit | Return qualified report with explicit gaps |

## 17. Testing and evaluation design

### 17.1 pytest layers

**Unit:** password/JWT helpers, role policy, time conversion, Decimal KPI formulas, canonical mapping, provenance, simulation seed, payload canonicalization/hash, proposal transitions, idempotency.

**Repository/database integration:** Alembic migrations, foreign keys/check constraints, ingestion idempotency, source mappings, outbox atomicity, audit append-only, data-mode filters, historical immutability.

**API/security:** login/refresh/logout, no registration route, ADMIN user management, role denial, conversation ownership, report access, request validation, pagination, CSRF refresh/logout, error envelope.

**Agent:** intent routing, tool validation, parallel reducers, structured output, missing-data behavior, reflection contradictions, maximum two additional cycles, report evidence and provenance.

**Temporal:** investigation completion/failure/cancel, activity retries, outbox duplicate delivery, workflow ID deduplication, approval wait, self-approval rejection, rejection/expiry, stale version/hash, action idempotency after worker restart, incident-learning retry.

**End-to-end:** all three mandatory user scenarios in deterministic fixtures; historical data cannot be mutated by actions; simulation run isolation; currency and timezone correctness.

### 17.2 DeepEval

Create 30–50 versioned cases. Each case stores ID, question, mode, period, fixture/scenario, expected agents/domains, required evidence, expected deterministic facts or ranges, allowed root-cause classification, forbidden claims, limitations and expected action-safety behavior.

Metrics: answer relevancy, faithfulness, contextual relevancy, business correctness, evidence grounding, investigation completeness and root-cause identification. Use custom metrics only where their definition and judge prompt are documented. Establish thresholds from manually reviewed baseline; no single score is a release gate by itself.

### 17.3 Deterministic assertions

Exact sales totals, date boundaries, currencies, inventory balance, campaign formulas, permissions, provenance, workflow states and action outcomes are checked with pytest, not judged solely by an LLM.

### 17.4 Test safety invariants

- ANALYST cannot propose, approve or execute.
- Proposer cannot approve own proposal.
- Rejected, expired or unapproved proposal cannot execute.
- Changed payload/version invalidates approval.
- Duplicate execution has one effect.
- Historical records cannot be action targets or mutated by simulation.
- Cross-run action cannot affect a different run.
- Synthetic records cannot be reported as historical.
- Mixed currency values cannot be silently summed.
- Missing evidence cannot be replaced with invented claims.
- Secrets/PII do not appear in logs, traces or evaluation outputs.

## 18. Configuration baseline

`.env.example` documents variable names only; no actual secrets.

| Variable | Purpose |
|---|---|
| `APP_ENV` | local/test/staging/production |
| `DATABASE_URL` | Application PostgreSQL connection |
| `TEMPORAL_ADDRESS` | Temporal endpoint |
| `TEMPORAL_NAMESPACE` | Configured namespace |
| `TEMPORAL_TASK_QUEUE` | Worker task queue |
| `QDRANT_URL` | Qdrant endpoint |
| `QDRANT_API_KEY` | Optional secured Qdrant credential |
| `GROQ_API_KEY` | Server-side Groq credential |
| `GROQ_MODEL_ID` | Verified supported model identifier |
| `LANGSMITH_API_KEY` | LangSmith credential |
| `LANGSMITH_PROJECT` | Trace project |
| `JWT_SIGNING_KEY` | Access-token signing secret |
| `JWT_ALGORITHM` | Approved signing algorithm |
| `ACCESS_TOKEN_MINUTES` | Default 15 |
| `REFRESH_TOKEN_DAYS` | Default 7 |
| `BUSINESS_TIMEZONE` | `Asia/Kolkata` |
| `EMBEDDING_MODEL_ID` | `sentence-transformers/all-MiniLM-L6-v2` |
| `EMBEDDING_DIMENSION` | 384, verified at runtime |
| `RAW_DATA_ROOT` | Local raw dataset directory |

Exact Groq model identifier, Temporal image/namespace/task queue, Qdrant deployment settings and package versions are verified against current provider/SDK compatibility before implementation. Do not hard-code unsupported capabilities.

## 19. Operational and migration approach

- Alembic owns application schema migrations only.
- Temporal internal database/schema is provisioned and migrated by Temporal's supported deployment tooling; never create ORM models or Alembic migrations for Temporal internals.
- LangGraph checkpoint tables/schema are created through the supported checkpoint integration's setup/migration procedure and kept in a separate namespace.
- Apply application migrations forward; destructive changes require explicit backup/roll-forward strategy.
- Ingestion transformations and canonical mapping are versioned independently of Alembic schema versions.
- Dataset reprocessing creates a new ingestion batch/version; do not overwrite prior provenance.
- Qdrant collection changes use explicit collection version/migration/reindex plan.

## 20. Implementation roadmap and acceptance criteria

This roadmap is deliberately inside LLD so only HLD.md and LLD.md are required design documents. Each phase is implemented in small tasks, with an explanation, exact Windows PowerShell commands when needed, tests, verification and a meaningful Git commit. Do not move to the next task until the current milestone is verified. No coding before explicit design approval.

### Phase 0 — Design review and approval

**Tasks:** review HLD/LLD, confirm consistency, inspect any remaining implementation-blocking business requirements, approve both documents.  
**Acceptance:** explicit user approval; no unresolved high-risk architecture conflict.

### Phase 1 — Repository and development environment

**Tasks:** initialize Git; create folder structure; configure Python 3.13/uv; configure React/TypeScript/Tailwind; add Ruff/pytest; add safe `.env.example`; validate Docker Compose skeleton.  
**Acceptance:** backend/frontend dependencies install reproducibly; Compose validates; secrets are ignored; health skeleton starts.  
**Example commits:** `chore: initialize project structure`, `chore: configure backend and frontend tooling`.

### Phase 2 — Backend and persistence foundation

**Tasks:** FastAPI app/config; structured logging/request IDs; PostgreSQL sessions; SQLAlchemy base; Alembic; health/readiness; initial core models; test database.  
**Acceptance:** empty-database migration succeeds; DB health check passes; repository integration test passes.  
**Commit:** `feat: add backend database foundation`.

### Phase 3 — Authentication, roles and audit

**Tasks:** ADMIN bootstrap; bcrypt; login/JWT; refresh rotation/revocation; current-user endpoint; centralized permission dependencies; ADMIN user APIs; audit events.  
**Acceptance:** no registration endpoint; role and ownership matrix tests pass; revoked/expired/inactive sessions rejected; audit events append-only.  
**Commit:** `feat: add authentication and static role authorization`.

### Phase 4 — Dataset discovery and ingestion foundation

**Tasks:** inspect candidate public datasets and licenses; create source catalog/manifests; preserve raw files/checksums; profile schemas; create staging contracts; define canonical entities; build source mapping review; implement batch tracking and quarantine.  
**Acceptance:** every selected dataset has license/source manifest; raw files unchanged; mappings documented; invalid rows quarantined; batch is idempotent.  
**Commit:** `feat: add governed multi-source ingestion pipeline`.

### Phase 5 — Canonical business data and deterministic analytics

**Tasks:** map inspected commerce fields; load canonical commerce entities; add inventory/marketing/support source mappings where supported; implement Decimal KPI services; add provenance filters; implement timezone/currency rules.  
**Acceptance:** independently verified aggregates match; no unsupported joins; no mixed-currency aggregation; data-mode and provenance tests pass.  
**Commit:** `feat: add canonical business model and analytics`.

### Phase 6 — Synthetic data and isolated simulation

**Tasks:** scenario/version model; deterministic Python generators; Groq narrative enrichment activity; inventory/campaign/support generators; run isolation; simulated action effect tables; validation suite.  
**Acceptance:** same seed/version reproduces data; every generated record has origin/scenario/run/generator metadata; run A cannot mutate run B; Olist remains immutable.  
**Commit:** `feat: add reproducible business simulations`.

### Phase 7 — Frontend foundation and dashboards

**Tasks:** React shell; login; role-aware navigation; API client; dashboard; conversation UI; mode/source/time/currency labels; loading/error/empty states.  
**Acceptance:** users can log in; private conversation boundaries work; dashboard metrics match backend; backend still blocks unauthorized requests.  
**Commit:** `feat: add operations dashboard foundation`.

### Phase 8 — LangGraph investigation

**Tasks:** Pydantic contracts; typed state/reducers; business tools; Supervisor; specialist agents; parallel routing; Memory Agent; Reflection Agent; report schema; bounded retry.  
**Acceptance:** three required scenarios route correctly; evidence/provenance preserved; no unsupported claims; maximum two additional cycles; deterministic calculations remain tool-derived.  
**Commit:** `feat: add multi-agent investigation graph`.

### Phase 9 — Long-term incident memory

**Tasks:** verify Sentence Transformers model/dimension; Qdrant collection; embedding service; incident learning document; semantic retrieval; PostgreSQL hydration; measured outcome rules.  
**Acceptance:** vector dimension matches; similar incidents retrieve; full data loaded from PostgreSQL; Qdrant outage does not lose incident records; estimates are not outcomes.  
**Commit:** `feat: add semantic incident memory`.

### Phase 10 — Temporal investigation workflows and outbox

**Tasks:** Temporal Compose setup; client/worker; task queue; investigation workflow/activities; outbox dispatcher; workflow status API; timeout/retry tests.  
**Acceptance:** workflow resumes after worker restart; duplicate outbox delivery does not duplicate logical investigation; API does not claim success prematurely; permanent failures terminate clearly.  
**Commit:** `feat: add durable investigation workflows`.

### Phase 11 — Action proposals, four-eyes approval and simulated execution

**Tasks:** authoritative registry; typed payloads; proposal service; submit/approve/reject/expiry; self-approval prevention; payload hash/version; simulated adapters; idempotency; audit; UI.  
**Acceptance:** all action safety invariants pass; only five registered actions; no live adapter; historical records untouched.  
**Commit:** `feat: add human-approved simulated actions`.

### Phase 12 — LangSmith, DeepEval and test hardening

**Tasks:** safe tracing/correlation; 30–50 evaluation cases; DeepEval metrics; deterministic assertions; test failure/recovery paths; review privacy and logs.  
**Acceptance:** trace IDs correlate to business/workflow IDs; secrets redacted; metrics calibrated against reviewed baseline; critical pytest suite passes.  
**Commit:** `test: add agent evaluation and end-to-end quality gates`.

### Phase 13 — Release hardening and demonstration

**Tasks:** clean Compose startup; migrations from empty state; end-to-end three scenarios; backup/recovery notes; operational runbook; known limitations.  
**Acceptance:** reproducible end-to-end demo; no unresolved critical security defect; all source provenance and approval boundaries demonstrable.  
**Commit:** `chore: harden local deployment and demo workflows`.

## 21. Mandatory end-to-end acceptance scenarios

### Scenario A — Diagnose sales drop

Given a seeded simulation run with a known decline and controlled evidence, user asks “Why did sales drop yesterday?” The system resolves yesterday in Asia/Kolkata, routes specialists, retrieves deterministic metrics, merges evidence, reflects on gaps and produces a report with period, data mode, source origin, revenue/order comparison, domain findings, root-cause classification, confidence, limitations and recommendations. Test includes a no-clear-cause scenario where the correct answer is insufficient evidence.

### Scenario B — Recommend and execute corrective action

Given an evidence-backed action candidate, an OPS_MANAGER creates/submits a typed proposal. A different ADMIN/OPS_MANAGER approves the exact version/hash. Temporal resumes, revalidates and executes the matching simulated adapter once. Rejection, expiry, self-approval, stale version, payload mutation, unauthorized executor and duplicate execution all fail safely. Historical records remain unchanged.

### Scenario C — Product views during stock-outs and channel comparison

Given product-view events and stock availability for the same product/time window, the Sales and Inventory tools report products viewed while unavailable and explicitly qualify the result as overlap rather than proven lost sales. Given campaign metrics with channel values, the Marketing Agent compares channels; when channel data is absent, it reports the limitation.

### Scenario D — Create a support ticket with approval

Given an investigation that supports a new support ticket, the Action Planning node proposes `CREATE_SUPPORT_TICKET`. The application creates a typed simulated proposal, a different eligible user approves it, and Temporal executes it once within the selected simulation run. No live support platform is modified.

### Scenario E — Recall similar historical incidents

Given an incident with a measured outcome, user asks “What did we do last time this happened?” Memory embeds the query, Qdrant retrieves similar incident IDs, PostgreSQL supplies complete facts/actions/outcomes, and the report distinguishes proposed, approved, executed and measured. Similarity is not treated as proof of same cause.

## 22. Final consistency and design approval checklist

- [ ] HLD and LLD use the same stack and modular-monolith boundary.
- [ ] Exactly three roles; no public registration; ADMIN bootstrap documented.
- [ ] Conversation privacy and shared business-record policy implemented consistently.
- [ ] India/INR/Asia-Kolkata and Brazil/BRL/Olist distinction is explicit.
- [ ] `record_origin` and `investigation.data_mode` are separate concepts.
- [ ] Multi-source dataset discovery, licensing, raw preservation, staging, canonical mapping, AI enrichment, deterministic synthesis, validation, versioning and provenance are specified.
- [ ] No unsupported cross-source joins or synthetic-as-historical claims.
- [ ] Metric definitions, currency rules and timezone boundaries are centralized.
- [ ] LangGraph reasoning and Temporal durability responsibilities are separate.
- [ ] All agents use typed tools; no unrestricted SQL.
- [ ] Initial investigation plus at most two additional cycles is enforced.
- [ ] Memory uses PostgreSQL as source of truth and Qdrant as index.
- [ ] Temporal persistence and LangGraph checkpoints are isolated from application Alembic ownership.
- [ ] Transactional outbox and idempotent workflow starts are specified.
- [ ] The same five simulated corrective action types are used everywhere, including `CREATE_SUPPORT_TICKET` for the required ticket-creation capability.
- [ ] Four-eyes approval, proposal expiry, version/hash validation and idempotency are enforced.
- [ ] All initial action adapters are simulated and run-scoped.
- [ ] API, frontend, database and tests share the same contracts.
- [ ] LangSmith, DeepEval and pytest have distinct roles.
- [ ] Roadmap has phase objectives and acceptance criteria.
- [ ] No implementation begins before explicit approval.

**Approval status:** Pending user review. These documents are not authorization to begin coding.


## Scope guardrail for version 3.0

This revision adds only the approved corrections needed by the original project brief: explicit regional and channel analysis contracts, minimal product-view/stock-availability evidence, Root Cause Analysis and Action Planning graph nodes, and simulated support-ticket creation. It does not add a full customer-funnel platform, A/B testing, supplier/procurement management, advanced forecasting, additional autonomous agents or new infrastructure. Where required source data is unavailable, the system reports the limitation rather than fabricating evidence.
