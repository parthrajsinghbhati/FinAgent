"""Compare independently cited issuer results on one exact reporting window."""

from decimal import Decimal, localcontext

from finagent.historical import compatibility, decimal_text, relative_growth, round_percentage
from finagent.schemas import HistoricalMetric, HistoricalReport, PeerMetric, PeerValue, PeriodRange, QuarterOut


def earlier_common_periods(
    primary_periods: list[QuarterOut], peer_periods: list[QuarterOut], selected: PeriodRange,
) -> list[PeriodRange]:
    peer_windows = {(period.period_start, period.period_end, period.period_type) for period in peer_periods}
    return [
        PeriodRange(period_start=period.period_start, period_end=period.period_end, period_type=period.period_type)
        for period in sorted(primary_periods, key=lambda item: item.period_end, reverse=True)
        if period.period_type == selected.period_type
        and period.period_end < selected.period_end
        and (period.period_start, period.period_end, period.period_type) in peer_windows
    ]


def side_value(row: HistoricalMetric | None, missing_reason: str) -> PeerValue:
    if row is None:
        return PeerValue(gap_reason=missing_reason, yoy_gap_reason=missing_reason)
    return PeerValue(
        source=row.current, value=row.current_value, scale=row.scale,
        gap_reason=row.current_gap_reason, yoy_percent=row.growth_percent,
        yoy_change_pp=row.percentage_point_change,
        yoy_gap_reason=row.gap_reason or row.growth_gap_reason,
        prior_year_source=row.baseline, prior_year_value=row.baseline_value,
        prior_reported=row.prior_reported,
    )


def spread_reason(left: PeerValue, right: PeerValue, selected: PeriodRange) -> str | None:
    if left.gap_reason or right.gap_reason:
        return left.gap_reason or right.gap_reason
    if left.source is None or right.source is None or left.value is None or right.value is None:
        return "missing_metric"
    for fact in (left.source, right.source):
        if (fact.period_start, fact.period_end, fact.period_type) != (
            selected.period_start, selected.period_end, selected.period_type,
        ):
            return "period_mismatch"
    reason = compatibility(left.source, right.source)
    if reason:
        return reason
    if left.source.scope != "consolidated":
        return "standalone_scope"
    if left.scale in {"per_share", "per_unit"}:
        return "per_share_context"
    return None


def compare_row(row: PeerMetric, selected: PeriodRange):
    left, right = row.primary, row.peer
    row.spread_gap_reason = spread_reason(left, right, selected)
    if row.spread_gap_reason:
        row.growth_spread_gap_reason = row.spread_gap_reason
        return

    with localcontext() as context:
        context.prec = 50
        row.spread = decimal_text(Decimal(left.value) - Decimal(right.value))
        row.spread_scale = "percentage_points" if left.scale == "percent" else left.scale

        if left.scale == "percent":
            # Margin levels and each company's own margin change are measured
            # in percentage points, not relative percentage growth.
            row.growth_spread_gap_reason = "margin_context"
            return
        if left.yoy_gap_reason or right.yoy_gap_reason:
            row.growth_spread_gap_reason = left.yoy_gap_reason or right.yoy_gap_reason
            return
        if left.prior_year_value is None or right.prior_year_value is None:
            row.growth_spread_gap_reason = "missing_period"
            return

        primary_growth = relative_growth(Decimal(left.value), Decimal(left.prior_year_value))
        peer_growth = relative_growth(Decimal(right.value), Decimal(right.prior_year_value))
        if primary_growth is None or peer_growth is None:
            row.growth_spread_gap_reason = "nonpositive_baseline"
            return
        # Round only after subtracting the independently calculated rates.
        row.growth_spread_pp = round_percentage(primary_growth - peer_growth)


def compare_reports(
    primary: HistoricalReport, peer: HistoricalReport, *, peer_period_gap: str | None = None,
) -> list[PeerMetric]:
    if primary.issuer_id == peer.issuer_id:
        raise ValueError("Choose two distinct companies.")
    if primary.baseline_mode != "yoy" or peer.baseline_mode != "yoy":
        raise ValueError("Peer growth comparisons require year-over-year baselines.")
    if primary.selected_period != peer.selected_period:
        raise ValueError("Peer reports must cover the identical reporting period.")
    primary_rows = {row.metric: row for row in primary.rows}
    peer_rows = {row.metric: row for row in peer.rows}
    metrics = list(dict.fromkeys([*primary_rows, *peer_rows]))
    result = []
    for metric in metrics:
        row = PeerMetric(
            metric=metric,
            primary=side_value(primary_rows.get(metric), "missing_metric"),
            peer=side_value(peer_rows.get(metric), peer_period_gap or "missing_metric"),
        )
        compare_row(row, primary.selected_period)
        result.append(row)
    return result
