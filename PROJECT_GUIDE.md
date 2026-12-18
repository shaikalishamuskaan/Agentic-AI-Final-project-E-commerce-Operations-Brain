# AI E-commerce Operations Brain: Project Guide

This guide explains the project in plain language: what it does, how its layers fit together, how a question moves through the system, what data it uses, and what its limits are. It describes the implementation in this repository.

For architecture detail, see [HLD_v3.md](HLD_v3.md). For API contracts, table definitions, and the full ER model, see [LLD_v3.md](LLD_v3.md). For setup and a live walkthrough, see [README.md](README.md) and [docs/DEMO_RUNBOOK.md](docs/DEMO_RUNBOOK.md).

## 1. What the project does

The application is an operations assistant for a fictional online store. A user asks a business question, such as “Which products had the most paid sales?” The system finds relevant evidence in its data, calculates metrics with database queries, and returns a report with findings, sources, and limitations.

The system can also run controlled what-if simulations, prepare proposed actions, and recall saved incidents. A proposed action must be reviewed by another authorized person. Approved actions change only the selected simulation run. The application is a local prototype: it does not connect to a live store or make real changes to products, stock, campaigns, payments, or support systems.

## 2. Architecture in layers

Each layer has a clear responsibility. Together they form a modular application; the layers are not all separate services.

```mermaid
flowchart TB
    U[People: Admin, Ops Manager, Analyst]
    UI[Presentation layer: React and TypeScript]
    API[API and security layer: FastAPI, authentication, roles]
    APP[Application and workflow layer: conversations, investigations, simulations, actions, memory]
    DOMAIN[Domain and analytics layer: sales, inventory, marketing, payments, support, memory]
    DATA[Data layer: PostgreSQL, Qdrant, local CSV source]
    EXT[Optional services: Groq and LangSmith]

    U --> UI --> API --> APP --> DOMAIN --> DATA
    APP --> DATA
    DOMAIN -. model help for planning/reflection .-> EXT
```

| Layer | What it does | Main project parts |
|---|---|---|
| Presentation | Lets people sign in, ask questions, choose a data mode, review reports, manage simulations, and review actions. | React, TypeScript, Vite; `frontend/src/App.tsx` |
| API and security | Receives requests, checks their shape, verifies identity and permissions, and returns results. | FastAPI routes, JWT authentication, role and ownership checks; `backend/app/api`, `backend/app/auth` |
| Application and workflow | Coordinates conversations and durable work, saves state, starts investigations, and manages action approvals. | Conversation and dashboard services, PostgreSQL outbox, Temporal workflows and worker; `backend/app/conversations`, `backend/app/workflows` |
| Domain and analytics | Selects the relevant business areas and calculates evidence-backed metrics. | LangGraph supervisor, specialist agents, typed tools and SQL analytics; `backend/app/agents`, `backend/app/analytics` |
| Data and integrations | Stores authoritative records and indexes similar incidents. Loads the local source data. | PostgreSQL, Qdrant, NovaMart importer; optional Groq planning/reflection and LangSmith tracing |

### The agentic investigation inside the domain layer

```mermaid
flowchart TB
    REQUEST[Question + mode + date scope] --> SUP[Supervisor agent<br/>classifies intent and selects domains]
    SUP --> SALES[Sales agent]
    SUP --> STOCK[Inventory agent]
    SUP --> MKT[Marketing agent]
    SUP --> PAY[Payments agent]
    SUP --> SUPPORT[Customer Support agent]
    SUP --> MEM[Incident Memory agent]

    SALES --> TOOLS[Read-only domain tools<br/>deterministic analytics]
    STOCK --> TOOLS
    MKT --> TOOLS
    PAY --> TOOLS
    SUPPORT --> TOOLS
    TOOLS --> PG[(PostgreSQL)]
    MEM --> PG
    MEM <--> Q[(Qdrant similarity index)]
    TOOLS --> REFLECT[Reflection agent<br/>checks evidence and gaps]
    MEM --> REFLECT

    REFLECT -->|More evidence needed; at most 2 cycles| ROUTER[Follow-up router]
    ROUTER --> SALES
    ROUTER --> STOCK
    ROUTER --> MKT
    ROUTER --> PAY
    ROUTER --> SUPPORT
    ROUTER --> MEM
    REFLECT -->|Evidence review complete| RCA[Root-cause assessment<br/>when requested]
    RCA --> PLAN[Action Planning<br/>recommendations only]
    PLAN --> REPORT[Evidence-backed report]
```

The specialist nodes can run in parallel when the question needs multiple domains. Each uses scoped tools to return findings; those tools calculate business metrics from records. Reflection checks whether the findings cover the question, and can request a limited follow-up. Root-cause assessment and recommendations happen after evidence collection. The Action Planning node only recommends; it does not execute a store operation.

In this project, “agentic” means the supervisor can route to specialist graph nodes, gather their findings, reflect, and choose bounded follow-up work. It does **not** mean every specialist is a separate free-form language model. Most specialist work is deterministic Python and SQL. Groq is an optional aid for planning and reflection, not the authority for business metrics.

**Where things run:** The React frontend, FastAPI API, Temporal worker, PostgreSQL, Temporal Server, and Qdrant run as separate Compose services. The API and its application/domain modules are a modular backend. LangGraph runs as part of the worker's investigation activity. Temporal keeps longer workflows durable across retries and process restarts.

## 3. What happens when someone asks a question

```mermaid
sequenceDiagram
    actor Person
    participant UI as React Assistant
    participant API as FastAPI
    participant DB as PostgreSQL
    participant T as Temporal
    participant G as LangGraph
    participant A as Domain analytics/tools

    Person->>UI: Ask question, choose mode and dates
    UI->>API: Send authenticated request
    API->>DB: Save message, investigation and outbox event
    API-->>UI: Return investigation ID
    T->>DB: Pick up durable work
    T->>G: Run investigation
    G->>G: Plan relevant domains
    G->>A: Request scoped evidence
    A->>DB: Run deterministic, date- and mode-scoped queries
    DB-->>A: Return records and provenance
    A-->>G: Return typed findings and metrics
    G->>G: Check missing evidence and unsupported claims
    G-->>T: Return structured report
    T->>DB: Save report and completion status
    UI->>API: Poll status and fetch report
    API-->>UI: Return summary, findings, evidence and limits
```

In plain terms:

1. The user asks a question and chooses a mode and optional date range/run.
2. FastAPI checks access and saves the request in PostgreSQL. It saves an outbox event in the same transaction so the work is not lost if a service restarts.
3. The worker dispatches the event to Temporal. Temporal runs the investigation durably.
4. LangGraph plans which specialists are needed. Specialists use typed tools that query business tables; SQL, rather than the language model, calculates business metrics.
5. Reflection checks for missing evidence and unsupported claims. The system can request a small number of additional specialist checks.
6. The report is saved and shown in the Assistant with findings, evidence, source, date period, and limitations.

Groq may help classify a question or review evidence when configured. It is optional and is not the source of business numbers. LangSmith tracing is optional too.

## 4. Data modes

The Assistant offers three modes. The selected mode determines which records are eligible for an investigation.

| Mode | Plain-language meaning | When to use it |
|---|---|---|
| `HISTORICAL` | Query the stored NovaMart source records. The source is synthetic, even though the application labels these rows as historical source data. | Questions about the supplied dataset and dates it covers. |
| `SIMULATED` | Query generated events from one selected, completed simulation run. | Demonstrating a what-if scenario, such as generated stock pressure or simulated campaign events. |
| `COMBINED` | Query the source and one selected simulation run, keeping their evidence origins visible. | Comparing source context with a specific simulation run. Read the report's source labels and limitations carefully. |

Simulation and Combined modes require a completed run. Every request is scoped to its selected period and, where relevant, its run. “Combined” does not mean that unlike measurements are silently merged.

## 5. Dataset and ingestion

The selected source is **NovaMart v1**, a synthetic dataset describing one fictional store. It contains 22 CSV tables and about 1,030 rows, including products, categories, customers, orders, order items, payments, refunds, inventory, suppliers, purchase orders, campaigns, promotions, reviews, support tickets, and experiment definitions.

The source covers **September 2 through November 30, 2026**, uses **INR**, and uses the **Asia/Kolkata** timezone. It has no useful regional sales dimension. The archive does not state its original creator or license, so keep it local unless its rights are confirmed. It is not real EPAM or real store data.

The NovaMart importer is a command-line tool, not a public upload API. It checks the source manifest, file hashes, row counts, and relationships before writing typed rows into normalized PostgreSQL tables. Dataset version and ingestion batch identifiers preserve lineage. The import does not create a simulation run. See [data/README.md](data/README.md) for the local data policy and [README.md](README.md) for the import command.

### Key dataset groups

| Business area | Example records |
|---|---|
| Store catalog | Store, categories, products, customers, warehouses, suppliers |
| Orders and money | Orders, order items, payment attempts, refunds, promotion codes |
| Stock and supply | Inventory snapshot, inventory movements, purchase orders and items |
| Marketing | Campaigns, daily campaign metrics, promotions |
| Customer experience | Reviews, support tickets, ticket messages |
| Experiment setup | Experiments and variants; the data does not provide verified variant outcomes for causal evaluation |

## 6. ER model in simple words

ER means **entity relationship**. It shows the main kinds of records and how they connect. The database contains both business-source records and application records. The diagram below shows the most important relationships at a high level; the [LLD ER diagrams](LLD_v3.md#5-application-persistence-and-er-model) include the detailed fields and relationships.

```mermaid
erDiagram
    STORE ||--o{ PRODUCT : sells
    STORE ||--o{ CUSTOMER : has
    STORE ||--o{ ORDER : receives
    CATEGORY ||--o{ PRODUCT : groups
    CUSTOMER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    PRODUCT ||--o{ ORDER_ITEM : sold_as
    ORDER ||--o{ PAYMENT : has
    ORDER ||--o{ REFUND : may_have
    PRODUCT ||--o{ INVENTORY : stocked_as
    WAREHOUSE ||--o{ INVENTORY : holds
    INVENTORY ||--o{ INVENTORY_MOVEMENT : changes
    CAMPAIGN ||--o{ CAMPAIGN_METRIC : records
    CAMPAIGN o|--o{ PROMOTION : may_support
    CUSTOMER ||--o{ REVIEW : writes
    PRODUCT ||--o{ REVIEW : receives
    CUSTOMER ||--o{ SUPPORT_TICKET : opens
    SUPPORT_TICKET ||--o{ TICKET_MESSAGE : contains

    USER ||--o{ CONVERSATION : owns
    CONVERSATION ||--o{ MESSAGE : contains
    INVESTIGATION ||--o| REPORT : produces
    INVESTIGATION ||--o{ AGENT_RUN : records
    SCENARIO ||--o{ SIMULATION_RUN : starts
    SIMULATION_RUN ||--o{ SIMULATION_EVENT : contains
    SIMULATION_RUN ||--o{ ACTION_PROPOSAL : scopes
    ACTION_PROPOSAL ||--o{ ACTION_APPROVAL : receives
    INCIDENT ||--o{ INCIDENT_OUTCOME : measures
```

There are three important record families:

- **Business source:** normalized `novamart_*` tables hold the imported store dataset.
- **Application and workflow:** users, conversations, investigations, reports, agent runs, audit records, and outbox events hold how the app is used and how work progresses.
- **Simulation and learning:** scenarios, runs, events, action proposals/approvals, incidents, and measured outcomes hold what-if activity and operational learning.

PostgreSQL is the source of truth. Qdrant holds a searchable vector index for finding similar incidents; incident facts and outcomes are still read from PostgreSQL. Temporal keeps its own workflow service state. It is not part of the application's PostgreSQL ER diagram.

## 7. Investigation specialists and reports

The supervisor can route work to these domains:

- **Sales:** sales, order counts, products, categories, trends, and refunds.
- **Inventory:** stock and supply signals; some generated run events in simulation mode.
- **Marketing:** campaign and promotion measurements.
- **Payments:** payment outcomes and failure reasons.
- **Support:** tickets, reviews, and customer experience.
- **Memory:** similar saved incidents and their recorded outcomes.

Not every question has supporting data in every mode. A report can say that evidence is missing. Root-cause results are cautious: correlation or matching dates do not prove causation. Recommendations explain the evidence and risks, but a recommendation does not execute an action.

## 8. Simulations, actions, and human approval

An operator creates a scenario and starts a run. A seeded generator produces run-scoped events. Repeating the same scenario with the same seed is intended to make the generated result reproducible. Simulation events do not alter imported NovaMart source rows.

Action types currently supported by the simulated action registry are restock product, pause campaign, update reorder level, create support ticket, and apply simulated discount. The flow is:

1. An authorized operator drafts and submits a typed proposal for one simulation run.
2. A different authorized user approves or rejects that proposal.
3. Temporal executes only an approved, valid, unexpired proposal.
4. The simulated result and audit trail are recorded and shown in the app.

The approval step is a human checkpoint. The action effect is simulation-only; no live platform is called.

## 9. Incident memory

An authorized operator can save an investigation and follow-up note as an incident. New incidents start with an outcome of **not measured**. If an outcome is later measured, an operator can record the value, measurement time, and evidence. PostgreSQL stores the incident and outcome. Qdrant helps find semantically similar incidents, and the application rechecks retrieved details against PostgreSQL and access rules.

Memory can show what was recorded in a similar case. It cannot claim that a past action worked when no measured outcome exists, or that a similar case has the same cause.

## 10. User roles and main pages

| Role | Typical access |
|---|---|
| `ADMIN` | All pages, including user management; broader operational access. |
| `OPS_MANAGER` | Overview, Assistant, simulations, action approvals, and incident memory. |
| `ANALYST` | Overview and Assistant. Operational pages are restricted. |

The frontend pages are **Overview**, **Assistant**, **Simulations**, **Action approvals**, **Incident memory**, and **Team access**. FastAPI enforces authorization; hiding a page in the UI is not the security control.

## 11. Main technical choices

| Technology | Purpose |
|---|---|
| React, TypeScript, Vite | Browser application |
| FastAPI and Pydantic | HTTP API and validated request/report shapes |
| SQLAlchemy and Alembic | PostgreSQL models and schema migrations |
| PostgreSQL | Authoritative structured data and application records |
| LangGraph | Bounded coordination of the investigation specialists |
| Temporal | Durable investigations and approval/execution workflows |
| Qdrant and sentence embeddings | Similar-incident search index |
| Groq | Optional model-assisted planning/reflection |
| LangSmith | Optional workflow tracing |
| Docker Compose | Local multi-service environment |

## 12. Important limits to explain in a demo

- The store data is synthetic and covers only September–November 2026. It is not live business data.
- “Historical” means imported source records in this implementation; it does not mean verified real-world history.
- The inventory source is a snapshot, not a daily stock history.
- The data has no regional sales field, observed customer clickstream, verified lost demand, or reliable causal experiment results.
- Campaign attribution and events occurring at the same time do not prove that marketing caused sales.
- Simulated funnel activity and sales/payment outcomes are generated model outputs, not observed transactions.
- Recommendations are advisory. Action proposals are approval-gated and simulated only.
- The archive's license and original creator are not stated; do not redistribute it without confirming rights.

## 13. Suggested manual walkthrough

1. Sign in and show **Overview**, including the displayed data coverage, currency, and limitations.
2. In **Assistant**, select Historical and ask a question about an explicit date range inside the dataset coverage.
3. Show the report's domain evidence, metrics, source, and limitations. Expand **Agent workflow details** to show the Supervisor, selected specialist agents, Reflection, root-cause assessment, and Action Planning. Use a cross-domain question to show how the system handles uncertainty.
4. Create a scenario in **Simulations**, then ask a run-scoped question in Simulation only mode.
5. Save an investigation as an incident and show its unmeasured status in **Incident memory**.
6. Submit a supported action for the selected run, then sign in as a different authorized user to approve it. Show the simulated result and audit state.

Avoid presenting “yesterday” as a source-data fact when that date is outside the archive coverage. Choose explicit dates shown in Overview, and explain that any simulation output is generated for demonstration.
