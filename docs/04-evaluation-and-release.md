# Evaluation and release

Use GitHub CI to run the Python report and retrieval tests, the PostgreSQL integration test, TypeScript checks, calculator regressions, and the production frontend build.

Run the following production smoke checks after deployment.

- Confirm search suggestions and direct ticker links use the U.S. catalog.
- Open financial statements for companies with different fiscal calendars and confirm their SEC accession links.
- Check a cash-flow valuation and a sector that requires a different model.
- Open Risk and confirm a recent observation window, SPY beta, and attribution.
- Sign in, run a U.S. investigation, check citations and the result after reopening, and verify owner-scoped access and export.
- Confirm the daily market workflow published the current adjusted price feed.

Model evaluation should distinguish verified financial calculations, supporting filing excerpts, and explanations judged for relevance. Score narrative support separately from retrieval and arithmetic. Incomplete source coverage can produce a partial report.
