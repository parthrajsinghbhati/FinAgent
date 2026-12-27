# FinAgent Delta product requirements

**Status** V2 product requirements, with V1 features implemented

**Updated** 23 December 2026

## U.S. stock workspace

The public home page supports U.S.-listed company search by ticker and name. Opening a company automatically loads available USD financial figures and ratios from SEC 10-K and 10-Q filings. Each period links to its filing and identifies fiscal year-to-date cash flows where applicable.

Users can compare annual results for two issuers, see an automatically populated DCF with editable rates when the latest annual filing supports the model, and view historical price risk from automatically fetched data. Risk displays annualized volatility, maximum drawdown, price return, and beta against SPY when coverage is sufficient. The app shows data gaps and the dates of the market series.

## Legacy India research requirements

The following requirements describe the India workspace and its saved LangGraph investigations.

FinAgent Delta is an Indian equities earnings workspace. Enter a company name and the app fetches its official disclosures automatically. See where revenue, profit and margins moved, compare them with past quarters or a peer, and open the source behind any result.

## Investment research expansion

FinAgent provides a cited research assessment of listed Indian equities that combines financial health, valuation, cash generation and market risk. It presents evidence-backed strengths, weaknesses, relative valuation and uncertainties. Any valuation conclusion is conditional on the displayed assumptions and data coverage. The user makes the investment decision.

Company search, on-demand official filing intake, financial analysis and comparable valuation cover the Nifty 500 catalog. Each company shows what its verified filings and dated market inputs support. Preserve sector-specific statement and ratio definitions and show gaps for unsupported inputs or formulas.

| Area | Requirement |
|---|---|
| Financial statements | Retrieve consolidated income statements, balance sheets and cash flow summaries from official disclosures. Preserve actual reporting windows, point-in-time balances, currency, scope and source locations. |
| Fundamentals | Liquidity, leverage, profitability, efficiency and cash conversion with period-aligned calculations, peer context and visible input citations. Allow unavailable indicators when required inputs are missing. |
| Comparable company valuation | Date-aligned share prices, share counts, market capitalization, P/E, P/B, P/S, EV/Revenue and EV/EBITDA when supported. Select comparable industry peers and show ranges and dispersion; avoid negative or nonmeaningful denominators. |
| Intrinsic valuation | Scenario-based cash flow forecasts, CAPM and WACC, DCF and sensitivity ranges with explicit assumptions and source-backed historical inputs. Require a sustainable terminal growth assumption below the discount rate. |
| Risk and portfolio | Historical returns, volatility, beta, drawdown, Sharpe ratio, correlation and an illustrative two-stock portfolio analysis with aligned market data. |
| Research assessment | Summarize financial health, valuation and risk, include positive and negative evidence and state what remains uncertain. Show missing or conflicting data and preserve cited inputs. |

### V2 acceptance criteria

| ID | Feature | Acceptance |
|---|---|---|
| FR-08 | Statements | Each available statement line opens its source, exact period and table or XBRL locator. Cash flow durations and instant balance sheet dates remain explicit. |
| FR-09 | Financial ratios | Calculations reproduce from the cited inputs, use consistent measurement windows, reject inappropriate denominators, and show missing-data gaps. |
| FR-10 | Comparable valuation | Use a dated price snapshot and compatible earnings, balance-sheet and cash-flow measures; independently cite each peer. |
| FR-11 | Intrinsic valuation | Provide a reproducible base scenario and sensitivity ranges with explicit dates, forecast variables and discount-rate assumptions. |
| FR-12 | Risk and portfolio | Returns and benchmark series use aligned dates and disclose price/total-return treatment and corporate actions. Portfolio output is scenario-based. |
| FR-13 | Research assessment | Distinguish reported evidence, calculated metrics and assumptions. Describe the case for and against the investment with uncertainties. |
| FR-14 | Data rights and release | Market data access must comply with its provider terms; any public stock-specific research functionality requires appropriate regulatory review. |

Methodology references include [CFA financial analysis](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/financial-analysis-techniques), [market-based valuation](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/market-based-valuation-price-enterprise-value-multiples), [DCF valuation](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/lectures/approach.html), and [portfolio risk and return](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/portfolio-risk-return-part-1).

## Revised company coverage

Following the initial Infosys/Wipro pilot, the user expanded the release universe to the official Nifty 500 constituents. Search covers the current constituent snapshot, with automatic public NSE integrated financial filing intake on demand and SEC EDGAR retained for Infosys. Companies can have different taxonomies, sources, and periods; financial results must preserve their actual scope, accounting basis and metric definitions. For example, bank total income and insurance premium income require separate metric identities. The comparison and source-verification acceptance criteria below still apply, with peer comparisons limited to compatible definitions and durations. Missing or unsupported source evidence is displayed explicitly.

## User and objective

The first user is a research associate, finance student, or investor following Indian IT services companies. They currently locate results across disclosures, align reporting periods, and manually check whether the figures are comparable. FinAgent Delta gives them a repeatable first pass with an audit trail.

## Existing release scope

| Area | Decision |
|---|---|
| Companies | Nifty 500 catalog, with Infosys and Wipro as reference companies for comparable consolidated Ind AS analysis. [Infosys exhibit](https://www.sec.gov/Archives/edgar/data/1067491/000106749126000044/exv99w06.htm) · [Wipro NSE result](https://nsearchives.nseindia.in/corporate/ixbrl/INTEGRATED_FILING_INDAS_201410_15102026160931_iXBRL_WEB.html) |
| Sources | Automatically discover NSE integrated financial XBRL disclosures and official SEC EDGAR exhibits for Infosys. Preserve the filing source and dates. Market-price data has separate source permissions. [NSE data policy](https://betanseapi.nseindia.com/static/market-data/nse-data-policy) · [SEC public APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) |
| Historical comparison | Default to the latest verified quarter and year-over-year comparison. Offer quarter-over-quarter when the immediately preceding comparable quarter is available and chart up to four consecutive quarters, with gaps shown explicitly. |
| Peer comparison | Add one supported peer. Align the peer with the primary company's selected quarter. Offer earlier common periods when available. Show a missing peer quarter explicitly and keep the selected period unchanged until the user selects another. |
| Core metrics | Revenue from operations, profit attributable to owners, basic EPS on a matching earnings basis, and operating margin where a supported definition is available. Peer rows compare levels and eligible year-over-year growth or margin changes. Present peer EPS as per-share context. |
| Output | Company overview, Historical and Peer tabs, material changes and exceptions, source drawer, decision trace, saved analysis, and CSV export. |
| Established V1 scope boundary | The V2 requirements above extend financial statements, market data and portfolio analysis. Watchlists, news, chats, formatted PDF exports and wider sector validation remain later scope. |

## Screen behavior

1. **Company search.** Type a name and confirm the match. The app loads the latest verified quarter, shows the actual reporting dates and freshness, and puts the overview cards above the comparison tabs.
2. **Historical tab.** Show a quarterly chart and a table. Toggle between the year-ago quarter and previous quarter. The cards and table have sources. Missing points break the trend line and carry a reason.
3. **Peer tab.** Choose one peer. Show both companies in a single side-by-side table with the shared quarter above it. Each cell opens its own source. Incompatible figures may appear as individually labeled context with no calculated spread.
4. **What changed.** Rank usable changes under a visible product policy. Show evidence-supported management commentary and a separate list of mismatches, unresolved conflicts, and missing figures.
5. **Financials and valuation.** View consolidated statement summaries and cited ratios, compare a selected peer, and inspect dated multiples, scenario valuations and risk as those capabilities become available.
6. **Evidence and history.** Selecting a figure opens its original table or passage, reporting basis, and formula when applicable. The run history shows which source was searched again and why. Saved views and their CSVs use the original pinned evidence.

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
