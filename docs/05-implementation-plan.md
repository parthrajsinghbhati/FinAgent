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
