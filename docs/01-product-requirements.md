# FinAgent Delta product requirements

**Status** Final v1 scope for implementation  
**Updated** 10 December 2026

FinAgent Delta is an Indian equities earnings workspace. Enter a company name and the app fetches its official disclosures automatically. See where revenue, profit and margins moved, compare them with past quarters or a peer, and open the source behind any result.

## Revised company coverage

Following the initial Infosys/Wipro pilot, the user expanded the release universe to the official Nifty 500 constituents. Search covers the current constituent snapshot, with automatic public NSE integrated financial filing intake on demand and SEC EDGAR retained for Infosys. Companies can have different taxonomies, sources, and periods; financial results must preserve their actual scope, accounting basis and metric definitions. For example, bank total income and insurance premium income require separate metric identities. The comparison and source-verification acceptance criteria below still apply, with peer comparisons limited to compatible definitions and durations. Missing or unsupported source evidence is displayed explicitly.

## User and objective

The first user is a research associate, finance student, or investor following Indian IT services companies. They currently locate results across disclosures, align reporting periods, and manually check whether the figures are comparable. FinAgent Delta gives them a repeatable first pass with an audit trail.

## First release scope

| Area | Decision |
|---|---|
| Companies | Infosys and Wipro. Search by company name or exchange symbol against a supported-company catalog. Both publish consolidated Ind AS results in official Form 6-K exhibits. [Infosys exhibit](https://www.sec.gov/Archives/edgar/data/1067491/000106749126000042/exv99w03.htm) · [Wipro exhibit](https://www.sec.gov/Archives/edgar/data/1123799/000119312526426839/d118455dex991.htm) |
| Sources | Automatically discover and download issuer-filed exhibits through the free public SEC EDGAR APIs and archives. The underlying financial disclosures are for Indian companies. Source access requires no paid feed. Hosting and optional hosted models are separate costs. [SEC public APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) |
| Historical comparison | Default to the latest verified quarter and year-over-year comparison. Offer quarter-over-quarter when the immediately preceding comparable quarter is available and chart up to four consecutive quarters, with gaps shown explicitly. |
| Peer comparison | Add one supported peer. Align the peer with the primary company's selected quarter. Offer earlier common periods when available. Show a missing peer quarter explicitly and keep the selected period unchanged until the user selects another. |
| Core metrics | Revenue from operations, profit attributable to owners, basic EPS on a matching earnings basis, and operating margin where a supported definition is available. Peer rows compare levels and eligible year-over-year growth or margin changes. Present peer EPS as per-share context. |
| Output | Company overview, Historical and Peer tabs, material changes and exceptions, source drawer, decision trace, saved analysis, and CSV export. |
| Later releases | More issuers, annual comparisons, portfolio and watchlists, market prices, news, chats, and formatted PDF exports. TCS is a candidate when a dependable automatic source is verified. |

## Screen behavior

1. **Company search.** Type a name and confirm the match. The app loads the latest verified quarter, shows the actual reporting dates and freshness, and puts the overview cards above the comparison tabs.
2. **Historical tab.** Show a quarterly chart and a table. Toggle between the year-ago quarter and previous quarter. The cards and table have sources. Missing points break the trend line and carry a reason.
3. **Peer tab.** Choose one peer. Show both companies in a single side-by-side table with the shared quarter above it. Each cell opens its own source. Incompatible figures may appear as individually labeled context with no calculated spread.
4. **What changed.** Rank usable changes under a visible product policy. Show evidence-supported management commentary and a separate list of mismatches, unresolved conflicts, and missing figures.
5. **Evidence and history.** Selecting a figure opens its original table or passage, reporting basis, and formula when applicable. The run history shows which source was searched again and why. Saved views and their CSVs use the original pinned evidence.

## Acceptance criteria

| ID | Feature | Acceptance |
|---|---|---|
| FR-01 | Search and automatic intake | Searching either supported company can reach official quarterly evidence without uploads. Show loading and cached or unavailable messages with the check time. A non-results filing cannot replace a valid quarter. |
| FR-02 | Historical analysis | Year-over-year and quarter-over-quarter calculations use the correct distinct baselines. Charts show up to four periods and preserve visible gaps. |
| FR-03 | Peer analysis | Compare two distinct issuers on the same actual three-month date range and valid metric basis. When one issuer lacks a match, show its gap. |
| FR-04 | Verified calculations | Each displayed amount resolves to an official fact. Each calculated number exposes the formula, input evidence, and comparison basis. |
| FR-05 | Agentic follow-up | Missing or conflicting evidence can trigger a targeted second lookup. The trace shows the rejected candidate, the reason, and the resulting retrieval or stop. |
| FR-06 | Material changes and warnings | Initial thresholds are 5% absolute year-over-year relative movement for revenue and owner-attributable profit and 1 percentage point for operating margin. Show sign changes separately. A definition mismatch is labeled separately from conflicting values on the same basis. |
| FR-07 | Save and export | A signed-in user can reopen their own comparison and download a CSV with the figures, citations, and gap reasons. |

## Demonstration

Search Infosys for the quarter ended 30 September 2026. In Historical, show consolidated revenue from operations moving from ₹44,490 crore a year earlier to ₹49,244 crore, up ₹4,754 crore or 10.69%. Reject the ₹97,454 crore half-year figure. In Peer, add Wipro for the same quarter, show the two independently cited consolidated results, then open the trace of the search that recovered or rejected a candidate. [Infosys official results](https://www.sec.gov/Archives/edgar/data/1067491/000106749126000042/exv99w03.htm) · [Wipro official results](https://www.sec.gov/Archives/edgar/data/1123799/000119312526426839/d118455dex991.htm)

## Changes from the original India-first plan

| Earlier FinAgent | Final FinAgent Delta |
|---|---|
| Select a manually curated filing bundle. | Start from a company name and fetch official disclosures automatically. |
| Infosys and TCS were the proposed pilot issuers. | Infosys and Wipro share the verified free automatic source path. |
| Produce a cited brief for a company and quarter. | Open a company workspace with a historical trend and a separate, aligned peer comparison. |
| Explain results from retrieved evidence. | Add deterministic comparison rules, material-change detection, explicit rejection reasons, and a bounded agent that chooses the next lookup. |
| Evaluate citation quality and numerical accuracy. | Add source discovery, historical alignment, peer compatibility, retrieval recovery, and missing-data coverage to the release checks. |

See the [architecture and diagrams](02-architecture-and-diagrams.md), [data and API contracts](03-data-and-api-contracts.md), [evaluation and release plan](04-evaluation-and-release.md), and [implementation plan](05-implementation-plan.md).
