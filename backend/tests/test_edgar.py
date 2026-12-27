import json
from decimal import Decimal

from finagent.edgar import EdgarClient, parse_company_facts
from finagent.us_scope import is_domestic_issuer

CIK = "0000320193"
ACCESSION = "0000320193-26-000025"


def submission(cik=CIK, symbol="AAPL", state="CA"):
    return {
        "cik": cik, "name": symbol, "tickers": [symbol], "exchanges": ["Nasdaq"],
        "addresses": {"business": {"stateOrCountry": state}},
        "filings": {"recent": {
            "accessionNumber": [ACCESSION], "reportDate": ["2026-06-27"],
            "acceptanceDateTime": ["2026-07-30T16:30:00Z"],
            "form": ["10-Q"], "primaryDocument": ["filing.htm"],
        }},
    }


def facts(cik=CIK, revenue=105):
    quarter = {"accn": ACCESSION, "start": "2026-03-29", "end": "2026-06-27"}
    prior = {**quarter, "start": "2025-03-30", "end": "2025-06-28"}
    ytd = {**quarter, "start": "2025-09-28"}
    return {"cik": int(cik), "facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            {**quarter, "val": revenue * 1_000_000},
            {**prior, "val": (revenue - 10) * 1_000_000},
            {**ytd, "val": 300_000_000},
            {**quarter, "accn": "other", "val": 160_000_000},
        ]}},
        "Assets": {"units": {"USD": [{key: value for key, value in quarter.items() if key != "start"} | {"val": 250_000_000}]}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [{**ytd, "val": 30_000_000}]}},
    }}}


def test_us_scope_uses_domicile_and_domestic_forms():
    assert is_domestic_issuer(submission())
    assert not is_domestic_issuer(submission(state="K7"))
    reporting = submission()
    reporting["filings"]["recent"]["form"] = ["20-F"]
    assert not is_domestic_issuer(reporting)


def test_sec_parser_keeps_reporting_windows_units_and_accession(monkeypatch):
    client = EdgarClient("FinAgent test test@example.com")
    monkeypatch.setattr(client, "json", lambda *_args, **_kwargs: facts())
    with client:
        [result] = client.discover(CIK, submission())
    observations = result.parsed.observations
    assert [fact.value for fact in observations if fact.metric == "revenue_from_operations"] == [Decimal(105), Decimal(95)]
    assert {(fact.metric, fact.period_type) for fact in observations} == {
        ("revenue_from_operations", "quarter"), ("total_assets", "instant"), ("operating_cash_flow", "ytd"),
    }
    assert parse_company_facts(result.raw, CIK, ACCESSION) == result.parsed
    assert parse_company_facts(result.raw, "0000789019", ACCESSION) is None
    assert json.loads(result.raw)["document"] == "filing.htm"
    assert result.url.endswith("/320193/000032019326000025/filing.htm")
