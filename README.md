# FinAgent Delta

FinAgent Delta is a U.S. stock research workspace. Search by company name or ticker, open cited SEC financial statements, compare companies, run an editable cash-flow valuation, and see historical stock risk.

[Open the hosted FinAgent workspace](https://fin-agent-kappa.vercel.app/)

| Workspace | What it shows |
|---|---|
| Financials | Selected USD income, balance-sheet, and cash-flow figures from 10-K and 10-Q filings, with sourced ratios |
| Peer comparison | Annual figures and ratios for two issuers with comparable fiscal year ends |
| DCF | An automatically populated five-year equity cash-flow scenario for eligible issuers, with editable assumptions and a sensitivity table |
| Risk | Automatically fetched daily closes, split-adjusted price returns, volatility, drawdown, and beta against SPY |
| Legacy research | Existing India filings, LangGraph investigations, and private saved reports |

U.S. search uses a snapshot of the [SEC exchange catalog](https://www.sec.gov/files/company_tickers_exchange.json). Selecting a company fetches its public [SEC Company Facts and Submissions data](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) on the server. The details depend on the issuer’s filing coverage and standardized USD facts. The DCF uses the latest annual operating cash flow less capital spending as a proxy for equity cash flow, with editable scenario rates. It needs positive starting cash flow and excludes financial-sector issuers.

Risk uses the public [post-no-preference/stocks dataset on DoltHub](https://www.dolthub.com/repositories/post-no-preference/stocks), published under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). FinAgent adjusts prices for splits and shares the resulting market data and risk calculations under the same license. A scheduled GitHub Actions workflow downloads the source dataset and publishes a rolling one-year feed as release assets. The Risk view automatically fetches the relevant assets. Historical price returns exclude dividends. Beta uses matched daily return intervals with SPY and is unavailable when the histories are insufficient.

[Legacy India research](https://fin-agent-kappa.vercel.app/india) retains the existing LangGraph, RAG, and Jev investigation workflow. [Its open annual statements](https://fin-agent-kappa.vercel.app/india/annual) use the [PhdSatyam annual-report dataset](https://github.com/PhdSatyam/Phddata) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Legacy India evaluation results

| Check | Result |
|---|---|
| Search catalog | 500 Nifty 500 constituents loaded from the official index list |
| Live coverage | 21 issuers sampled for financial statements and valuation, across several industries |
| Adaptive retrieval | 28 of 28 expected findings in the development fixture, compared with 10 of 28 using one pass |
| Release checks | 57 backend tests and six fixture staging views exercised |

See the [evaluation results and release gates](docs/04-evaluation-and-release.md) for the evidence behind these counts and what still needs review.

## Architecture

[![System diagram showing the Next.js workspace, FastAPI, official sources, PostgreSQL and the LangGraph worker](docs/diagrams/system.png)](docs/diagrams/system.png)

See the [full architecture](docs/02-architecture-and-diagrams.md) for the evidence workflow, financial analysis and data-model diagrams.

## Hosted release

Vercel serves the Next.js frontend. Render runs FastAPI and the queue worker in the same free web service. Neon stores evidence, private reports and LangGraph checkpoints. Vercel and Render build from `main`, and Render redeploys when backend files change.

The U.S. data workspace runs on Vercel. Set `SEC_USER_AGENT` there to override the project’s existing SEC contact. The existing Render and Neon services handle saved reports and legacy investigations.

The Docker startup command is `python -m finagent.hosted`. It applies migrations, seeds fixtures or initializes an empty live catalog, then starts the API and worker. `python -m finagent.hosted_fixture` remains compatible with the existing deployment. Use `/ready` to check the data mode and the worker queue. The free service can sleep after inactivity, so the first request may be slower.

The public deployment uses `DATA_MODE=fixture`. Use `DATA_MODE=live` against a separate database for authorized live-data testing. Set `SEC_USER_AGENT` to an application name and contact email for SEC requests. After the initial catalog sync, `python -m finagent.worker --sync-catalog` can refresh the snapshot. See the [release checks and public data-use gates](docs/04-evaluation-and-release.md).

## Development setup

Prerequisites: Docker Desktop (with Compose), or Node.js 22 and Python 3.13 with uv for local development.

### Start the stack

```bash
cp .env.example .env
docker compose up --build
```

- Web: http://localhost:3000
- API documentation: http://localhost:8000/docs
- Database readiness: http://localhost:8000/ready
- PostgreSQL: localhost:5432 (development credentials in .env)

Compose runs the migration and intake initialization before starting the API and the investigation worker. The fixture worker seeds cited Infosys and Wipro revenue reference cases idempotently. Fixture quarters are labeled in the workspace.

The default `DATA_MODE=fixture` requires no external credentials. For live intake, create a root `.env` and set `DATA_MODE=live` and `SEC_USER_AGENT=FinAgent Delta your-contact@example.com`. EDGAR provides its public submissions API without an API key. The contact email is sent only to the SEC in the request User-Agent.

Opening a Nifty 500 constituent fetches its official NSE integrated financial filing index and original XBRL, with up to five eligible reporting periods. The parser validates issuer symbol, ISIN, INR unit, actual period dates and reporting scope, with separate metric definitions for banks and insurers. It preserves the source document and SHA-256 hash alongside each fact. Consolidated data takes priority and standalone or non-quarterly reports remain explicitly labeled. Infosys also retains its validated SEC EDGAR retrieval path. Operating margin appears as unavailable until an eligible definition is supported.

A successful refresh is reused for 12 hours. If an upstream check fails, previously indexed results remain available with a warning and retries are cached for five minutes. Run `uv run python -m finagent.worker` from the backend directory to prewarm the live cache.

### Local development

Recommended for day-to-day development: run only PostgreSQL in Docker. Start the database:

```bash
docker compose up -d db
cd backend
uv sync --locked
uv run alembic upgrade head
uv run python -m finagent.worker
uv run uvicorn finagent.main:app --reload
```

If you already have native PostgreSQL 17 with pgvector installed, you can skip Docker entirely. Create a development database and role, ensure the role can enable the vector extension, and set DATABASE_URL to its connection URL before running the backend commands.

In a separate backend terminal, start the durable investigation worker. It polls queued runs, and resumes interrupted ones from PostgreSQL checkpoints.

```bash
cd backend
uv run python -m finagent.worker --investigations
```

In another terminal:

```bash
cd web
npm ci
npm run dev
```

Run checks:

```bash
cd backend
uv run pytest

cd ../web
npm run typecheck
npm run build
```

## Company search

The catalog is synchronized from the [official Nifty 500 constituent CSV](https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv). Search accepts names, symbols and known historical aliases. Suggestions use a 250 ms debounce and cancel stale requests. Each company points to its NSE security identity and industry. Live intake runs when a company is opened, so the exchange is never queried for all constituents in response to a search. The company opens on Financials, which shows the indexed income statement, balance sheet and cash-flow statement. Peer and DCF calculations load independently, and the Ask FinAgent panel attaches statement citations to questions about the balance sheet or cash flow when eligible rows are available.

From the backend directory, refresh the catalog or prefetch a company:

```bash
uv run python -m finagent.worker --sync-catalog
uv run python -m finagent.worker --issuer TCS
```

The NSE integrated filing endpoint is the public website's data interface and may change or be temporarily unavailable. When its latest filing cannot be validated, cached verified data or an explicit unavailable state is shown. The current parser supports Ind AS, NBFC, banking, life and general insurance, non-Ind AS, and REIT/InvIT formats.

## Stack

| Layer | Technologies |
|---|---|
| Web | Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui configuration, Recharts, Clerk |
| API / worker | Python 3.13, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Database | PostgreSQL 17, pgvector extension, PostgreSQL full-text retrieval |
| Agent | LangGraph, LangChain, Groq with GPT-OSS 20B as initial model, Python Decimal |
| Intake | Official NSE archives, SEC EDGAR, HTTPX, BeautifulSoup |
| Development | Docker Compose, uv, npm, Pytest, GitHub Actions |

Clerk accounts scope investigation runs, saved reports and exports. The agent uses PostgreSQL full-text retrieval, deterministic calculations, optional Groq generation and Jev verification. Bootstrap and fixture evaluations require no model calls.

## Product and engineering documents

- [Final PRD](docs/01-product-requirements.md)
- [Architecture and diagrams](docs/02-architecture-and-diagrams.md)
- [API and data contracts](docs/03-data-and-api-contracts.md)
- [Evaluation and release](docs/04-evaluation-and-release.md)
- [Implementation milestones](docs/05-implementation-plan.md)
- [Offline diagrams](docs/06-diagram-preview.html)
- [Benchmark review packet](docs/07-benchmark-review.md)

## Historical analysis

Select an issuer and reporting period, then switch between year-over-year and quarter-over-quarter comparisons. Historical calculations use Decimal, exact reporting windows, matching scope, accounting basis, currency, units and metric definitions. Half-year and annual filings support same-duration YoY comparisons. Relative growth is unavailable on a nonpositive baseline. The four-period chart retains gaps, and each result links to its cited filing and calculation inputs.

The current read-only endpoint is:

```text
GET /v1/issuers/{issuer_id}/periods/{period_end}/historical?period_start=YYYY-MM-DD&baseline=yoy
```

Use `baseline=qoq` for a selected quarterly period. The response includes the selected period, baseline, evidence cutoff, cited facts, growth, absolute change and trend observations.

## Peer analysis

Open the Peer tab and select a second company by name or symbol. The comparison stays on the primary issuer's exact start and end dates. Earlier periods shared by both companies are available as explicit choices. Each company's values and YoY rates carry independent citations. Numeric spreads require matching definitions, scope, accounting basis, currency and units, with consolidated figures required for peer spreads. EPS and earnings per unit are displayed as individual context. Non-quarterly reports require identical reporting durations.

```text
GET /v1/issuers/{issuer_id}/periods/{period_end}/peer?period_start=YYYY-MM-DD&peer_issuer_id=...
```

## Agentic evidence investigation

Choose a reporting period in Historical or Peer, enter a research question, and select **Investigate evidence**. LangGraph pins eligible filing revisions, retrieves financial candidates and indexed disclosure excerpts, checks the original document hash and parsed fact locator, and can perform at most two targeted follow-up lookups. It publishes verified calculations and cited evidence, with a decision trace and explicit gaps. Graph checkpoints are persisted in PostgreSQL's `langgraph` schema. The local workflow works without model credentials after account setup.

Configure optional live models in the ignored root `.env`:

```dotenv
GROQ_API_KEY=your-groq-key
GROQ_MODEL=openai/gpt-oss-20b
TYPESAFE_API_KEY=your-typesafe-key
JEV_ENABLED=true
JEV_MODEL=jev-1.16.0
JEV_SUPPORT_THRESHOLD=0.85
```

Restart FastAPI after editing the environment. Groq chooses bounded lookup actions and proposes grounded claims through typed structured output. The optional Jev System One API checks support and relevance; only claims meeting the provisional threshold can be shown as model-supported paraphrases. Without Jev, the workflow provides exact attributed excerpts. The threshold needs evaluation on labeled financial evidence. Retrieval uses PostgreSQL full-text search over pinned filing passages; semantic pgvector retrieval is deferred to a benchmark as specified in the PRD.

```text
POST /v1/analysis-runs
GET  /v1/analysis-runs/{run_id}
```

Both endpoints require a verified Clerk session token. The first queues an investigation and returns its run ID. The second returns the owner’s status, trace and verified report. See [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence), [Groq structured outputs](https://console.groq.com/docs/structured-outputs) and the [TypeSafe Jev API](https://docs.typesafe.ai/api/system-one).

## Accounts and saved reports

Create a development application in the [Clerk dashboard](https://dashboard.clerk.com/), open its API keys page, and set the two keys in the repository root `.env`:

```env
NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_test_...
CLERK_SECRET_KEY=sk_test_...
CLERK_AUTHORIZED_PARTIES=http://localhost:3000,http://127.0.0.1:3000
```

Restart Next.js and FastAPI after configuring the keys. Sign in from the workspace header. The public company comparisons remain available before signing in. Each signed-in investigation is automatically saved under **My reports**. Its original pinned results, citations, gaps and trace are available after reopening the report. Download the cited CSV or submit evidence feedback from the report. The API independently verifies Clerk JWT signatures, issuer, expiry, session status and origin. Every private query is scoped to the verified account. Prior anonymous development runs remain unassigned.

The investigation worker is required to process queued runs. It keeps a PostgreSQL advisory lock throughout each attempt, checkpoints graph state, recovers a completed checkpoint before publishing, and retries interrupted work within a three-attempt, fifteen-minute admission/recovery budget. A published result is immutable. The API permits three active runs per account by default (`MAX_ACTIVE_RUNS_PER_USER`). The readiness endpoint reports aggregate queue age and counts, and requests carry a request ID.

## Staging and evaluation

Run a separate, fixture-backed local stack without hosted model charges:

```bash
docker compose --env-file .env.example -p finagent-staging -f compose.yaml -f compose.staging.yaml up --build -d
```

The staging web app is at http://localhost:3001, API at http://localhost:8001 and PostgreSQL at localhost:55432. The example environment leaves hosted models and Clerk credentials blank. For Clerk-enabled testing use a separate staging environment file with Clerk credentials and authorize the staging web origin in that Clerk application. For native PostgreSQL use a separate database with `DATA_MODE=fixture`, then migrate and seed it.

From the backend folder, run the HTTP smoke checks and execute the deterministic benchmark in the seeded staging container:

```bash
uv run python -m finagent.release_smoke
docker compose --project-directory .. --env-file ../.env.example -p finagent-staging -f ../compose.yaml -f ../compose.staging.yaml exec -T api python -m finagent.evaluation
```

From the backend folder (against an isolated fixture database):

```bash
FINAGENT_INTEGRATION=1 uv run pytest
uv run python -m finagent.evaluation
```

The development benchmark compares one-pass retrieval to the adaptive two-lookup workflow on eight revenue reference cases, with coverage, citation accuracy, material-change recall, gaps and latency by mode. The manifest groups linked source filings together. To evaluate a new independently annotated holdout, supply `--manifest path/to/locked.json`. Locked manifests require at least 24 cases, source hashes, independent review and disjoint source groups. `--hosted-models` explicitly enables Groq and Jev calls for the comparison.

Run `uv run python -m finagent.verifier_evaluation --hosted-models` with both keys and `JEV_ENABLED=true` to compare Groq and Jev on the same synthetic development cases. It sends three requests to each provider. It reports labeled decision counts, latency and provider errors. The independent holdout and billed cost measurement remain pending. The public fixture deployment is linked above.


### Live coverage review

Use a dedicated live-mode database with the catalog synchronized and a local API on port 8002. The fixture staging services can stay running separately. From the backend folder:

```bash
uv run python -m finagent.live_review --period-start 2026-07-01 --period-end 2026-09-30 --price-date 2026-11-23 --dcf --risk-pair SBIN ICICIBANK
```

The command reviews twelve issuers by default. Pass NSE symbols to choose another sample. Use an eligible exchange trading date. Output includes statement and multiple coverage, detected gaps, source metadata checks, and calculation reconciliation. The command invokes no hosted language models.

## V2 financial research

The Financials workspace reads existing official filing revisions and calculates period-aligned liquidity, solvency, profitability, efficiency and cash flow indicators. Expanding a ratio reveals its formula, reporting windows, original source values and official filing links. Selecting a peer in the Peer view and then opening Financials shows the two companies' indicators side by side. Missing statement inputs and unsupported reporting formats are explicit gaps.

Open **Valuation** after selecting a company, or choose a comparable company from **Peer** and then open **Valuation**. The site automatically loads a historical NSE close, the last published eligible share count and the selected reporting period. Each multiple shows the calculation and links to the closing archive and filings. The workspace uses prices at least 30 days old. If a requested date has no eligible closing archive, the app looks back up to nine calendar days and displays the actual session it used. [NSE daily reports](https://www.nseindia.com/all-reports)

Open Financials or Valuation from any Nifty 500 company with an eligible reporting period. FinAgent retrieves evidence on demand and supports operating-company, banking, NBFC and insurance statement formats. Banks and insurers use sector-appropriate indicators. Missing filings, unavailable ratios and incompatible peer inputs are shown in the workspace. Listed trusts need dedicated per-unit valuation inputs. The comparison supports one peer and reports indicative values by method for companies with the same industry classification. Enterprise value and operating EBITDA use the displayed proxy formulas. Both companies use the same closing session.

Open **DCF** to estimate value from a five-year cash-flow scenario. The model uses a verified trailing cash-flow proxy, CAPM and WACC, the historical NSE close, and an editable set of return, growth and tax assumptions. The sensitivity table changes WACC and terminal growth while holding forecast cash-flow growth fixed. Open the historical inputs to inspect the filing dates, amounts and calculations. A compatible selection in **Peer** adds relative P/E context to the research assessment.

The scenario uses illustrative starting assumptions. Bank, insurer and trust formats require separate valuation models.

Open **Risk** from a company to compare historical price performance with the Nifty 50. Set a 45- or 90-calendar-day window and add any eligible EQ stock for an illustrative daily-rebalanced portfolio. The view shows price return, annualized volatility, beta, drawdown, Sharpe ratio and pairwise correlation. Expand the evidence to inspect the exchange archives and corporate-action history. Cash dividends are excluded and verified splits and bonuses are adjusted. An uncached window takes longer while FinAgent retrieves the daily archives. [NSE daily reports](https://www.nseindia.com/all-reports)

See the [V2 product requirements](docs/01-product-requirements.md) and [implementation task list](docs/05-implementation-plan.md) for remaining coverage and release work.
