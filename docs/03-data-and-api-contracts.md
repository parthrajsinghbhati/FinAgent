# Data and API contracts

## Public data

The catalog maps U.S.-based SEC filers to CIK, name, symbol, and exchange. `GET /api/us-companies?q=...` returns matching listings. An issuer identity is independent of its listed share classes.

Company pages use selected USD facts from standardized SEC tags. They link each reporting period to its accession’s original filing. Quarterly income facts use the reported quarter, balance-sheet facts use period-end instants, and cash-flow figures retain their fiscal year-to-date window.

The published market feed partitions symbols by their first character. Each file identifies the source revision and license and stores an array of trading dates plus aligned closing prices for each ticker. A null price indicates no observation. FinAgent calculates statistics using split-adjusted close-to-close prices and matches exact dated intervals with SPY for beta.

## Private investigations

| Route | Behavior |
|---|---|
| `POST /v1/analysis-runs` | Queue an authenticated U.S. issuer investigation with a question, optional reporting dates, and idempotency key. |
| `GET /v1/analysis-runs` | Return the caller’s U.S. investigation history. |
| `GET /v1/analysis-runs/{id}` | Return an owned run’s status, trace, and result. |
| `GET /v1/reports/{id}` | Return an owned published report. |
| `GET /v1/reports/{id}/citations/{citation_id}` | Return the pinned evidence for that citation. |
| `GET /v1/reports/{id}/export.csv` | Export the report and citations. |

The worker validates the SEC identifier, listing venue, principal U.S. address, and domestic filing history. PostgreSQL provides queue admission, immutable source snapshots, dated observations, and full-text passage search. The verifier recomputes each financial observation from the hash-checked SEC source snapshot. Each narrative excerpt is checked against the stored official filing text.
