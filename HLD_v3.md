# AI E-commerce Operations Brain
## High-Level Design (HLD)

**Document version:** 3.0  
**Status:** Approved-scope design revision — implementation approval remains governed by the user  
**Business context:** Fictional Indian e-commerce business  
**Companion document:** [`LLD.md`](LLD.md)

---

## 1. Purpose

The AI E-commerce Operations Brain is an agentic business-operations application. It helps operations teams investigate business performance across sales, inventory, marketing and customer support; identify evidence-supported causes; retrieve lessons from previous incidents; recommend corrective actions; and execute approved actions in a controlled simulated environment.

It is not intended to be a generic chatbot or an unrestricted autonomous operator. Business facts come from governed data and deterministic tools. Agents plan and interpret evidence, while application services enforce business rules, authorization, approval and execution safety.

This HLD describes the system boundary, major components, responsibilities, architecture, data strategy, workflows, security, deployment, quality attributes and delivery approach. The companion LLD specifies module structure, schemas, tables, APIs, graph state, action contracts, workflow activities and test cases. Both documents describe the same system and must be read together.

## 2. Goals and measurable outcomes

The system must demonstrate:

1. Multi-agent investigation with intent classification, specialist routing and parallel work where appropriate.
2. Cross-domain reasoning grounded in actual retrieved business evidence.
3. A reproducible multi-source data acquisition pipeline that creates a canonical business dataset without falsely joining unrelated records.
4. Historical, simulated and carefully controlled combined investigations.
5. Evidence-backed structured reports that distinguish facts, hypotheses, supported root causes and unknowns.
6. Similar-incident retrieval and learning from measured outcomes.
7. Human-approved corrective actions, with no live external business-system changes in the initial release.
8. Durable long-running execution and approval waiting through Temporal.
9. Role-based access control, private conversations, auditability and operational observability.
10. Automated software testing and LLM/agent evaluation.

## 3. Scope

### 3.1 In scope

- One fictional Indian e-commerce business workspace.
- Sales, order, product, inventory, marketing and customer-support analysis.
- Multiple public source datasets, including Olist as a historical reference source, subject to source inspection and license review.
- Canonical data mapping, source provenance, AI-assisted text enrichment and deterministic synthetic operational data.
- PostgreSQL as the source of truth for structured application and business records.
- LangGraph Supervisor and specialist agents.
- Groq inference and Sentence Transformers embeddings.
- Qdrant semantic incident retrieval.
- Temporal durable investigation, approval and incident-learning workflows.
- React + TypeScript + Tailwind CSS dashboard.
- JWT authentication and exactly three static roles.
- Simulated corrective-action adapters and append-only audit events.
- LangSmith tracing, DeepEval evaluation and pytest testing.
- Docker Compose local deployment; uv Python dependency management.

### 3.2 Out of scope for initial release

- Live write access to a real commerce platform, ad platform, warehouse or customer-support system.
- Real refunds, payments, customer notifications or order fulfilment changes.
- Public self-registration.
- Dynamic role/permission administration and multi-tenant SaaS support.
- Microservices, Kubernetes, Kafka, Redis, Elasticsearch and a dedicated distributed analytics platform.
- Unrestricted agent SQL, autonomous approval or self-approval.
- Claims that synthetic records are real historical observations.
- Production-grade forecasting or causal inference without suitable validated data.

## 4. Users and authorization model

Exactly three static roles are supported:

| Role | Capabilities |
|---|---|
| `ADMIN` | Full application access; create/deactivate users; view business data; investigate; propose, approve and execute permitted simulated actions; manage application settings. |
| `OPS_MANAGER` | View business data; investigate; create action proposals; review and approve/reject proposals created by another eligible user; execute approved simulated actions. Cannot manage users or global settings. |
| `ANALYST` | View business data; run investigations; view authorized reports and incident history. Cannot create action proposals, approve/reject, execute actions or manage users. |

The backend enforces every permission. Frontend hiding/disabling controls is only a usability measure. There is no public registration endpoint. An initial ADMIN is provisioned through a documented controlled bootstrap process. ADMIN creates subsequent users.

Conversation records are private to their owner. Business records are shared within the single business workspace subject to role permissions. Investigation reports inherit conversation ownership unless explicitly created as a shared operational incident/report under the documented sharing policy. Sensitive audit and user-management data remain restricted.

## 5. Architecture principles and technology decisions

| Concern | Selected technology / decision | Responsibility |
|---|---|---|
| Frontend | React, TypeScript, Tailwind CSS | Business dashboard and user interaction |
| API/backend | FastAPI, Pydantic | Authentication, authorization, APIs and application use cases |
| Application persistence | PostgreSQL | Users, conversations, investigations, canonical business data, approvals, incidents and audit |
| ORM/migrations | SQLAlchemy 2.x, Alembic | Typed persistence and schema evolution |
| Python tooling | Python 3.13, uv | Runtime and reproducible dependencies |
| Agent graph | LangGraph | Agent state, routing, parallel specialist work, reflection and report composition |
| LLM inference | Groq API | Language reasoning and structured text generation where supported by the selected model |
| Embeddings | Sentence Transformers | Local embedding generation for incident retrieval |
| Vector store | Qdrant | Semantic vectors and retrieval metadata; not source of truth |
| Durable workflows | Temporal | Long-running investigation, human approval waits, retries and incident learning |
| Tracing | LangSmith | Agent/LLM/tool traces and debugging |
| LLM evaluation | DeepEval | Quality evaluation of generated answers and investigations |
| Software testing | pytest | Deterministic correctness, integration, security and workflow tests |
| Local infrastructure | Docker Compose | PostgreSQL, Qdrant, Temporal services, API, worker and frontend |

The application is a **modular monolith**, not a set of business microservices. The FastAPI application and Temporal worker are separate runtime processes because durable work should not block request handling. They share application modules and database contracts.

### 5.1 Clear separation of responsibilities

- **LangGraph** decides which agents/tools should investigate and how evidence is combined. It does not own durable business approval state.
- **Temporal** coordinates durable process state, retries, timers and human waiting. It does not perform agent reasoning inside workflow definitions.
- **Groq** provides LLM inference. It is not a database, a source of business facts or a calculator of authoritative KPIs.
- **Sentence Transformers** creates embeddings. It does not generate business conclusions.
- **Qdrant** finds semantically similar incidents. PostgreSQL supplies the authoritative incident and outcome records.
- **LangSmith** traces execution; it is not the business audit ledger.
- **DeepEval** assesses LLM output quality; it does not replace pytest or deterministic assertions.
- **pytest** verifies software and business invariants.

## 6. High-level architecture

```mermaid
flowchart TB
    USER[ADMIN / OPS_MANAGER / ANALYST] --> WEB[React + TypeScript + Tailwind]
    WEB --> API[FastAPI Modular Monolith]
    API --> AUTH[Authentication and RBAC]
    API --> APP[Application Services]
    APP --> PG[(PostgreSQL: application + canonical business data)]
    APP --> OUTBOX[Transactional Outbox]
    API --> TEMP[Temporal Server]
    OUTBOX --> WORKER[Temporal Worker]
    TEMP <--> WORKER
    WORKER --> LG[LangGraph Investigation Graph]
    LG --> SUP[Supervisor]
    SUP --> AGENTS[Sales / Inventory / Marketing / Support]
    AGENTS --> TOOLS[Typed Business Tools]
    TOOLS --> PG
    LG --> MEM[Memory Agent]
    MEM --> ST[Sentence Transformers]
    ST --> Q[(Qdrant)]
    MEM --> PG
    LG --> GROQ[Groq API]
    LG --> LS[LangSmith Tracing]
    WORKER --> PG
    WORKER --> Q
    API --> LS
    ING[Dataset Ingestion and Synthetic Generation] --> PG
    RAW[(Immutable Raw Dataset Files)] --> ING
    EVAL[DeepEval + pytest] --> LG
    EVAL --> PG
```

### 6.1 Presentation layer

The React application provides login, business overview, conversational investigations, investigation reports, domain dashboards, simulation controls, approval queues, incident history and ADMIN-only user management. It displays the selected data mode and source labels for all material findings. Investigation progress initially uses polling; push-based updates are not required for the first release.

### 6.2 API and application layer

FastAPI exposes versioned REST APIs. It authenticates users, checks role and resource permissions, validates requests, creates application records, starts Temporal workflows, exposes workflow status, and manages proposals, approvals and audit events. HTTP handlers remain thin; domain logic belongs in application/domain services.

### 6.3 Agent orchestration layer

LangGraph contains a Supervisor and Sales, Inventory, Marketing, Support, Memory and Reflection agents, with dedicated Root Cause Analysis and Action Planning graph nodes. The Supervisor plans the investigation. Independent specialists may run in parallel. The graph merges typed results, asks Reflection to check evidence quality and either requests a bounded additional investigation or passes validated evidence to Root Cause Analysis, Action Planning and report composition. Root Cause Analysis and Action Planning are sequential LangGraph nodes after evidence validation; they are not additional autonomous agents. These are graph nodes, not additional autonomous agents.

Agents cannot execute corrective actions. They can return recommendations or structured draft action candidates. Application services own proposal creation and permissions; Temporal owns durable approval/execution lifecycle.

### 6.4 Business data and tool layer

Agents call narrowly scoped business tools. Tools invoke application services/repositories and return typed data with source provenance, time range, currency and coverage metadata. Agents cannot issue arbitrary SQL or bypass domain validation.

## 7. Data acquisition and unified dataset strategy

### 7.1 Objective

The project requires richer operational coverage than any one public dataset can reliably provide. The design therefore uses multiple public datasets from different domains and produces one **canonical business data model**. It does not concatenate unrelated files or assume that matching column names imply matching entities.

The target domains are:

- Sales and commerce: orders, order items, products, sellers, customers, payments, reviews and fulfilment where available.
- Inventory: product stock, snapshots, movements, stock-outs and reorder levels where a trustworthy source exists; otherwise controlled simulation.
- Marketing: campaigns, spend, impressions, clicks, conversions and promotions where a trustworthy source exists; otherwise controlled simulation.
- Customer support: tickets, complaint categories, events, resolution and escalation records where a trustworthy source exists; otherwise AI-assisted text enrichment and controlled simulation.

Olist is retained as a Brazilian historical source for fields it actually contains. It is not treated as complete inventory, marketing or support operational history and is not relabelled as Indian company history.

### 7.2 Acquisition pipeline

```mermaid
flowchart TD
    A[Discover public datasets] --> B[Review license, attribution, privacy and schema]
    B --> C[Download and preserve immutable raw files]
    C --> D[Register source and ingestion version]
    D --> E[Stage: profile, clean, normalize, deduplicate]
    E --> F[Map source fields to canonical model]
    F --> G{Reliable entity relationship?}
    G -- Yes --> H[Map with documented key / matching evidence]
    G -- No --> I[Keep separate or create labelled synthetic bridge]
    H --> J[AI-assisted unstructured enrichment]
    I --> J
    J --> K[Deterministic synthetic structured data]
    K --> L[Data-quality and business-rule validation]
    L --> M{Validation passes?}
    M -- No --> N[Quarantine / report / correct mapping]
    N --> E
    M -- Yes --> O[Versioned curated canonical dataset]
    O --> P[PostgreSQL ingestion]
```

Stages and controls:

1. **Discovery and selection:** identify candidate datasets for each domain; inspect sample rows, schema, date coverage, geographic context, data dictionary, update cadence and source credibility.
2. **License and privacy review:** record source URL, publisher, license, attribution requirement, retrieval date and usage restrictions. Reject datasets whose rights are unclear or whose personal data is unnecessary or inappropriate.
3. **Raw layer:** preserve source files unchanged. Store source manifest, checksum, file name, version/retrieval timestamp and license metadata. Raw files are not directly edited by transformations.
4. **Staging:** profile row counts, nulls, duplicates, data types, date ranges, units, currencies, category values and key uniqueness. Normalize into typed staging records while retaining source IDs.
5. **Canonical mapping:** map compatible source fields to domain entities. Preserve source-specific identifiers in source-key/mapping tables. Do not join records solely because names or IDs look similar.
6. **AI-assisted enrichment:** Groq may draft realistic unstructured text such as support-ticket descriptions, complaint narratives and incident summaries. Generated text is labelled synthetic and linked to the generation prompt/template version and scenario. Human review is required for curated scenario narratives where factual correctness matters.
7. **Deterministic synthetic generation:** Python generates structured operational facts such as inventory balances/movements, campaign metrics, dates, prices and event relationships using explicit rules and deterministic seeds. LLMs do not invent authoritative numeric metrics or business calculations.
8. **Validation:** verify referential integrity, uniqueness, date ordering, non-negative quantities, currency consistency, stock arithmetic, metric formulas, allowed state transitions, scenario consistency and provenance completeness. Invalid records are quarantined and reported.
9. **Curated layer:** publish a versioned canonical dataset only after validation. Record source dataset versions, mapping version, generator version, seed/scenario and validation report.
10. **Database load:** load idempotently into PostgreSQL using ingestion batch IDs and stable source keys. Re-running a batch must not create duplicate business records.

### 7.3 Canonical mapping and relationship safety

Each canonical entity has an application UUID. A source mapping records `(source_dataset, source_entity_type, source_record_id) -> canonical_entity_id` when a defensible relationship exists. Matching may use a source primary key, documented foreign key, reliable composite key or reviewed deterministic mapping. Fuzzy name similarity alone is not sufficient for a consequential join.

When no reliable link exists, records remain separate. If a demonstration requires a relationship, create a clearly marked synthetic bridge with its own generation metadata and scenario identifier. Never modify source identifiers to force a join.

### 7.4 Provenance and versioning

Every imported, generated or derived record must carry sufficient lineage, either directly or through a shared provenance reference:

- `record_origin`: `HISTORICAL` or `SIMULATED`.
- `source_dataset_id` and `source_record_id` when applicable.
- `ingestion_batch_id` and source dataset version/checksum.
- `mapping_version` and transformation version.
- `scenario_id`, `simulation_run_id`, random seed and generator version for synthetic records.
- `created_at`/`observed_at` and source time semantics.

`COMBINED` is an **investigation mode**, not a record origin. It describes a report composed from evidence of different origins. Each finding/metric retains its own provenance.

### 7.5 Data modes and geographic/currency boundaries

| Mode | Meaning | Default use |
|---|---|---|
| `HISTORICAL` | Actual available public-source records only | Questions about the source's real historical period |
| `SIMULATED` | Controlled synthetic records for the fictional Indian business | Default for recent/current operational questions and action demonstrations |
| `COMBINED` | A report may compare compatible evidence from historical and simulated origins while labelling every source | Explicit cross-context analysis only when semantically valid |

The fictional operating business is Indian: currency INR and business timezone `Asia/Kolkata`. Olist remains Brazilian, retains BRL and original geography. Do not aggregate INR and BRL as if identical. Currency conversion is permitted only with an explicitly sourced, date-appropriate rate and displayed conversion assumptions; otherwise show separate currency metrics. Do not portray Olist customers/sellers/orders as the fictional Indian company's actual history.

Historical mode can answer only within the actual source date range. A historical dataset ending years earlier cannot answer what happened yesterday in the current date. If the requested date is outside coverage, the system must explain the limitation or offer simulated mode.

### 7.6 Minimal product-view evidence and channel reporting

To support the stated question about products viewed but not purchased during stock-outs, the canonical model includes a minimal `product_view_events` record with product reference, event timestamp, source/origin and simulation-run reference when simulated. The Inventory and Sales tools compare view timestamps with stock availability for the same product and period. This supports an observed overlap, not proof that stock-out caused a lost purchase. If reliable view or stock history is unavailable, the report states that the question cannot be established from available data.

Campaign performance includes a channel identifier/name when present in the selected source or generated simulation. The Marketing Agent compares campaign metrics by channel only when the underlying data supports it; otherwise it reports channel analysis as unavailable. No separate marketing attribution platform is required.

### 7.6 Simulation isolation

A simulation run has a unique ID, scenario version, deterministic seed, baseline and generated-event set. Simulated action effects are scoped to that run. Run A cannot silently mutate Run B or historical source records. Re-running the same scenario/version/seed against the same baseline should reproduce the same generated data. Each run can be reset or discarded according to its lifecycle; historical source data is immutable.

## 8. Business time, currencies and metric governance

- Store instants as timezone-aware UTC timestamps.
- Interpret user phrases such as “yesterday” using `Asia/Kolkata`, then convert inclusive/exclusive boundaries to UTC for queries.
- Preserve original source timestamp semantics; do not blindly reinterpret source timestamps as India time.
- Synthetic event generation uses the `Asia/Kolkata` business clock and persists UTC instants.
- Display timezone and reporting period in reports.
- Use `NUMERIC`/decimal arithmetic for monetary values; never binary floating point for currency.
- Every monetary metric carries currency code. Do not mix currencies without explicit conversion metadata.
- Metric definitions are centralized and versioned. Initial definitions: GMV is eligible order-item value excluding freight; order count is distinct eligible orders; AOV is GMV divided by eligible order count; cancellation rate is cancelled orders divided by total orders in the defined order cohort. Exact eligibility filters and dashboard formulas are detailed in LLD and must be verified against source fields.
- Inventory availability and campaign performance are computed from available validated fields; absent fields are reported unavailable, not inferred.
- For “sales dropped” investigations, default comparisons are the immediately preceding business day and the equivalent weekday in the prior week. The report states comparison windows and data coverage.

## 9. Investigation and reporting behavior

Mandatory scenarios:

1. **Business diagnosis:** “Why did sales drop yesterday?” Sales, Inventory, Marketing and Support investigate in parallel where relevant. The report contains period, data mode, revenue/order comparisons, domain findings, evidence, confidence/limitations, root-cause assessment and recommendations.
2. **Corrective action:** “Fix the problem.” The system converts an approved recommendation into a typed proposal, waits for a separate human approval, and executes only a registered simulated adapter.
3. **Historical learning:** “What did we do last time this happened?” Memory retrieves similar incidents from Qdrant, then PostgreSQL supplies full incident, action and measured-outcome details.

The executive report includes business health, sales/revenue and order trends, product/region performance where available, inventory risks, campaign/channel performance where available, customer-support signals, contributing factors, recommendations and evidence limitations. The report separates:

- **Observed fact:** directly supported by source/tool evidence.
- **Possible contributing factor:** plausible relationship requiring further evidence.
- **Supported root cause:** evidence meets the documented investigation standard; correlation alone is insufficient.
- **Unknown/insufficient evidence:** source coverage or quality does not support a conclusion.

Each material finding contains source references, origin, time period, currency/unit where relevant, calculation/query provenance, limitations and confidence semantics. Recommendations are not action executions.

## 10. Agent architecture

| Agent | Responsibility | Cannot do |
|---|---|---|
| Supervisor | Intent, plan, routing, aggregation and final report coordination | Bypass tools or authorize actions |
| Sales | Revenue, order volume, AOV, product/region trends | Invent missing data or define alternate KPI formulas |
| Inventory | Stock levels, stock movements, stock-outs, reorder analysis | Change stock directly |
| Marketing | Campaign spend and performance analysis | Pause or alter campaigns directly |
| Support | Tickets, complaints, refunds/returns signals, reviews and escalation patterns | Create live customer actions |
| Memory | Retrieve similar incidents and measured outcomes | Treat semantic similarity as proof |
| Reflection | Evidence coverage, contradictions, unsupported claims and retry decision | Override hard retry limits or authorization |

Root Cause Analysis and Action Planning are graph nodes, not additional autonomous agents. Root Cause Analysis correlates validated domain findings and labels facts, possible contributors, supported causes and unknowns. Action Planning converts supported findings into recommendations with rationale, expected impact and risks; it cannot approve or execute them.

Agents communicate through typed shared LangGraph state and structured Pydantic outputs. Independent specialists may run in parallel. Explicit reducers merge findings without lost updates. The graph permits an initial pass plus at most two additional investigation cycles. If evidence remains insufficient, it reports the gaps.

## 11. Memory architecture

- **Conversation history:** application-owned PostgreSQL `conversations` and `messages` tables.
- **Short-term graph state:** supported LangGraph PostgreSQL checkpoint integration, isolated from application-owned table namespace.
- **Structured long-term memory:** PostgreSQL incident, finding, action and outcome records.
- **Semantic memory:** Qdrant vectors for incident summaries/root-cause descriptions/lessons; Sentence Transformers generates vectors.

Initial embedding baseline: `sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, cosine similarity. Verify installed library/model compatibility and actual output dimension before creating the collection. Store model/version metadata. Qdrant is a retrieval index, not authoritative storage; retrieve full records from PostgreSQL after vector search. A Qdrant outage must not lose structured incident data.

Only measured outcomes become outcome-based learning. Expected benefits and unexecuted recommendations are not outcomes.

## 12. Temporal architecture

Three durable workflows:

- `BusinessInvestigationWorkflow`: validate request, run LangGraph through activities, persist findings/report and terminal status.
- `ActionApprovalWorkflow`: wait durably for approval/rejection, enforce expiry and version integrity, execute registered simulated adapter idempotently, persist result/audit.
- `IncidentLearningWorkflow`: prepare incident learning after actual outcomes exist, create embedding and upsert Qdrant metadata.

Workflow definitions remain deterministic. Database, Groq, Qdrant and other external operations run in Activities. Use bounded retries, explicit timeouts, non-retryable classifications for invalid input/authorization, and idempotency for side effects. Temporal's persistence is owned by Temporal and logically separated from application-owned tables, even if local deployment shares a PostgreSQL server.

A small transactional outbox ensures an application database commit that requires workflow notification is not lost if the API process crashes before notifying Temporal. Outbox delivery is at-least-once; consumers/workflow starts must be idempotent.

## 13. Corrective actions and human approval

Only these five action types are enabled initially:

| Action type | Simulated effect |
|---|---|
| `RESTOCK_PRODUCT` | Increase stock in the selected simulation run |
| `PAUSE_CAMPAIGN` | Pause a campaign in the selected simulation run |
| `UPDATE_REORDER_LEVEL` | Change a simulated product reorder threshold |
| `CREATE_SUPPORT_TICKET` | Create a new simulated support ticket |
| `APPLY_SIMULATED_DISCOUNT` | Apply a discount to eligible simulated products |

No live external adapters are enabled. Refunds and returns may appear as source business signals but are not corrective actions in this registry.

Safety controls: proposer cannot approve own proposal; eligible approver must be a different ADMIN or OPS_MANAGER; proposal must be pending and unexpired; approval binds to exact proposal version and canonical payload hash; payload edits create a new version and invalidate prior approval; executor rechecks authorization, target run and data origin; idempotency key prevents duplicate effects; every transition is audited. Rejection, expiry, cancellation or failed validation must never execute.

## 14. Security, privacy and audit

- JWT access tokens: 15-minute lifetime.
- Refresh tokens: 7-day lifetime, rotation and revocation; store token hashes/session identifiers, not raw refresh tokens.
- bcrypt password hashing; inactive users cannot authenticate.
- Keep access tokens in frontend memory; use Secure, HttpOnly, SameSite refresh cookie with CSRF protection appropriate to deployment.
- Secrets only in environment/secret configuration; `.env.example` contains placeholders only.
- HTTPS in deployed environments; strict CORS, request size/time limits and secure headers.
- Validate and authorize every API and tool operation server-side.
- Private conversations are owner-scoped; business workspace data is role-scoped.
- Minimize and redact personal data in logs/traces/evaluation datasets.
- Append-only application audit events for user management, approvals, execution, simulation changes and security-sensitive operations. Include actor, action, resource, timestamp, request/correlation ID and safe before/after metadata. Never log passwords, tokens, API keys or unnecessary customer details.

## 15. Observability, evaluation and testing

### 15.1 LangSmith

Trace graph execution, Supervisor decisions, agent invocations, LLM calls, tool names and safe arguments, graph transitions, reflection iterations, latency and failures. Correlate with conversation, investigation, Temporal workflow and request IDs. Redact secrets and sensitive personal data. LangSmith is not the audit system of record.

### 15.2 DeepEval

Start with 30–50 versioned evaluation scenarios across historical, simulated, combined, cross-domain, missing-data, contradictory-evidence and insufficient-evidence cases. Evaluate answer relevancy, faithfulness, contextual relevancy, business correctness, evidence grounding, investigation completeness and root-cause identification. Calibrate thresholds against manually reviewed results; do not rely on a single aggregate score.

### 15.3 pytest

Test deterministic calculations, ingestion repeatability, data provenance, canonical mapping, timezone boundaries, currency handling, RBAC, ownership, tool contracts, LangGraph routing/reducers/reflection limits, Temporal retries/approval expiry, action payload integrity/idempotency, audit behavior and end-to-end scenarios. Mock Groq for deterministic unit/integration tests; keep provider-backed evaluation separate.

## 16. Deployment view

```mermaid
flowchart TB
    B[Browser] --> FE[React frontend]
    FE --> API[FastAPI container]
    API --> DB[(PostgreSQL application database)]
    API --> OB[Outbox dispatcher]
    API --> TS[Temporal Server]
    OB --> TS
    TS <--> W[Temporal worker container]
    W --> DB
    W --> Q[(Qdrant)]
    W --> G[Groq API]
    W --> ST[Sentence Transformers runtime/model]
    API --> LS[LangSmith SaaS]
    W --> LS
    TDB[(Temporal persistence)] --- TS
```

Docker Compose provides the local development topology for PostgreSQL, Qdrant, Temporal server and its persistence dependency, FastAPI, Temporal worker and React frontend. Temporal persistence must be isolated from application schemas/tables and managed by Temporal. Production deployment details can evolve without changing domain boundaries.

## 17. Non-functional requirements

| Attribute | Requirement |
|---|---|
| Correctness | Business KPIs calculated deterministically from validated records |
| Grounding | Every material finding traceable to evidence and provenance |
| Safety | No action without distinct human approval and server-side validation |
| Durability | Temporal resumes long-running work and approval waits after worker restarts |
| Reproducibility | Versioned datasets, transformations, scenarios and seeds |
| Security | Static RBAC, owner-scoped conversations, secure tokens and audit |
| Maintainability | Modular monolith, typed contracts, migrations and small modules |
| Testability | pytest for deterministic behavior; DeepEval for LLM quality |
| Observability | Correlated traces and safe operational logs |
| Explainability | Report source, period, assumptions, limitations and uncertainty |
| Performance | Bound queries, pagination, tool timeouts and agent investigation cycles |
| Resilience | Bounded retries; graceful handling of provider/vector-store failures |

## 18. Failure handling and degraded behavior

- If Groq is unavailable, fail or retry according to bounded provider policy; never fabricate a completed report.
- If Qdrant is unavailable, continue investigations that do not require semantic memory and mark memory retrieval unavailable; PostgreSQL incident records remain intact.
- If a source dataset is missing or fails validation, quarantine that ingestion batch and do not publish it as curated.
- If business data coverage is missing, return a limitation instead of inventing values.
- If Temporal is unavailable, do not claim a durable workflow started; persist request state safely and return a retryable service error.
- If an outbox notification is delayed, dispatcher retries; deduplicate workflow starts.
- If an action adapter times out, query/reconcile by idempotency key before retrying. Never blindly repeat an uncertain side effect.
- If LangSmith is unavailable, core application behavior may continue if tracing is configured as non-blocking; local structured logs and application audit remain.
- If reflection reaches its retry limit, produce a qualified report with missing evidence.

## 19. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Public datasets have incompatible schemas or licenses | Source registry, license review, staging, explicit mapping and quarantine |
| False cross-dataset joins | Stable source keys, mapping evidence and synthetic bridge labels |
| Synthetic facts mistaken for historical facts | Record-level origin, report labels and mode filters |
| Geographic/currency mismatch | Preserve Olist BRL/Brazil context; India INR/IST context; no implicit aggregation |
| LLM hallucination | Narrow tools, typed outputs, evidence requirements, reflection and evaluations |
| Agent parallel state collisions | Explicit reducers and isolated output keys |
| Duplicate or stale actions | Proposal version/hash, idempotency key, revalidation and audit |
| Temporal/application state divergence | Transactional outbox and database as approval source of truth |
| Vector-store outage | PostgreSQL remains source of truth; memory retrieval degrades gracefully |
| Overengineering | Modular monolith, five simulated actions, polling and no unnecessary infrastructure |

## 20. Delivery phases and design gate

The LLD contains the detailed task-by-task roadmap. At a high level:

1. Design review and explicit approval.
2. Repository, tooling, Docker Compose and backend/frontend foundations.
3. PostgreSQL schema, authentication, static roles and audit.
4. Dataset discovery, license review, multi-source ingestion and canonical mapping.
5. Deterministic analytics and isolated synthetic simulation.
6. React dashboard and data-mode display.
7. LangGraph tools, Supervisor, specialists, parallel execution and reflection.
8. Sentence Transformers, Qdrant and incident memory.
9. Temporal durable investigations and transactional outbox.
10. Action proposals, four-eyes approvals and simulated execution.
11. LangSmith, DeepEval, pytest and end-to-end hardening.

**Design approval gate:** These documents are a design baseline for review. No application implementation code should be generated until the user explicitly approves both HLD and LLD. Dataset-specific schema mapping and provider/package compatibility are verified before the relevant implementation phase; they are not permission to invent data or APIs.

---

## 21. Traceability to the LLD

| HLD area | Detailed LLD section |
|---|---|
| Architecture and modules | Sections 2–5 |
| Frontend and role behavior | Sections 4–5, 14 |
| Data acquisition and provenance | Sections 6–8 |
| Database model and ER diagram | Section 6 |
| LangGraph and agent contracts | Sections 9–10 |
| Report and evidence contract | Section 11 |
| Temporal workflows and outbox | Section 12 |
| Action registry and approval safety | Section 13 |
| APIs and authorization | Sections 14–15 |
| Memory and Qdrant | Section 16 |
| Observability and testing | Sections 17–18 |
| Roadmap and acceptance criteria | Section 20 |


## Scope guardrail for version 3.0

This revision adds only the approved corrections needed by the original project brief: explicit regional and channel analysis contracts, minimal product-view/stock-availability evidence, Root Cause Analysis and Action Planning graph nodes, and simulated support-ticket creation. It does not add a full customer-funnel platform, A/B testing, supplier/procurement management, advanced forecasting, additional autonomous agents or new infrastructure. Where required source data is unavailable, the system reports the limitation rather than fabricating evidence.
