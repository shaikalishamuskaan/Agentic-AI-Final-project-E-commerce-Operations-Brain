# Mentor walkthrough: AI E-commerce Operations Brain

This is a local prototype that demonstrates how an evidence-first operations assistant can investigate a fictional online store. NovaMart v1 is generated sample data for one store. It is not real EPAM data. Its archive does not provide a license or generator attribution, so keep it local and non-commercial while those terms are checked.

## Explain the design in one minute

A business user asks a question in the React app. FastAPI authenticates and saves it. Temporal manages the durable work. LangGraph plans a bounded investigation and calls specialists. Those specialists read normalized PostgreSQL data using deterministic queries; the language model does not calculate business metrics. A reflection step checks what is missing and prevents an unsupported cause from being stated. The API returns a structured report that the UI renders in simple language.

If the user wants to change something, the system creates a typed proposal scoped to a simulation run. A different authorized person must approve it. Temporal executes an idempotent simulated effect and records an audit trail. Historical NovaMart tables remain read-only. Incident memory stores the report summary and outcomes in PostgreSQL and uses Qdrant to find similar cases later.

```mermaid
flowchart LR
  U[React app] --> API[FastAPI and RS256 auth]
  API --> DB[(PostgreSQL: NovaMart and app records)]
  API --> O[Transactional outbox]
  O --> T[Temporal]
  T --> G[LangGraph supervisor]
  G --> S[Sales specialist]
  G --> I[Inventory specialist]
  G --> M[Marketing and promotions specialist]
  G --> P[Payments specialist]
  G --> C[Customer support specialist]
  G --> R[Memory and reflection]
  S --> F[Evidence report]
  I --> F
  M --> F
  P --> F
  C --> F
  R --> F
  F --> U
  U -->|action proposal| H[Second person approval]
  H --> T
  T --> X[Simulation-only effect]
  R <--> Q[(Qdrant similarity index)]
  G -. optional sanitized traces .-> L[LangSmith]
```

## A practical live demonstration

1. Start Compose and verify `/health/ready` using `docs/OPERATIONS_RUNBOOK.md`. Sign in at `http://localhost:5173`.
2. Open **Overview**. Point out INR, Asia/Kolkata, the covered dates, net sales after refunds, and the displayed limitations.
3. In **Assistant**, ask: “Which payment failure reasons were recorded from 5 November through 12 November 2026?” Show the payment specialist, attempts, failure reasons, evidence provenance and the note that reasons do not prove one root cause.
4. Ask: “How did the Mega Electronics Campaign perform from 17 October through 15 November?” Show campaign-level ROAS and the warning that attribution does not prove ads caused sales.
5. Open **Simulations** and create the starter scenario. Explain that it links to a product, warehouse and campaign from the NovaMart catalog, but generated activity is isolated in a new run.
6. Open **Action approvals**. Submit a restock or campaign pause against that run. Demonstrate that the submitter cannot approve it. Sign in as another authorized user, approve the exact proposal, then show its simulation event and audit status.
7. Open **Incident memory**. Explain that an unmeasured outcome is clearly marked as unmeasured. Ask “What did we do last time this happened?” to show how similar incidents can inform the next investigation without proving that the prior action worked.

Use Swagger at `http://localhost:8000/docs` if an endpoint needs a closer look. Do not show passwords, access tokens, private keys, LangSmith keys, customer email addresses or full raw support messages.

## What the five supplied scenarios demonstrate

The deterministic scenario evaluation runs all five date windows against the normalized NovaMart tables:

| Scenario | Evidence shown | Necessary qualification |
|---|---|---|
| Supplier delays and stock pressure | Latest inventory snapshot and late purchase-order counts | Inventory is not a daily history and the data does not estimate lost demand. |
| Campaign performance | Campaign spend, conversions, attributed revenue and ROAS | Attribution is not causal proof. |
| Product quality signals | Product-linked ratings and tickets; defective refund totals | Mixed-order refunds cannot be assigned to a product. |
| Payment stability | Payment method, failure reasons, retries and failure rate | A failure reason does not establish a single operational root cause. |
| Promotion activity | Paid orders and sales associated with promotion codes | Associated sales do not prove incremental promotion uplift. |

The evaluation asserts the required domain evidence, NovaMart provenance, known limitations and `UNKNOWN` causal classification. It does not use the ground-truth cause as runtime input.

## How to answer technical questions

- **How does the assistant avoid inventing numbers?** SQL-backed analytics calculate measurements. Findings cite the dataset version, ingestion batch, period, currency and metric version. Missing coverage is reported as missing.
- **Why both LangGraph and Temporal?** LangGraph coordinates the specialists and reflection for one investigation. Temporal records and retries longer-running work across process restarts. A transactional outbox connects the API database commit to Temporal.
- **What is the approval checkpoint?** Actions use a typed schema and target exactly one completed simulation run. A second authorized person approves; the executor rechecks proposal version, hash, ownership, expiry and idempotency.
- **What does memory learn?** It saves structured incidents, linked evidence and measured or unmeasured outcomes. Qdrant retrieves similar records; it does not train the model or prove that a past decision caused success.
- **What should not be claimed?** This three-month synthetic dataset cannot answer what happened yesterday in a real business, give multi-year or regional rankings, estimate profit or quantify lost demand. There are no live commerce integrations.

## Verification status

The local full backend suite passed: 68 tests. The frontend production build passed. The five scenario evaluation passed. Action approval, workflow/outbox, simulation isolation, memory ownership and normalized ingestion have focused tests. The current graph code also returned an evidence-backed NovaMart campaign finding when run directly against live PostgreSQL.

The running API and Temporal containers are older than the NovaMart changes. A live API request completed but returned no historical campaign source, so it does not verify the updated Temporal path. Rebuilding the API and worker was blocked by Docker Hub DNS resolution. Do not present the updated live Temporal deployment as verified until the images rebuild and a NovaMart investigation completes through Temporal.
