# FinAgent Delta data and API contracts

One comparison request identifies a primary issuer, a reporting period, and a mode. Historical mode chooses a baseline and a trend window. Peer mode selects one additional issuer for the same reporting dates. Every result row references immutable evidence.

## Comparison data model

```mermaid
erDiagram
    USER ||--o{ ANALYSIS_RUN : starts
    ISSUER ||--o{ FILING : submits
    FILING ||--o{ EVIDENCE_REVISION : versions
    EVIDENCE_REVISION ||--o{ FACT : contains
    EVIDENCE_REVISION ||--o{ PASSAGE : contains
    ANALYSIS_RUN ||--|{ RUN_SUBJECT : requests
    ISSUER ||--o{ RUN_SUBJECT : identifies
    ANALYSIS_RUN ||--o{ RUN_EVIDENCE : pins
    EVIDENCE_REVISION ||--o{ RUN_EVIDENCE : used_by
    ANALYSIS_RUN ||--o| REPORT : yields
    ANALYSIS_RUN ||--o{ AUDIT_EVENT : records
    REPORT ||--o{ FINDING : displays
    FINDING ||--o{ CITATION : cites
    REPORT ||--o{ FEEDBACK : receives
    USER ||--o{ FEEDBACK : submits
```

| Entity | Fields and constraints |
|---|---|
| Issuer | Stable internal ID, legal name, supported aliases and exchange symbols, provider CIK, and source adapter configuration. |
| Filing and evidence revision | Issuer, provider accession, form and exhibit, official URL, acceptance time, document hash, parser version and source check time. Preserve old revisions. |
| Fact and passage | Revision ID and source locator. A fact also stores canonical metric ID, original row label and value, currency and scale, normalized decimal, reporting dates, accounting basis, consolidation scope and definition. A passage stores approved text and section metadata. |
| Analysis run and subjects | Owner, mode, requested and resolved period, evidence cutoff, input hash, idempotency key, state, queue deadlines, attempts, workflow version and budget counters. Historical has one subject. Peer has two distinct subjects with primary and peer roles. |
| Run evidence | Run ID and pinned revision. Evidence outside this set cannot contribute to the current report. |
| Findings and citations | Row type, comparable values or gap reason, verification state, formula and input fact IDs, evidence locators, and display labels. Each citation points to exactly one fact or passage pinned to the run. |
| Audit event and feedback | Structured action type, outcome, safe reason, timestamp, target and model version when relevant. Feedback is bound to the owner and report, with an optional finding ID. |

## Comparison rules

| Rule | Behavior |
|---|---|
| Eligible observations | For core metrics use consolidated Ind AS reports. Match duration, currency, and metric definition. Determine quarter identity using actual period dates and table context. |
| Historical pairing | For year over year use the comparable fiscal quarter from the previous year. For quarter over quarter use the immediately preceding fiscal quarter. Prefer a compatible comparative explicitly presented in the current report, then an eligible earlier filing. Record if it was restated. Trend covers up to four consecutive quarters ending at the selected period, with explicit nulls for gaps. |
| Peer pairing | Match the actual start and end dates of both companies’ three-month periods. Compare revenue, owner-attributable profit, eligible growth and operating margin on matched definitions. Calculate growth against each issuer’s own prior-year baseline, which must also be compatible. Show basic EPS as per-share context. |
| Units and formulas | Normalize currency scale exactly. Retain original currency and source value. Money uses PostgreSQL numeric and Python Decimal. Use relative percentage change only with a positive baseline. Use percentage points for comparable margin or growth-rate spreads. Show a per-issuer value when the peer pair is ineligible and its own evidence is valid. |
| Exceptions | Use explicit reasons such as period mismatch, standalone scope, definition mismatch, missing baseline, source unavailable, or unresolved same-basis conflict. Reported INR and issuer-reported constant-currency growth can appear as separately labeled context, without a cross-basis delta. |

Use the run cutoff when selecting all source versions. Persist instants in UTC and display source-check time and cutoff in IST. Show both the target period and the period actually used for each observation. Never silently move a peer request to an earlier common quarter.

## HTTP contract

| Endpoint | Purpose |
|---|---|
| GET /v1/issuers?q= | List supported companies by name or alias. |
| GET /v1/issuers/{issuer_id}/quarters | Return indexed quarters and freshness. Starting an analysis also triggers intake if the cache needs refresh. |
| GET /v1/issuers/{issuer_id}/periods/{period_end}/historical?period_start=...&baseline=yoy | Current read-only historical comparison endpoint. Returns cited values, exact baseline dates, Decimal calculations, explicit gaps and a four-period trend. QoQ applies only to three-month periods. |
| GET /v1/issuers/{issuer_id}/periods/{period_end}/peer?period_start=...&peer_issuer_id=... | Current read-only peer endpoint. Returns distinct issuers, aligned evidence, individual YoY rates and eligible differences, including earlier common reporting windows and explicit missing-period reasons. |
| POST /v1/analysis-runs | Start a queued LangGraph investigation. Accept the Idempotency-Key header and return 202 with a run ID, status and progress. Request includes mode, primary_issuer_id, peer_issuer_id when applicable, period_end, period_start, baseline and optional question. |
| GET /v1/analysis-runs/{run_id} | Return status, progress, decision trace, and the verified report (findings, pinned revisions, source facts, cited excerpts or Jev-supported notes, explicit gaps) when ready. |
| GET /v1/analysis-runs | List the signed-in user’s queued, running and terminal investigations, with pagination. |
| GET /v1/reports | List the signed-in user’s completed or partial reports. |
| GET /v1/reports/{report_id} | Return report rows, trend or comparison results, summaries, and gap reasons. |
| GET /v1/reports/{report_id}/citations/{citation_id} | Return a pinned source locator, fact or bounded excerpt, and official URL. Citation IDs use fact-<id> or passage-<id>. |
| GET /v1/reports/{report_id}/trace | Return safe recorded actions, checks and outcomes. |
| GET /v1/reports/{report_id}/export.csv | Return verified result rows, citations, and gap reasons. Escape untrusted spreadsheet text. |
| POST /v1/reports/{report_id}/feedback | Record a report or finding correction for review. |

Historical request example:

```json
{
  "mode": "historical",
  "primary_issuer_id": "issuer_infosys",
  "period_end": "2026-09-30",
  "period_start": "2026-07-01",
  "baseline": "yoy"
}
```

Peer request example:

```json
{
  "mode": "peer",
  "primary_issuer_id": "issuer_infosys",
  "peer_issuer_id": "issuer_wipro",
  "period_end": "2026-09-30",
  "period_start": "2026-07-01"
}
```

The implemented investigation body uses `period_end` and `period_start` for exact reporting dates. Omit both for the latest eligible period. All analysis-run and report endpoints are private, using Clerk bearer session tokens and owner-scoped idempotency keys. Historical defaults to `yoy` and also accepts `qoq`. Monetary amounts and percentages serialize as decimal strings. Expose a stable application error code and request ID. Use 401 for unauthenticated access, 404 for missing or inaccessible private resources, 409 for conflicting idempotency replays, 422 for invalid mode parameters, and 429 for usage limits.

## Agent tools

| Tool | Contract |
|---|---|
| Search evidence | Bounded query and typed target, such as source type, issuer, date range and metric. The application supplies the authorized pinned revisions. |
| Validate and calculate | Candidate fact IDs and allowed comparison operation. Returns values, formula and source IDs or a typed rejection. |
| Check claim support | Candidate narrative and eligible citations. Returns publishable support or a reason to omit. If Jev is enabled, record the pinned judge version and decision. |

See the [product requirements](01-product-requirements.md), [architecture](02-architecture-and-diagrams.md), and [evaluation plan](04-evaluation-and-release.md).
