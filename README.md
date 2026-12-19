# FinAgent Delta

FinAgent Delta is a financial research workspace for Indian equities. It will discover official financial disclosures for Infosys and Wipro, compute comparable historical and peer metrics, and investigate missing or conflicting evidence with a bounded LangGraph workflow.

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

## Next milestone

Implement deterministic historical comparison rules for year-over-year and quarter-over-quarter baselines, including source citations and explicit gaps for missing periods. Then implement peer comparisons across compatible metrics and reporting periods.
