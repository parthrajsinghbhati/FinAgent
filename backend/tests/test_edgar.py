from datetime import date
from decimal import Decimal

from finagent.edgar import eligible_filings, exhibit_links
from finagent.infosys import parse_infosys

EXHIBIT = b"""
<p>Statement of Consolidated Audited Results of Infosys Limited and its subsidiaries
for the quarter and half-year ended September 30, 2026 prepared in compliance
with the Indian Accounting Standards (Ind-AS)</p>
<p>(in <img src="rupee-symbol.gif"> crore, except per equity share data)</p>
<table>
<tr><td>Particulars</td><td>Quarter ended September 30,</td><td>Quarter ended June 30,</td>
<td>Quarter ended September 30,</td><td colspan="2">Half-year ended September 30,</td></tr>
<tr><td></td><td>2026</td><td>2026</td><td>2025</td><td>2026</td><td>2025</td></tr>
<tr><td>Revenue from operations</td><td>49,244</td><td>48,211</td><td>44,490</td><td>97,454</td><td>86,769</td></tr>
<tr><td>Profit attributable to:</td></tr>
<tr><td>Owners of the company</td><td>7,823</td><td>7,769</td><td>7,364</td><td>15,592</td><td>14,285</td></tr>
<tr><td>Total comprehensive income attributable to:</td></tr>
<tr><td>Owners of the company</td><td>7,733</td><td>8,142</td><td>8,140</td><td>15,875</td><td>16,165</td></tr>
<tr><td>Earnings per equity share</td></tr>
<tr><td>Basic (in per share)</td><td>19.32</td><td>19.19</td><td>17.76</td><td>38.51</td><td>34.47</td></tr>
</table>
"""


def test_quarters_and_profit_context():
    parsed = parse_infosys(EXHIBIT)
    assert parsed.period_end == date(2026, 9, 30)
    facts = {(fact.metric, fact.period_end): fact for fact in parsed.observations}
    assert len(facts) == 9
    revenue = facts["revenue_from_operations", date(2026, 9, 30)]
    assert revenue.value == Decimal("49244")
    assert revenue.period_start == date(2026, 7, 1)
    assert facts["profit_attributable_to_owners", date(2026, 9, 30)].value == Decimal("7823")
    assert facts["basic_eps", date(2026, 9, 30)].value == Decimal("19.32")
    assert Decimal("97454") not in [fact.value for fact in facts.values()]


def test_reject_standalone_wrong_currency_and_wrong_period():
    for replacement in [
        EXHIBIT.replace(b"Consolidated", b"Standalone"),
        EXHIBIT.replace(b"Ind-AS", b"IFRS").replace(b"Indian Accounting Standards", b"IFRS"),
        EXHIBIT.replace(b'rupee-symbol.gif', b'dollar-symbol.gif'),
        EXHIBIT.replace(b"Quarter ended September 30,", b"Quarter ended September 29,"),
    ]:
        assert parse_infosys(replacement) is None


def test_only_allowed_filings_and_safe_exhibits():
    filings = eligible_filings({
        "cik": "0001067491",
        "filings": {"recent": {
            "accessionNumber": ["0001067491-26-000042", "0001067491-26-000044"],
            "form": ["6-K", "20-F"],
            "acceptanceDateTime": ["2026-10-23T15:45:11Z", "2026-10-28T14:04:45Z"],
        }},
    }, "0001067491")
    assert len(filings) == 1
    prefix = "/Archives/edgar/data/1067491/000106749126000042"
    index = f"""
    <table>
    <tr><td>1</td><td>FORM OF RELEASE TO STOCK EXCHANGES</td>
    <td><a href="{prefix}/exv99w03.htm">exv99w03.htm</a></td><td>EX-99.3 VOTING TRUST</td></tr>
    <tr><td>2</td><td>FINANCIAL RESULTS</td>
    <td><a href="https://example.com/evil.htm">evil.htm</a></td><td>EX-99.4</td></tr>
    <tr><td>3</td><td>BOARD MEETING</td><td><a href="{prefix}/board.htm">board.htm</a></td><td>EX-99.1</td></tr>
    </table>
    """.encode()
    assert exhibit_links(index, "https://www.sec.gov" + prefix) == [
        ("99.03", "https://www.sec.gov" + prefix + "/exv99w03.htm")
    ]
