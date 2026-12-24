import csv
import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from finagent.evidence import IntakeError
from finagent.market_data import archive_name, parse_bhavcopy
from finagent.shareholding import CATEGORIES, parse_shareholding, shareholding_candidates
from finagent.valuation import Amount, combine, divide, trailing_metric, trailing_windows


PERIOD_END = date(2026, 9, 30)
TRADE_DATE = date(2026, 11, 23)
ISIN = "INE009A01021"


def market_archive(rows):
    content = io.StringIO()
    writer = csv.writer(content)
    writer.writerow(["TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "ISIN", "TckrSymb", "SctySrs",
                     "ClsPric", "TtlTradgVol"])
    writer.writerows(rows)
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as archive:
        archive.writestr(archive_name(TRADE_DATE), content.getvalue())
    return result.getvalue()


def test_archive_excludes_conflicting_and_wrong_series_quotes():
    trade = [TRADE_DATE.isoformat()] * 2 + ["CM", "NSE", "STK"]
    raw = market_archive([
        trade + [ISIN, "INFY", "EQ", "1103.40", "2000"],
        trade + [ISIN, "INFY", "BL", "1100", "2000"],
        trade + ["INE075A01022", "WIPRO", "EQ", "180", "1000"],
        trade + ["INE075A01022", "WIPRO", "EQ", "187", "1000"],
    ])
    [quote] = parse_bhavcopy(raw, TRADE_DATE)
    assert (quote["isin"], quote["symbol"], quote["close"], quote["source_row"]) == (
        ISIN, "INFY", Decimal("1103.40"), 2,
    )
    with pytest.raises(IntakeError, match="different trading date"):
        parse_bhavcopy(market_archive([
            ["2026-11-20", *trade[1:], ISIN, "INFY", "EQ", "1103.40", "2000"],
        ]), TRADE_DATE)


def shareholding_document(isin):
    dates = f"<xbrli:period><xbrli:endDate>{PERIOD_END}</xbrli:endDate></xbrli:period>"
    instant = f"<xbrli:period><xbrli:instant>{PERIOD_END}</xbrli:instant></xbrli:period>"
    identity = '<xbrli:entity><xbrli:identifier scheme="test">500209</xbrli:identifier></xbrli:entity>'
    contexts = [f'<xbrli:context id="MainD">{identity}{dates}</xbrli:context>']
    amounts = []
    for member, shares in zip(CATEGORIES, (516677914, 3191448097, 350150567), strict=True):
        contexts.append(f'''<xbrli:context id="{member}">{identity}{instant}<xbrli:scenario>
            <xbrldi:explicitMember dimension="shp:CategoryOfShareholdersAxis">shp:{member}</xbrldi:explicitMember>
            </xbrli:scenario></xbrli:context>''')
        amounts.append(f'<shp:NumberOfShares contextRef="{member}" unitRef="shares">{shares}</shp:NumberOfShares>')
    return f'''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
        xmlns:shp="http://www.bseindia.com/xbrl/shp/2025-10-31/in-bse-shp">
        {"".join(contexts)}<xbrli:unit id="shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
        <shp:Symbol contextRef="MainD">INFY</shp:Symbol><shp:ISIN contextRef="MainD">{isin}</shp:ISIN>
        {"".join(amounts)}</xbrli:xbrl>'''.encode()


def test_shareholding_uses_filing_security_identity_and_publication_cutoff():
    entry = {"symbol": "INFY", "isin": "IN9009A01011", "date": "30-SEP-2026",
             "broadcastDate": "20-OCT-2026 12:07:37",
             "xbrl": "https://nsearchives.nseindia.in/corporate/xbrl/SHP_1742200_20102026120732_WEB.xml"}
    issuer = SimpleNamespace(nse_symbol="INFY", isin=ISIN)
    cutoff = datetime(2026, 11, 23, 10, tzinfo=timezone.utc)
    assert len(shareholding_candidates([entry], issuer, cutoff)) == 1
    assert not shareholding_candidates([entry], issuer, datetime(2026, 10, 19, tzinfo=timezone.utc))
    parts = parse_shareholding(shareholding_document(ISIN), "INFY", ISIN, PERIOD_END)
    assert sum(Decimal(part["value"]) for part in parts) == Decimal("4058276578")
    assert not parse_shareholding(shareholding_document(entry["isin"]), "INFY", ISIN, PERIOD_END)


def test_trailing_values_require_a_complete_window_and_positive_denominator():
    _, quarters, fy, ytd, prior_ytd = trailing_windows(PERIOD_END)
    groups = {}

    def set_value(window, value):
        groups["income", *window] = {"sales": {"value": str(value), "official_url": "https://example.test",
                                               "locator": str(window), "period_end": window[1].isoformat()}}

    set_value(fy, 100)
    set_value(ytd, 60)
    assert trailing_metric(groups, "sales", PERIOD_END).value is None
    set_value(prior_ytd, 40)
    bridge = trailing_metric(groups, "sales", PERIOD_END)
    assert bridge.value == 120
    assert len(bridge.sources) == 3
    for window in quarters:
        set_value(window, 35)
    exact = trailing_metric(groups, "sales", PERIOD_END)
    assert exact.value == 140
    assert len(exact.sources) == 4
    assert combine([exact, Amount(Decimal("-1"))], divide).value is None


def test_reported_share_total_can_reconcile_an_absent_category():
    raw = shareholding_document(ISIN)
    missing = b'<shp:NumberOfShares contextRef="SharesHeldByNonPromoterNonPublicShareholdersMember" unitRef="shares">350150567</shp:NumberOfShares>'
    partial = raw.replace(missing, b"")
    assert not parse_shareholding(partial, "INFY", ISIN, PERIOD_END)
    # Reuse the omitted row's context to supply the issuer-level total.
    total_doc = partial.replace(b"SharesHeldByNonPromoterNonPublicShareholdersMember", b"ShareholdingPatternMember")
    total_doc = total_doc.replace(b"</xbrli:xbrl>", missing.replace(
        b"SharesHeldByNonPromoterNonPublicShareholdersMember", b"ShareholdingPatternMember",
    ).replace(b"350150567", b"3708126011") + b"</xbrli:xbrl>")
    [total] = parse_shareholding(total_doc, "INFY", ISIN, PERIOD_END)
    assert total["value"] == "3708126011"
    assert not parse_shareholding(total_doc.replace(b"3708126011", b"3708126012"), "INFY", ISIN, PERIOD_END)
