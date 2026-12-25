# FinAgent Delta architecture

[Offline diagram gallery](06-diagram-preview.html) · [API and data contracts](03-data-and-api-contracts.md) · [Evaluation and release](04-evaluation-and-release.md)

## System

![Next.js and FastAPI connected to official exchange sources, PostgreSQL, Clerk and a LangGraph worker](diagrams/system.png)

FastAPI serves the public company workspace and checks ownership of private runs and reports. Opening a company can refresh its official filings on demand. The same source adapters serve background intake and the investigation worker. The adapters constrain source URLs and validate issuer identity, period, accounting basis, scope and units before persisting eligible values. When an upstream check fails, the API can serve eligible cached evidence and show its age.

| Layer | Implementation |
|---|---|
| Web | Next.js, TypeScript, Recharts and Clerk |
| API and intake | FastAPI, SQLAlchemy, Alembic and HTTPX |
| Sources | Official NSE integrated financial results, shareholding and market archives, plus SEC EDGAR for Infosys |
| Storage | PostgreSQL for versioned filings, verified facts, full-text passage retrieval, historical closes and private run state |
| Investigations | LangGraph checkpoints, deterministic validation and arithmetic, optional Groq structured output and Jev support checks |
| Local staging | Docker Compose for PostgreSQL, one-shot migrations and seed, API, web, and the investigation worker |

[Diagram source](diagrams/system.dot)

## Evidence intake and verification

```mermaid
sequenceDiagram
    participant UI as Company workspace
    participant API as FastAPI
    participant DB as PostgreSQL
    participant NSE as Official NSE or SEC source
    UI->>API: Open a company and reporting period
    API->>DB: Read eligible cached evidence
    alt Refresh needed
        API->>NSE: Discover filings and request original exhibit
        NSE-->>API: Filing, reporting dates and publication metadata
        API->>API: Verify identity, period, basis, scope and units
        API->>DB: Store source bytes, hash and exact row locators
    end
    API-->>UI: Cited results or explicit coverage gaps
```

Evidence revisions combine source bytes, content hash and parser version. Checks use the source publication timestamp and the selected reporting scope. An exact period match is required before numerical comparisons. The public analysis pages use deterministic arithmetic from eligible sources.

## LangGraph investigation

![Private investigation from pinned evidence through verification, bounded retries, checkpoints and publication](diagrams/investigation.png)

A signed-in user can queue an investigation when they want a saved, cited report. The worker revalidates candidates against the pinned source, retries exact fact or note retrieval when appropriate, and stores verified findings and gaps. Groq can propose narrative claims and choose among eligible lookups. Jev is an optional support and relevance check. Durable PostgreSQL checkpoints use the run ID and support resuming an interrupted worker. The published report remains immutable.

[Diagram source](diagrams/investigation.dot)

## Financial analysis

![Statements and historical market inputs feeding ratios, peer multiples, DCF and portfolio risk](diagrams/financial-analysis.png)

Financials aligns statement scopes and reporting windows. Peer valuation combines trailing figures with dated NSE equity closes and reported share counts. The DCF scenario projects an operating-company cash-flow proxy and varies WACC and terminal growth. Risk aligns consecutive closes with the Nifty 50 price index, handles verified splits and bonuses, and applies editable weights to an illustrative two-stock portfolio. The workspace displays the calculation inputs and gaps for each feature.

[Diagram source](diagrams/financial-analysis.dot)

## Data model

![Core issuer, filing, evidence, market and private report records](diagrams/data-model.png)

The data diagram covers the core reporting and market caches. Private reports persist as JSON results on analysis runs. Each result stores pinned evidence revision IDs. Checkpoint tables are maintained by the LangGraph PostgreSQL saver.

[Diagram source](diagrams/data-model.dot)
