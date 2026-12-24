# FinAgent Delta architecture and diagrams

Both comparison views share one evidence pipeline. An on-demand worker retrieves official filings and pins their versions. Calculations and compatibility checks are deterministic. LangGraph handles the investigation when a figure or explanation is missing, mismatched, or weakly supported.

[Offline diagram preview](06-diagram-preview.html)

## System architecture

```mermaid
flowchart LR
    R[Researcher] --> UI[Next.js company workspace]
    UI --> API[FastAPI and account checks]
    API --> DB[(PostgreSQL evidence and run state)]
    API --> X[CSV export]
    W[Background worker] <--> DB
    W --> I[Official filing adapter]
    I --> S[NSE XBRL and SEC EDGAR]
    W --> G[LangGraph investigation]
    G --> F[Fact matching and decimal calculations]
    G --> T[Evidence search]
    T <--> DB
    G --> L[Model and optional Jev judge]
    G --> DB
```

| Layer | Proposed stack and responsibilities |
|---|---|
| Web and API | Next.js, TypeScript, FastAPI, Pydantic and OIDC. Search, comparisons, evidence drawer, polling, account access and CSV export. |
| Storage | PostgreSQL, SQLAlchemy and Alembic. Evidence versions, validated facts, audit events, checkpoints and asynchronous jobs. Start with filtered full-text retrieval. Add pgvector only if evaluation supports it. |
| Data intake | Python worker and a configuration-based issuer adapter. Discover, cache, parse and validate official filing exhibits. |
| Agent | One LangGraph workflow with typed tools. A structured-output model selects targeted evidence lookups. Jev is evaluated for relevance and claim support before enabling it in the pilot. |
| Deployment | Containerized web, API and one background worker initially. Deploy with managed PostgreSQL, migrations, structured logs, and GitHub Actions. |

## Automatic disclosure ingestion

```mermaid
sequenceDiagram
    participant W as Worker
    participant D as Catalog and cache
    participant S as Official NSE / SEC sources
    participant P as Parser and validator

    W->>D: Get allowed source identity per issuer
    alt Fresh verified evidence covers requested periods
        D-->>W: Return cached revisions
    else Refresh needed
        W->>S: Read submissions and eligible filing indexes
        W->>S: Fetch bounded set of candidate exhibits
        S-->>W: Return issuer filings and publication metadata
        W->>P: Identify quarterly Ind AS results and normalize facts
        alt Valid evidence
            P-->>W: Return facts and source locations
            W->>D: Publish immutable revisions atomically
        else Refresh failed or candidate is unusable
            D-->>W: Return eligible cache with warnings or a gap
        end
    end
    W->>D: Pin current and comparison period revisions
```

Resolve exchange aliases to a catalog issuer and verify its ISIN or SEC CIK. Discover official NSE integrated financial results or check SEC Form 6-K and 6-K/A exhibits for Infosys. Require matching company identity, quarter, consolidated Ind AS basis and INR for core facts. Select by verified reporting period. Use acceptance timestamps for the availability cutoff and amendments, and reject later evidence when replaying a run. Keep content hashes, parser versions, and exact table locators. A historical run pins the same immutable versions throughout its lifetime.

Use cache-first refresh, a conservative shared request budget of two requests per second, declared User-Agent, and bounded backoff. Allowlist official endpoints and validate redirects. If live refresh fails, show the cached vintage per issuer. When no eligible source exists, return an explicit failure or partial comparison. [SEC public API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [SEC fair access](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

## Historical and peer comparison sequence

```mermaid
sequenceDiagram
    actor R as Researcher
    participant U as Company workspace
    participant A as API
    participant W as Worker
    participant G as LangGraph
    participant D as Evidence store

    R->>U: Select company and comparison mode
    U->>A: Submit analysis request
    A-->>U: Return run ID
    W->>D: Refresh or reuse official evidence
    alt Historical mode
        W->>G: Target quarter, baseline and trend periods
    else Peer mode
        W->>G: Two issuers and one date range
    end
    G->>D: Retrieve pinned candidate facts
    opt Evidence needs a targeted retry
        G->>D: Search exact issuer, period and section
    end
    G-->>W: Return verified results, gaps and trace
    W->>D: Commit report and terminal status
    U->>A: Read results and citations
    R->>U: Open evidence or export CSV
```

Switching comparison mode or period starts a separately identifiable run. Both modes reuse eligible source revisions. Historical results compare one company over time. Peer results align the two companies before calculations and retain a gap if the second company cannot supply that exact quarter.

## LangGraph agent activity

```mermaid
flowchart TD
    S[Load comparison goal and pinned sources] --> R[Retrieve candidate facts and passages]
    R --> V{Code checks evidence and compatibility}
    V -->|Valid match| C[Calculate verified values and changes]
    V -->|Missing or rejected| D{Is there an eligible lookup left}
    D -->|Yes| P[Model selects a targeted evidence search]
    P --> R
    D -->|No| X[Record the missing evidence or mismatch]
    C --> N[Look up relevant management commentary]
    N --> J[Verify citation and claim support]
    J -->|Supported| A[Assemble result and trace]
    J -->|Weak and lookup remains| P
    J -->|Unresolved| X
    X --> A
    A --> E[Save complete or partial report]
```

| Node or concern | Implementation |
|---|---|
| State | Comparison goal, selected issuers and periods, pinned revision IDs, candidates and rejection reasons, unresolved lookups, tool budget, result rows, and short audit events. |
| Initial retrieval | Deterministically search the eligible fact catalog and retrieve relevant passages from the pinned corpus. |
| Follow-up decision | Give the model the failed check and permitted evidence targets. It can request an exact-period table, another eligible exhibit, or a relevant note, or stop. Revalidate every tool request and avoid repeated searches. |
| Deterministic checks | Tool code enforces issuer, period, scope, currency and definition. It performs all arithmetic. The model and judge cannot override a failed gate. |
| Narrative verification | Keep supported explanations with attribution and source locators. Jev can classify support if it clears the evaluation gate. A fallible judge alone cannot authorize a number. |
| Stop and recovery | At most two targeted follow-ups per run. On budget exhaustion or source failure return verified metrics with explicit gaps. Save the observable steps and outcomes. |

Use the run ID as the durable graph thread key and keep tool side effects idempotent. Checkpoints retain the pinned evidence, search counters and current node after a worker restart. [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence) · [Jev model documentation](https://docs.typesafe.ai/models)

## Run state

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Fetching
    Queued --> Failed: Queue deadline reached
    Fetching --> Comparing: Minimum evidence pinned
    Fetching --> Failed: No usable primary evidence
    Comparing --> Complete: Required findings verified
    Comparing --> Partial: Usable findings with explicit gaps
    Comparing --> Failed: No usable result
    Fetching --> Queued: Bounded retry
    Comparing --> Queued: Resume same evidence and budget
    Complete --> [*]
    Partial --> [*]
    Failed --> [*]
```

Claim a job atomically. State, attempt counters and lease or fencing data guard concurrent retries. Save one immutable result per run and write the report and its terminal state together. An owner can open either complete or partial results and export verified fields and gap reasons. A failed run exposes a safe error and a retry action.

See the [product requirements](01-product-requirements.md), [data and API contracts](03-data-and-api-contracts.md), [evaluation and release](04-evaluation-and-release.md), and [implementation plan](05-implementation-plan.md).


## V2 financial research architecture

```mermaid
flowchart LR
    D[(Immutable NSE and SEC filings)] --> S[Statement extraction and validation]
    S --> F[Period-aligned Decimal ratios]
    M[Permitted closing prices and corporate actions] --> V[Comparable multiples and market risk]
    F --> V
    F --> C[DCF scenarios and sensitivity]
    M --> C
    F --> A[Evidence-backed research assessment]
    V --> A
    C --> A
    A --> R[Workspace and cited report]
```

The statement analysis feature reads the existing raw document revisions and validates their hashes prior to extraction. Statement periods are represented separately from point-in-time balances, so the established quarterly comparison contracts are unaffected. Each derived ratio includes its formula, source values, exact periods and original filing locators. The valuation calculator reads historical NSE closing prices from final daily ZIP archives preserved in PostgreSQL with their content hashes. It matches the EQ row by ticker and ISIN, then combines it with an aggregate shareholding XBRL revision and trailing statement periods published by the session cutoff. Its formulas and citation assembly are deterministic. The statement layer retains the selected taxonomy and reporting scope and loads historical inputs within that format. Bank, NBFC and insurer filings use their own applicable valuation measures. Risk calculators can reuse these dated observations once adjusted price and return coverage is available. Scenario assumptions are recorded alongside reported evidence. Groq proposes qualitative explanations and Jev can judge their support after the calculator has established the values.


DCF reuses the dated market snapshot, reporting cutoff and verified statement revisions. It calculates a trailing cash-flow proxy, five-year projection and sensitivity grid with decimal arithmetic. The assessment uses checked values and scope-compatible peer comparisons. The analyst controls the assumed discount-rate inputs and the forecast. No model call is needed for the calculation or assessment.


The Risk view reads the final equity archives already shared with valuation and a separate cached index archive per date. It uses one sequence of complete exchange sessions across both securities and the Nifty 50. Explicit archive misses in both sources identify closed sessions. An unverified archive, absent security close, or unresolved corporate action ends the contiguous window. Each session retains the original close, archive and row locator. A deterministic engine calculates the risk statistics and the daily-rebalanced portfolio.
