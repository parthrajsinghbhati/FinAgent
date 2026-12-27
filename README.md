# FinAgent Delta

FinAgent is a U.S. stock research workspace. Search for a company, read cited SEC financial statements, compare results with another company, run a cash-flow valuation, or review historical risk. Sign in to ask the research agent a question and save a cited report.

[Open FinAgent](https://fin-agent-kappa.vercel.app/)

| Workspace | What it shows |
|---|---|
| Financials | Selected USD income statements, balance sheets, cash flows, and reproducible ratios from SEC filings |
| Peer comparison | Annual financial results and ratios for companies with nearby reporting dates |
| DCF | A five-year valuation using the latest eligible annual cash flow, with editable assumptions and sensitivity |
| Risk | Split-adjusted price return, annualized volatility, maximum drawdown, and beta against SPY |
| Investigations | A checkpointed LangGraph workflow with SEC filing retrieval, deterministic fact verification, optional Groq and Jev, and private report export |

## Data and methods

Search covers U.S.-based issuers with eligible exchange listings and 10-K or 10-Q history in SEC EDGAR. The catalog combines the [SEC exchange list](https://www.sec.gov/files/company_tickers_exchange.json) with principal business addresses and forms from the [SEC Submissions archive](https://www.sec.gov/search-filings/edgar-application-programming-interfaces). Refresh it with `python3 scripts/refresh-us-catalog.py EXCHANGE_CATALOG SUBMISSIONS_ZIP`.

Financials load on demand from SEC Company Facts and Submissions. Each displayed period links to the filing. DCF uses annual operating cash flow less capital expenditures as an equity cash-flow proxy. Financial-sector issuers and companies with missing or nonpositive base cash flow may require a different valuation model.

Risk prices come from the [post-no-preference/stocks dataset on DoltHub](https://www.dolthub.com/repositories/post-no-preference/stocks) under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). GitHub Actions publishes a rolling one-year [price feed](https://github.com/parthrajsinghbhati/FinAgent/releases/tag/us-market-data). The feed adjusts closes for splits. It excludes dividends. Beta uses matched dated returns and requires sufficient benchmark coverage.

## Architecture

[![System architecture](docs/diagrams/system.png)](docs/diagrams/system.png)

- [Product requirements](docs/01-product-requirements.md)
- [Architecture and diagrams](docs/02-architecture-and-diagrams.md)
- [Data and API contracts](docs/03-data-and-api-contracts.md)
- [Evaluation and release checks](docs/04-evaluation-and-release.md)

## Run locally

Use Docker Compose, or Node.js 22+, Python 3.13, uv, and PostgreSQL with the vector extension.

```bash
cp .env.example .env
docker compose up --build
```

Open `http://localhost:3000/` for the web app and `http://localhost:8000/docs` for the investigation API. Clerk credentials enable private research. Groq and Jev keys are server-side. SEC accepts anonymous API access with an identifying contact in the request User-Agent. The project has a default contact that can be overridden with `SEC_USER_AGENT`.

Vercel serves the web app, Render hosts FastAPI and the investigation worker, and Neon stores checkpointed reports and source evidence. The hosted Docker entry point is `python -m finagent.hosted`. The public SEC and market-data pages work independently of the private report service.
