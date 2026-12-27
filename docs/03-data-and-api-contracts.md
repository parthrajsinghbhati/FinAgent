# FinAgent Delta data and API contracts

## U.S. data contracts

The public workspace maps exchange-listed tickers to SEC CIKs. It uses Company Facts and Submissions to pick USD observations from a single accession per fiscal period. Quarterly income facts use the quarter, balance sheets use period-end instants, and cash flows match the filing’s fiscal year-to-date operating cash-flow period. Standard observations without a matching tag, accession, or currency are left blank.

The daily market snapshot is partitioned by the ticker’s first character. Each file identifies its Dolt revision and license, stores a shared array of trading dates, and maps each ticker to aligned split-adjusted closing prices. A null price means the stock had no observation on that date. Price return excludes cash dividends, and stock/SPY beta pairs identical dated intervals.

## Legacy investigation data contracts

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


## V2 financial statement and ratio contract

`GET /v1/issuers/{issuer_id}/periods/{period_end}/fundamentals?period_start=...` returns income, balance sheet and cash flow statement summaries, selected reporting scope and basis, and calculated indicators from immutable official filing documents. A peer calls the same endpoint with the same selected reporting dates.

Each statement line carries its metric, normalized decimal value, original label and value, currency, basis, scope, reporting start/end (null start for a point-in-time balance), revision ID, content hash, official URL and source locator. Each ratio carries a label, category, decimal value or explicit gap, scale, formula, measurement period and input statement lines. Cash flow may use a published half-year or annual window ending on the selected date. Returns and turnover use corresponding opening and closing balances where available. Company coverage has no implied missing-value substitution.

## V2 comparable valuation contract

`GET /v1/issuers/{issuer_id}/periods/{period_end}/valuation?period_start=...&peer_issuer_id=...&price_date=...` returns a primary subject and an optional peer. The optional `price_date` sets the latest session to consider. The response includes the actual `price_date`, archive URL, latest eligible research date and publication cutoff. The service uses one NSE session for both companies. Eligible closes are at least 30 calendar days old and use the unadjusted final NSE EQ series, matched by symbol and ordinary-share ISIN. Source records include the closing archive hash, original decimal and CSV row locator. Historical prices can be reused for valuation snapshots; return analysis requires a corporate-action treatment.

A subject includes the share count's reporting date and rows with an exact decimal string or a gap, scale, formula and input evidence. Market capitalization uses the dated close and latest eligible filed share count. Trailing values use an exact fiscal year, four matching quarterly periods, or the preceding fiscal year plus current year-to-date minus comparable year-to-date. The calculator suppresses unusable multiples when required inputs are missing or denominators are nonpositive. Enterprise value and operating EBITDA follow the proxy formulas in the response. Relative valuation requires the same industry classification, accounting basis and reporting scope. For operating companies, up to four methodology-specific implied prices are available when supported. Bank, NBFC and insurer filings use eligible equity multiples, with gaps for generic operating multiples. Bank book equity uses the sum of reported capital and reserves and surplus.

## V2 intrinsic valuation contract

`GET /v1/issuers/{issuer_id}/periods/{period_end}/dcf` accepts `period_start`, `price_date`, an optional `peer_issuer_id` and the query assumptions `risk_free`, `beta`, `equity_premium`, `cost_of_debt`, `tax_rate`, `forecast_growth` and `terminal_growth`. All rate inputs use percentage points. Beta is dimensionless. The optional price date follows the same eligibility and fallback rules as comparable valuation.

The cash base uses consolidated or standalone NSE statements compatible with the selected period. It combines reported operating cash flow and after-tax cash interest included in operating cash flow, then deducts net capital expenditure and reported financing lease payments. Missing required lines produce a gap. The model uses market capitalization and reported borrowings for WACC weights and uses reported cash, borrowings and minority interest in the equity bridge. It calculates five annual projections, terminal value, and a 3-by-3 sensitivity table using one percentage point on each side of base WACC and terminal growth. Nonpositive discount rates and rates at or below terminal growth are unavailable. Per-share estimates are floored at zero when modeled residual equity is negative.

The response echoes assumptions, selected pricing and financial dates, historical evidence, CAPM and WACC, the optional scenario and a deterministic assessment. The assessment links its inputs through the same cited evidence rows. It can discuss peer P/E when industry, basis and scope agree. Beta and rate defaults are illustrative assumptions. Measured market risk is a separate contract.

## V2 risk and portfolio contract

`GET /v1/issuers/{issuer_id}/risk` accepts optional `end`, `days` (45 or 90 calendar days), `peer_issuer_id`, `weight` (primary weight from 0 to 100 percent), and `rate` (annual effective risk-free assumption in percentage points). The latest allowed date is the same as valuation. The response reports requested and actual window bounds, the count of daily returns, aligned metrics, a path indexed to 100, optional pair correlation, corporate actions and source evidence. Fixture mode returns a coverage gap.

Returns use consecutive official equity closes and the Nifty 50 price index. The first observation sets the base. Verified split and bonus factors adjust subsequent price relatives. Cash dividends are excluded and unresolved actions truncate the usable window. With a peer, metrics use the common sequence. A minimum of 20 daily observations is required. Each archive input carries a source URL, CSV row locator and SHA-256 hash.

Period return compounds simple daily returns. Annualized volatility uses daily sample standard deviation and 252 trading days. Beta uses sample covariance divided by the benchmark's sample variance. Sharpe uses the same annualization and converts the annual risk-free assumption to an effective daily rate. Maximum drawdown measures the worst decline from a previous peak of the compounded series. The portfolio uses constant weights with daily rebalancing and excludes fees, taxes and trading costs. Undefined statistics are null.

Planned extensions include multi-peer summary statistics and additional verified market-history coverage.
