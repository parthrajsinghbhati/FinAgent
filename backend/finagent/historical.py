"""Deterministic historical period matching, calculation and source selection."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from finagent.financial_facts import fact_output
from finagent.models import EvidenceRevision, Fact, Filing
from finagent.schemas import (
    FactOut, HistoricalMetric, HistoricalReport, HistoricalTrendPoint, PeriodRange,
)

PERIOD_MONTHS = {"quarter": 3, "half_year": 6, "annual": 12}
# Convert USD source scales to a common unit for comparison.
MILLION_FACTORS = {"usd": Decimal("0.000001"), "million": Decimal("1"), "billion": Decimal("1000")}
DURATION_BOUNDS = {"quarter": (75, 110), "half_year": (155, 210), "annual": (350, 380)}
MATERIAL_METRICS = {"revenue_from_operations", "profit_attributable_to_owners"}
MIN_TIME = datetime.min.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    kind: str

    @classmethod
    def from_dates(cls, start: date, end: date, kind: str):
        bounds = DURATION_BOUNDS.get(kind)
        if bounds is None or not bounds[0] <= (end - start).days <= bounds[1]:
            raise ValueError("Reporting duration does not match its period type.")
        return cls(start, end, kind)

    def shift(self, months: int):
        def shift_date(value: date, last_day: bool):
            year, month = divmod(value.year * 12 + value.month - 1 + months, 12)
            month += 1
            month_end = monthrange(year, month)[1]
            calendar_end = last_day and value.day == monthrange(value.year, value.month)[1]
            return date(year, month, month_end if calendar_end else min(value.day, month_end))
        return Period(shift_date(self.start, False), shift_date(self.end, True), self.kind)

    def output(self):
        return PeriodRange(period_start=self.start, period_end=self.end, period_type=self.kind)


@dataclass(frozen=True)
class CitedFact:
    fact: FactOut
    reporting_end: date | None

    @property
    def direct(self):
        return self.reporting_end == self.fact.period_end

    @property
    def published(self):
        return self.fact.accepted_at or MIN_TIME

    def matches(self, period: Period):
        return (
            self.fact.period_start == period.start
            and self.fact.period_end == period.end
            and self.fact.period_type == period.kind
        )


def normalized(fact: FactOut) -> tuple[Decimal, str] | None:
    value = Decimal(fact.value)
    if not value.is_finite():
        return None
    if fact.scale in MILLION_FACTORS:
        with localcontext() as context:
            context.prec = 50
            return value * MILLION_FACTORS[fact.scale], "million"
    if fact.scale in {"per_share", "per_unit", "percent"}:
        return value, fact.scale
    return None


def compatibility(current: FactOut, baseline: FactOut) -> str | None:
    if current.metric != baseline.metric:
        return "missing_metric"
    if current.scope != baseline.scope:
        return "scope_mismatch"
    if current.basis != baseline.basis:
        return "basis_mismatch"
    if current.currency != baseline.currency:
        return "currency_mismatch"
    if current.period_type != baseline.period_type:
        return "duration_mismatch"
    if not current.definition or current.definition != baseline.definition:
        return "definition_mismatch"
    left, right = normalized(current), normalized(baseline)
    if left is None or right is None or left[1] != right[1]:
        return "unit_mismatch"
    return None


def decimal_text(value: Decimal) -> str:
    return format(value, "f")


def current_revision(records: list[CitedFact], period: Period) -> list[CitedFact]:
    revisions: dict[int, list[CitedFact]] = {}
    for record in records:
        if record.matches(period):
            revisions.setdefault(record.fact.revision_id, []).append(record)
    if not revisions:
        return []

    def rank(group: list[CitedFact]):
        return (
            any(item.fact.scope == "consolidated" for item in group),
            group[0].direct,
            group[0].published,
            group[0].fact.revision_id,
        )

    return max(revisions.values(), key=rank)


def preferred_candidate(candidates: list[CitedFact]) -> tuple[CitedFact | None, str | None]:
    if not candidates:
        return None, "missing_metric"
    direct = [candidate for candidate in candidates if candidate.direct]
    preferred = direct or candidates
    values = {normalized(candidate.fact) for candidate in preferred}
    if len(values) != 1 or None in values:
        return None, "conflicting_evidence"
    return max(preferred, key=lambda c: (c.published, c.fact.revision_id, c.fact.id)), None


def comparator(anchor: CitedFact, records: list[CitedFact], period: Period):
    in_period = [record for record in records if record.matches(period)]
    if not in_period:
        return None, "missing_period", None
    metric_records = [record for record in in_period if record.fact.metric == anchor.fact.metric]
    if not metric_records:
        return None, "missing_metric", None

    # A comparative disclosure must have been published no later than the
    # chosen anchor filing, or be part of that filing itself.
    eligible = [
        record for record in metric_records
        if record.fact.revision_id == anchor.fact.revision_id or record.published <= anchor.published
    ]
    if not eligible:
        return None, "no_eligible_earlier_filing", None

    compatible = [
        record for record in eligible if compatibility(anchor.fact, record.fact) is None
    ]
    if not compatible:
        latest = max(eligible, key=lambda record: record.published)
        return None, compatibility(anchor.fact, latest.fact), None

    same_report = [record for record in compatible if record.fact.revision_id == anchor.fact.revision_id]
    if not same_report:
        chosen, gap = preferred_candidate(compatible)
        return chosen, gap, None

    chosen, gap = preferred_candidate(same_report)
    if chosen is None:
        return None, gap, None
    earlier_direct = [
        record for record in compatible if record.direct
        and record.fact.revision_id != anchor.fact.revision_id
        and record.published < anchor.published
    ]
    prior, _ = preferred_candidate(earlier_direct)
    revised = prior if prior and normalized(prior.fact) != normalized(chosen.fact) else None
    return chosen, None, revised


def current_gap(anchor: CitedFact, records: list[CitedFact], period: Period) -> str | None:
    if normalized(anchor.fact) is None:
        return "unit_mismatch"
    same_revision = [
        record for record in records if record.matches(period)
        and record.fact.metric == anchor.fact.metric
        and record.fact.revision_id == anchor.fact.revision_id
    ]
    if len({normalized(record.fact) for record in same_revision}) > 1:
        return "conflicting_evidence"
    if anchor.direct:
        compatible = [
            record for record in records if record.matches(period) and record.direct
            and record.fact.metric == anchor.fact.metric
            and compatibility(anchor.fact, record.fact) is None
        ]
        if len({normalized(record.fact) for record in compatible}) > 1:
            return "conflicting_evidence"
    return None


def relative_growth(current: Decimal, baseline: Decimal) -> Decimal | None:
    if baseline <= 0:
        return None
    with localcontext() as context:
        context.prec = 50
        return (current - baseline) / baseline * Decimal("100")


def round_percentage(value: Decimal) -> str:
    with localcontext() as context:
        context.prec = 50
        return decimal_text(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate(row: HistoricalMetric, current: Decimal, baseline: Decimal):
    with localcontext() as context:
        context.prec = 50
        delta = current - baseline
        row.sign_change = (baseline < 0 < current) or (current < 0 < baseline)
        if row.scale == "percent":
            row.percentage_point_change = decimal_text(delta)
            row.formula = "current − baseline (percentage points)"
            if row.metric == "operating_margin":
                row.material_change = abs(delta) >= Decimal("1")
            return
        row.absolute_change = decimal_text(delta)
        if baseline <= 0:
            row.growth_gap_reason = "nonpositive_baseline"
            row.formula = "current − baseline"
            return
        relative = relative_growth(current, baseline)
        row.growth_percent = round_percentage(relative)
        row.formula = "(current − baseline) ÷ baseline × 100"
        if row.metric in MATERIAL_METRICS:
            row.material_change = abs(relative) >= Decimal("5")


def matched_period(expected: Period, records: list[CitedFact]) -> Period:
    candidates = {
        Period(record.fact.period_start, record.fact.period_end, record.fact.period_type)
        for record in records
        if record.fact.period_type == expected.kind
        and abs((record.fact.period_start - expected.start).days) <= 14
        and abs((record.fact.period_end - expected.end).days) <= 14
    }
    return min(candidates, key=lambda period: (
        abs((period.end - expected.end).days) + abs((period.start - expected.start).days),
        period.start, period.end,
    ), default=expected)


def historical_report(
    issuer_id: str, selected: Period, mode: Literal["yoy", "qoq"],
    records: list[CitedFact], cutoff: datetime,
) -> HistoricalReport:
    if mode == "qoq" and selected.kind != "quarter":
        raise ValueError("Quarter-over-quarter comparison requires a three-month reporting period.")
    baseline_period = matched_period(selected.shift(-12 if mode == "yoy" else -3), records)
    trend_periods = [matched_period(selected.shift(-PERIOD_MONTHS[selected.kind] * step), records) for step in (3, 2, 1)] + [selected]
    current = current_revision(records, selected)
    rows = []
    active_metrics = {}
    for record in current:
        active_metrics.setdefault(record.fact.metric, record)

    for metric, anchor in active_metrics.items():
        value = normalized(anchor.fact)
        row = HistoricalMetric(
            metric=metric, current=anchor.fact, scale=value[1] if value else anchor.fact.scale,
            current_value=decimal_text(value[0]) if value else None, trend=[],
        )
        gap = current_gap(anchor, records, selected)
        row.current_gap_reason = gap
        if gap:
            row.current_value = None
        base, base_gap, revised = comparator(anchor, records, baseline_period)
        row.gap_reason = gap or base_gap
        if base:
            row.baseline = base.fact
            base_value = normalized(base.fact)
            row.baseline_value = decimal_text(base_value[0])
            row.prior_reported = revised.fact if revised else None
            if not row.gap_reason and value:
                calculate(row, value[0], base_value[0])

        for period in trend_periods:
            if period == selected:
                point, point_gap = anchor, gap
            else:
                point, point_gap, _ = comparator(anchor, records, period)
            point_value = normalized(point.fact) if point else None
            row.trend.append(HistoricalTrendPoint(
                **period.output().model_dump(),
                value=decimal_text(point_value[0]) if point_value and not point_gap else None,
                source=point.fact if point else None, gap_reason=point_gap,
            ))
        rows.append(row)

    return HistoricalReport(
        issuer_id=issuer_id, selected_period=selected.output(), baseline_period=baseline_period.output(),
        baseline_mode=mode, evidence_cutoff=cutoff, rows=rows,
    )


def load_history(
    db: Session, issuer_id: str, selected: Period, mode: Literal["yoy", "qoq"],
    source_mode: str, cutoff: datetime,
) -> HistoricalReport:
    ends = {
        selected.shift(-12 if mode == "yoy" else -3).end,
        *(selected.shift(-PERIOD_MONTHS[selected.kind] * step).end for step in range(4)),
    }
    statement = (
        select(Fact, EvidenceRevision, Filing)
        .join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id)
        .join(Filing, EvidenceRevision.filing_id == Filing.id)
        .where(Filing.issuer_id == issuer_id, EvidenceRevision.source_mode == source_mode,
               Fact.period_end.between(min(ends) - timedelta(days=14), selected.end), Fact.period_type == selected.kind)
        .order_by(Fact.id)
    )
    statement = statement.where(Filing.accepted_at <= cutoff, EvidenceRevision.fetched_at <= cutoff)
    records = [
        CitedFact(fact_output(fact, revision, filing), revision.reporting_period_end)
        for fact, revision, filing in db.execute(statement)
    ]
    return historical_report(issuer_id, selected, mode, records, cutoff)
