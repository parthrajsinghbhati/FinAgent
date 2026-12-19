from datetime import date
from decimal import Decimal

import pytest

from finagent.catalog_sync import parse_constituents
from finagent.evidence import IntakeError
from finagent.nse import archive_url, filing_candidates
from finagent.nse_xbrl import parse_financial_xbrl

URL = "https://nsearchives.nseindia.in/corporate/xbrl/INTEGRATED_FILING_INDAS_123_123456_WEB.xml"
ISIN = "INE467B01029"
END = date(2026, 9, 30)


def example_xbrl(*, reported="Quarterly", start="2026-07-01", scope="Consolidated"):
    return f"""<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"
        xmlns:sec="http://www.sebi.gov.in/xbrl/2026-01-31/in-capmkt">
      <xbrli:context id="OneD"><xbrli:period><xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
      <xbrli:context id="YTD"><xbrli:period><xbrli:startDate>2026-04-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
      <xbrli:unit id="INR"><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unit>
      <xbrli:unit id="INRPerShare"><xbrli:divide><xbrli:unitNumerator><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unitNumerator><xbrli:unitDenominator><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unitDenominator></xbrli:divide></xbrli:unit>
      <sec:Symbol contextRef="OneD">TCS</sec:Symbol>
      <sec:ISIN contextRef="OneD">{ISIN}</sec:ISIN>
      <sec:DescriptionOfPresentationCurrency contextRef="OneD">INR</sec:DescriptionOfPresentationCurrency>
      <sec:TypeOfReportingPeriod contextRef="OneD">{reported}</sec:TypeOfReportingPeriod>
      <sec:NatureOfReportStandaloneConsolidated contextRef="OneD">{scope}</sec:NatureOfReportStandaloneConsolidated>
      <sec:DateOfStartOfReportingPeriod contextRef="OneD">{start}</sec:DateOfStartOfReportingPeriod>
      <sec:DateOfEndOfReportingPeriod contextRef="OneD">2026-09-30</sec:DateOfEndOfReportingPeriod>
      <sec:RevenueFromOperations contextRef="OneD" unitRef="INR">731880000000</sec:RevenueFromOperations>
      <sec:RevenueFromOperations contextRef="YTD" unitRef="INR">1454630000000</sec:RevenueFromOperations>
      <sec:ProfitOrLossAttributableToOwnersOfParent contextRef="OneD" unitRef="INR">138840000000</sec:ProfitOrLossAttributableToOwnersOfParent>
      <sec:BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations contextRef="OneD" unitRef="INRPerShare">38.37</sec:BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations>
    </xbrli:xbrl>""".encode()


def test_quarter_uses_primary_context_and_exact_inr_scale():
    result = parse_financial_xbrl(example_xbrl(), URL, "TCS", ISIN, END, "consolidated")
    facts = {fact.metric: fact for fact in result.observations}
    assert facts["revenue_from_operations"].value == Decimal("73188")
    assert facts["profit_attributable_to_owners"].value == Decimal("13884")
    assert facts["basic_eps"].value == Decimal("38.37")
    assert all(fact.period_type == "quarter" for fact in facts.values())


def test_reject_wrong_issuer_scope_or_reporting_duration():
    assert parse_financial_xbrl(example_xbrl(), URL, "INFY", ISIN, END, "consolidated") is None
    assert parse_financial_xbrl(example_xbrl(), URL, "TCS", "INE009A01021", END, "consolidated") is None
    assert parse_financial_xbrl(example_xbrl(scope="Standalone"), URL, "TCS", ISIN, END, "consolidated") is None
    assert parse_financial_xbrl(example_xbrl(start="2026-04-01"), URL, "TCS", ISIN, END, "consolidated") is None
    halfyear = parse_financial_xbrl(example_xbrl(reported="Half Yearly", start="2026-04-01"), URL, "TCS", ISIN, END, "consolidated")
    assert halfyear.observations[0].period_type == "half_year"


def test_nse_filing_index_does_not_accept_unrelated_or_external_urls():
    assert archive_url(URL, "xbrl") == URL
    assert archive_url(URL.replace("nsearchives.nseindia.in", "example.com"), "xbrl") is None
    row = {
        "symbol": "TCS", "qe_Date": "30-SEP-2024",
        "broadcast_Date": "08-Oct-2024 22:07:33", "consolidated": "Consolidated",
        "xbrl": URL,
    }
    candidates = filing_candidates({"data": [row, {**row, "symbol": "INFY"}, {**row, "xbrl": "https://example.com/foo.xml"}]}, "TCS", "equities")
    assert len(candidates) == 1
    assert candidates[0]["scope"] == "consolidated"


def test_constituent_validation_rejects_incomplete_snapshot():
    with pytest.raises(IntakeError):
        parse_constituents(b"Company Name,Industry,Symbol,Series,ISIN Code\nTCS,IT,TCS,EQ,INE467B01029\n")


def test_a_later_download_failure_preserves_valid_current_period(monkeypatch):
    import json

    from finagent.nse import NseClient

    previous_url = URL.replace("_123_", "_124_")
    rows = [
        {
            "symbol": "TCS", "qe_Date": "30-SEP-2026",
            "broadcast_Date": "08-Oct-2026 22:07:33", "consolidated": "Consolidated",
            "xbrl": URL,
        },
        {
            "symbol": "TCS", "qe_Date": "30-JUN-2026",
            "broadcast_Date": "15-Jul-2026 10:30:00", "consolidated": "Consolidated",
            "xbrl": previous_url,
        },
    ]

    def download(url, **_):
        if "integrated-filing-results" in url:
            return json.dumps({"data": rows}).encode()
        if url == URL:
            return example_xbrl()
        raise IntakeError("NSE returned HTTP 503.")

    with NseClient() as client:
        monkeypatch.setattr(client, "get", download)
        results = client.discover("TCS", ISIN, "equities")
        assert len(results) == 1
        assert results[0].parsed.period_end == END
        assert "503" in client.warning
