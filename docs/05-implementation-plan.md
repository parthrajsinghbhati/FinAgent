# FinAgent Delta implementation plan

Start with an official filing and a verifiable historical comparison, then add the second issuer and the agent’s recovery loop. The first release includes both Historical and Peer views.

## Revised coverage milestone

After the initial Infosys pilot, synchronize the searchable company universe from the official Nifty 500 constituent list. Use NSE integrated financial XBRL filings to retrieve individual issuers on demand and preserve the validated SEC path for Infosys. Validate identity, reporting duration, scope and units before publishing results. Sector-specific financial definitions must remain distinguishable when implementing historical and peer comparisons.

## Build order and exit conditions

| Milestone | Build | Exit evidence |
|---|---|---|
| 1. Official source intake | Set up the issuer catalog, EDGAR adapter, cache, database revisions and table parser. Index one Infosys results exhibit automatically. | Type Infosys, resolve the issuer and obtain the eligible results exhibit without an upload. A newer unrelated filing cannot take its place. |
| 2. Historical comparison | Add canonical metrics, quarter alignment, Decimal calculations, source drawer and up to four trend points. | The September 2026 Infosys reference yields the correct year-over-year result. Quarter-over-quarter uses a different cited baseline, and missing points appear as gaps. |
| 3. Peer comparison | Enable Wipro on the same intake path. Add period validation, normalized side-by-side views, and clear partial states. | Compare Infosys with Wipro for the same three-month range. Demonstrate an unavailable peer quarter without shifting dates. |
| 4. Agentic investigation | Add LangGraph, filtered retrieval, typed tools, targeted retry, support verification and trace. | Show a first retrieval returning a wrong-period candidate, a targeted second lookup, and either a verified recovery or an explicit gap. |
| 5. Reliability and release | Add private history, CSV exports, account checks, worker recovery, monitoring and a staging environment. Freeze and measure the locked benchmark. | Both scenarios work from a clean setup and staging passes the release gates. Show the measured improvement, if any, over the fixed baseline. |

## Engineering sequence

1. Bootstrap the Next.js web app, FastAPI service, Python worker, PostgreSQL migrations and local fixture mode in a single repository.
2. Make both issuer adapters use the same public source interfaces. Add request quotas, cache expiry, accession and exhibit resolution, provenance, and validated parsing.
3. Define the fact, citation and result contracts. Write comparison rules as deterministic functions and verify them before connecting any language model.
4. Build the company workspace with Historical and Peer tabs. Keep source and timing labels visible. Poll asynchronous runs and render all error and gap states.
5. Wrap typed searches and validators in a LangGraph agent with durable checkpoints and bounded reruns. Compare a version with Jev to one without it before choosing the pilot default.
6. Add audit events, saved reports, feedback, CSV export, and operating checks. Use the evaluation set to choose final model and search defaults.

## Portfolio demo

Search Infosys and let FinAgent Delta retrieve its official results. Open the Historical view and verify the year-over-year revenue calculation against the source table. Add Wipro in Peer and inspect both evidence links. Trigger a controlled case where retrieval finds a six-month result first and show the agent’s targeted follow-up in the trace. End with the benchmark comparison and a case that correctly returned a gap.

## Decisions deferred past ideation

Select the generation model and whether Jev ships after benchmark runs. Confirm the cache freshness threshold and concurrency limit through staging measurements. Keep broader company coverage, uploads, formatted PDFs, and a live watchlist outside the first release.

Use the [final PRD](01-product-requirements.md) for scope, the [architecture](02-architecture-and-diagrams.md) for workflow, the [API contracts](03-data-and-api-contracts.md) for implementation, and the [evaluation plan](04-evaluation-and-release.md) for release decisions.


## V2 implementation tasks

| Task | Status | Work | Exit evidence |
|---|---|---|---|
| 1. Financial statements and ratios | Pilot verified | Extend official statement extraction, financial ratios and financial health workspace. | Infosys and Wipro statement lines and period-compatible indicators resolve to original filing locations; missing inputs become gaps. |
| 2. Market data and comparable valuation | Catalog-wide on-demand workflow, representative live checks | Historical NSE closes, reconciled filed share counts, sector-aware multiples and single-peer implied values. | Validate additional issuers and market sessions, add listed-trust metrics, multiple eligible peers, peer medians and dispersion, and review market-data permissions before public release. |
| 3. Intrinsic valuation and research assessment | Operating-company pilot verified | Cited trailing cash flow, editable CAPM/WACC and forecast assumptions, five-year DCF and sensitivity. Conditional assessment covers cash generation, relative valuation when eligible, and sensitivity. | Validate additional issuers and periods. Review the linked Risk workspace and add dedicated sector valuation models when supported. |
| 4. Risk and portfolio analysis | Reference pair verified | 45- and 90-day historical risk against the Nifty 50, cited closing series, corporate-action treatment and two-stock portfolio simulation. | Extend validation across more issuer pairs and trading windows. Review additional corporate-action cases during release evaluation. |
| 5. Release evaluation | Public fixture staging and broader local live sample verified | Hosted sign-in, saved reports and queue processing, fixture smoke checks, adaptive benchmark, paired synthetic verifier evaluation, locked-source checks, and repeatable live validation across multiple sectors. | Independently reviewed locked benchmark, measured provider cost, production authentication and permission to serve live market data. |

Task 1 currently exposes three statement summaries and 21 indicators. Live September 2026 evidence supports 18 Infosys and 20 Wipro calculations; unavailable inputs are labeled.

Coverage targets the Nifty 500. Validate additional peer sets and sector-specific definitions as part of the coverage expansion. Independent locked evaluation, licensed public market data and public release checks remain separate release gates. Complete and verify each task before expanding its coverage.
