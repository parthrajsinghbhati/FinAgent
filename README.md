# FinAgent Delta

FinAgent Delta is a financial research workspace for Indian equities. It discovers official financial disclosures for the Nifty 500 universe and computes historical and peer comparisons. A bounded LangGraph investigation workflow retrieves and verifies original evidence for both views.

## Development setup

The application contains a searchable Nifty 500 catalog, automatic official NSE and SEC disclosure discovery, validated financial extraction, immutable evidence storage, and a searchable web workspace. Financial filings are retrieved on demand across the catalog.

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

Compose runs the migration and the fixture worker before starting the API. The worker seeds the two revenue observations from the PRD into a separate fixture revision. Re-running the worker is idempotent. The workspace shows fixture quarters explicitly.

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

The catalog is synchronized from the [official Nifty 500 constituent CSV](https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv). Search accepts names, symbols and known historical aliases. Suggestions use a 250 ms debounce and cancel stale requests. Each company points to its NSE security identity and industry. Live intake runs when a company is opened, so the exchange is never queried for all constituents in response to a search.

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
| Database | PostgreSQL 17, pgvector extension, PostgreSQL full-text search planned for retrieval |
| Agent | LangGraph, LangChain, Groq with GPT-OSS 20B as initial model, Python Decimal |
| Intake | SEC EDGAR, HTTPX, BeautifulSoup |
| Development | Docker Compose, uv, npm, Pytest, GitHub Actions |

Clerk authentication, Recharts comparisons, vector retrieval, the LangGraph flow follow the approved build order. Jev remains an optional evaluation variant. No model call is needed for the bootstrap.

## Product and engineering documents

- [Final PRD](docs/01-product-requirements.md)
- [Architecture and diagrams](docs/02-architecture-and-diagrams.md)
- [API and data contracts](docs/03-data-and-api-contracts.md)
- [Evaluation and release](docs/04-evaluation-and-release.md)
- [Implementation milestones](docs/05-implementation-plan.md)
- [Offline diagrams](docs/06-diagram-preview.html)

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

Choose a reporting period in Historical or Peer, enter a research question, and select **Investigate evidence**. LangGraph pins eligible filing revisions, retrieves financial candidates and indexed disclosure excerpts, checks the original document hash and parsed fact locator, and can perform at most two targeted follow-up lookups. It publishes verified calculations and cited evidence, with a decision trace and explicit gaps. Graph checkpoints are persisted in PostgreSQL's `langgraph` schema. The local workflow works without model credentials.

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

The first endpoint queues an investigation and returns its run ID. The second returns status, trace and verified report. See [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence), [Groq structured outputs](https://console.groq.com/docs/structured-outputs) and the [TypeSafe Jev API](https://docs.typesafe.ai/api/system-one).

## Next milestone

Add authenticated private history, saved reports, CSV export, durable worker recovery and the locked evaluation benchmark.
