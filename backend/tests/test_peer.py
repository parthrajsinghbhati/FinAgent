from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from finagent.historical import CitedFact, Period, historical_report
from finagent.peer import compare_reports, earlier_common_periods
from finagent.schemas import FactOut, QuarterOut

SELECTED = Period(date(2026, 7, 1), date(2026, 9, 30), "quarter")
PRIOR = SELECTED.shift(-12)
CUTOFF = datetime(2026, 12, 1, tzinfo=timezone.utc)
PUBLISHED = datetime(2026, 10, 28, tzinfo=timezone.utc)
METRIC = "revenue_from_operations"


def source(identifier, period, value, *, metric=METRIC, basis="US GAAP", scale="million",
           scope="consolidated", definition="reported_revenue_from_operations", revision=1):
    return CitedFact(
        FactOut(
            id=identifier, metric=metric, period_start=period.start, period_end=period.end,
            period_type=period.kind, value=str(value), currency="USD", scale=scale, basis=basis,
            scope=scope, row_label=metric, raw_value=str(value), definition=definition,
            locator=f"xbrl:metric;context:{identifier}", source_mode="live",
            official_url="https://www.sec.gov/Archives/edgar/data/320193/filing.htm", provider="edgar", document_url=None,
            accession=f"SEC-{revision}", exhibit="financials", revision_id=revision,
            content_hash="a" * 64, accepted_at=PUBLISHED, fetched_at=CUTOFF,
        ),
        SELECTED.end,
    )


def history(issuer, records, period=SELECTED):
    return historical_report(issuer, period, "yoy", records, CUTOFF)


def comparison(left, right, **kwargs):
    return compare_reports(history("first", left), history("second", right), **kwargs)[0]


def test_matching_peer_levels_and_growth_use_independent_citations_and_exact_rates():
    row = comparison(
        [source(1, SELECTED, 49244), source(2, PRIOR, 44490)],
        [source(3, SELECTED, "24752.7", revision=2), source(4, PRIOR, "22698", revision=2)],
    )
    assert Decimal(row.spread) == Decimal("24491.3")
    assert row.spread_scale == "million"
    assert row.primary.yoy_percent == "10.69"
    assert row.primary.source.id == 1 and row.peer.source.id == 3
    assert row.primary.prior_year_source.id == 2 and row.peer.prior_year_source.id == 4
    expected = ((Decimal("49244") / Decimal("44490") - Decimal("24752.7") / Decimal("22698")) * 100)
    assert Decimal(row.growth_spread_pp) == expected.quantize(Decimal("0.01"))
    assert row.spread_gap_reason is None


def test_missing_peer_keeps_primary_values_and_no_spread():
    row = comparison([source(1, SELECTED, 49)], [], peer_period_gap="period_mismatch")
    assert row.primary.value == "49"
    assert row.peer.value is None and row.peer.gap_reason == "period_mismatch"
    assert row.spread is None


def test_incompatible_basis_or_scope_retains_company_context_without_spread():
    first = [source(1, SELECTED, 90)]
    row = comparison(first, [source(2, SELECTED, 75, basis="IFRS", revision=2)])
    assert row.primary.value == "90" and row.peer.value == "75"
    assert row.spread is None and row.spread_gap_reason == "basis_mismatch"
    row = comparison(first, [source(2, SELECTED, 75, scope="standalone", revision=2)])
    assert row.spread_gap_reason == "scope_mismatch"


def test_eps_is_individual_context_and_missing_growth_keeps_monetary_spread():
    eps = {"metric": "basic_eps", "scale": "per_share", "definition": "reported_basic_earnings_per_equity_share"}
    row = comparison([source(1, SELECTED, 20, **eps)], [source(2, SELECTED, 30, revision=2, **eps)])
    assert row.spread is None and row.spread_gap_reason == "per_share_context"
    assert row.primary.value == "20" and row.peer.value == "30"
    revenue = comparison([source(3, SELECTED, 100)], [source(4, SELECTED, 90, revision=2)])
    assert revenue.spread == "10"
    assert revenue.growth_spread_pp is None and revenue.growth_spread_gap_reason == "missing_period"


def test_margin_spread_is_percentage_points():
    fields = {"metric": "operating_margin", "scale": "percent", "definition": "reported_operating_margin"}
    row = comparison([source(1, SELECTED, "20.5", **fields)], [source(2, SELECTED, "18.25", revision=2, **fields)])
    assert row.spread_scale == "percentage_points"
    assert row.spread == "2.25" and row.growth_spread_pp is None


def test_common_periods_intersect_exact_dates_and_never_shift_selected_period():
    def listed(period):
        return QuarterOut(period_start=period.start, period_end=period.end, period_type=period.kind, source_mode="live")

    previous = SELECTED.shift(-3)
    different_duration = Period(date(2026, 1, 1), previous.end, "half_year")
    common = earlier_common_periods(
        [listed(SELECTED), listed(previous), listed(PRIOR)],
        [listed(different_duration), listed(PRIOR)],
        SELECTED.output(),
    )
    assert [period.period_end for period in common] == [PRIOR.end]
    with pytest.raises(ValueError):
        compare_reports(history("same", []), history("same", []))
    with pytest.raises(ValueError):
        compare_reports(history("first", []), history("second", [], previous))
