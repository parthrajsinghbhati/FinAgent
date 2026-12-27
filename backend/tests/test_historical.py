from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from finagent.historical import CitedFact, Period, historical_report
from finagent.schemas import FactOut

CURRENT = Period(date(2026, 7, 1), date(2026, 9, 30), "quarter")
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
CURRENT_PUBLICATION = datetime(2026, 10, 28, tzinfo=timezone.utc)
EARLIER_PUBLICATION = datetime(2026, 7, 20, tzinfo=timezone.utc)
YOY_PUBLICATION = datetime(2025, 10, 20, tzinfo=timezone.utc)
METRIC = "revenue_from_operations"


def fact(
    identifier, period, value, *, revision=10, reporting_end=CURRENT.end,
    published=CURRENT_PUBLICATION, metric=METRIC, scale="million", scope="consolidated",
    basis="US GAAP", definition="reported_revenue_from_operations",
):
    return CitedFact(
        FactOut(
            id=identifier, metric=metric, period_start=period.start, period_end=period.end,
            period_type=period.kind, value=str(value), currency="USD", scale=scale,
            basis=basis, scope=scope, row_label=metric, raw_value=str(value), definition=definition,
            locator=f"table:1;row:{identifier};column:1", source_mode="live",
            official_url="https://www.sec.gov/example.htm", provider="edgar",
            document_url="https://www.sec.gov/example.htm", accession="0000000000-26-000001",
            exhibit="99.03", revision_id=revision, content_hash="a" * 64,
            accepted_at=published, fetched_at=CUTOFF,
        ),
        reporting_end,
    )


def report(records, mode="yoy", period=CURRENT):
    return historical_report("issuer_infosys", period, mode, records, CUTOFF)


def test_reference_yoy_and_qoq_use_distinct_exact_periods_and_same_filing():
    yoy, qoq = CURRENT.shift(-12), CURRENT.shift(-3)
    records = [
        fact(1, CURRENT, "49244"),
        fact(2, yoy, "44490"),
        fact(3, qoq, "48211"),
        fact(4, yoy, "44480", revision=4, reporting_end=yoy.end, published=YOY_PUBLICATION),
    ]
    year = report(records)
    row = year.rows[0]
    assert year.baseline_period.period_end == date(2025, 9, 30)
    assert Decimal(row.absolute_change) == Decimal("4754")
    assert row.growth_percent == "10.69"
    assert row.material_change is True
    assert row.baseline.id == 2
    assert row.prior_reported.id == 4
    quarter = report(records, "qoq").rows[0]
    assert Decimal(quarter.absolute_change) == Decimal("1033")
    assert quarter.growth_percent == "2.14"
    assert quarter.baseline.id == 3
    assert quarter.material_change is False
    assert [point.value for point in row.trend] == [None, None, "48211", "49244"]
    assert [point.gap_reason for point in row.trend] == ["missing_period", "missing_period", None, None]


def test_fallback_requires_same_scope_basis_definition_and_original_period():
    baseline = CURRENT.shift(-12)
    records = [
        fact(1, CURRENT, 100),
        fact(2, baseline, 80, revision=2, reporting_end=baseline.end,
             published=YOY_PUBLICATION, scope="standalone"),
    ]
    row = report(records).rows[0]
    assert row.gap_reason == "scope_mismatch"
    assert row.growth_percent is None
    records.append(fact(3, baseline, 80, revision=3, reporting_end=baseline.end,
                        published=YOY_PUBLICATION, basis="IFRS"))
    row = report(records).rows[0]
    assert row.gap_reason in {"scope_mismatch", "basis_mismatch"}
    records.append(fact(4, baseline, 80_000_000, revision=4, reporting_end=baseline.end,
                        published=YOY_PUBLICATION, scale="usd"))
    result = report(records).rows[0]
    assert result.baseline.id == 4
    assert Decimal(result.baseline_value) == Decimal("80")
    assert result.growth_percent == "25.00"
    incorrect = Period(date(2025, 4, 1), baseline.end, "half_year")
    assert report([records[0], fact(5, incorrect, 80)]).rows[0].gap_reason == "missing_period"


def test_nonpositive_baseline_preserves_absolute_change_and_sign_change():
    baseline = CURRENT.shift(-12)
    records = [fact(1, CURRENT, 10), fact(2, baseline, -5)]
    row = report(records).rows[0]
    assert row.gap_reason is None
    assert Decimal(row.absolute_change) == Decimal("15")
    assert row.growth_percent is None
    assert row.growth_gap_reason == "nonpositive_baseline"
    assert row.sign_change is True


def test_conflicting_earlier_sources_do_not_produce_growth():
    baseline = CURRENT.shift(-12)
    records = [
        fact(1, CURRENT, 100),
        fact(2, baseline, 80, revision=2, reporting_end=baseline.end, published=YOY_PUBLICATION),
        fact(3, baseline, 85, revision=3, reporting_end=baseline.end, published=YOY_PUBLICATION),
    ]
    row = report(records).rows[0]
    assert row.gap_reason == "conflicting_evidence"
    assert row.absolute_change is None
    assert row.baseline is None


def test_conflicting_current_sources_do_not_produce_growth():
    records = [
        fact(1, CURRENT, 100),
        fact(2, CURRENT, 101, revision=9, published=EARLIER_PUBLICATION),
        fact(3, CURRENT.shift(-12), 80),
    ]
    row = report(records).rows[0]
    assert row.gap_reason == "conflicting_evidence"
    assert row.growth_percent is None
    assert row.trend[-1].value is None
    assert row.current_value is None


def test_operating_margin_change_is_measured_in_percentage_points():
    metric, definition = "operating_margin", "reported_operating_margin"
    records = [
        fact(1, CURRENT, "20.5", metric=metric, definition=definition, scale="percent"),
        fact(2, CURRENT.shift(-12), "19.25", metric=metric, definition=definition, scale="percent"),
    ]
    row = report(records).rows[0]
    assert row.percentage_point_change == "1.25"
    assert row.growth_percent is None
    assert row.material_change is True


def test_earlier_period_cannot_use_filing_published_after_anchor():
    baseline = CURRENT.shift(-12)
    row = report([
        fact(1, CURRENT, 100),
        fact(2, baseline, 80, revision=11, reporting_end=baseline.end,
             published=datetime(2026, 11, 1, tzinfo=timezone.utc)),
    ]).rows[0]
    assert row.gap_reason == "no_eligible_earlier_filing"


def test_half_year_uses_exact_same_duration_for_yoy_and_rejects_qoq():
    selected = Period.from_dates(date(2026, 4, 1), date(2026, 9, 30), "half_year")
    row = report([
        fact(1, selected, 120), fact(2, selected.shift(-12), 100),
    ], period=selected).rows[0]
    assert row.growth_percent == "20.00"
    with pytest.raises(ValueError):
        report([], "qoq", selected)
    assert Period.from_dates(date(2024, 2, 1), date(2024, 4, 30), "quarter").shift(-12).end == date(2023, 4, 30)
