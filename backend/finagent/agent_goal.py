"""Build a pinned investigation goal from deterministic comparison results."""

import re
from datetime import datetime, timezone
from sqlalchemy import select

from finagent.db import SessionLocal
from finagent.historical import Period, load_history
from finagent.intake import refresh_issuer
from finagent.models import EvidenceRevision, Fact, Filing, Issuer
from finagent.peer import compare_reports
from finagent.schemas import InvestigationRequest
from finagent.statements import load_statement_groups


class InvestigationError(Exception):
    """A safe error describing an unresolvable investigation request."""


def select_period(db, issuer_id, goal, cutoff, source_mode):
    statement = (
        select(Fact.period_start, Fact.period_end, Fact.period_type)
        .join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id)
        .join(Filing, EvidenceRevision.filing_id == Filing.id)
        .where(Filing.issuer_id == issuer_id, EvidenceRevision.source_mode == source_mode)
        .distinct().order_by(Fact.period_end.desc(), Fact.period_start.desc())
    )
    if source_mode == "live":
        statement = statement.where(Filing.accepted_at <= cutoff, EvidenceRevision.fetched_at <= cutoff)
    if goal.period_end:
        statement = statement.where(Fact.period_end == goal.period_end)
    if goal.period_start:
        statement = statement.where(Fact.period_start == goal.period_start)
    periods = db.execute(statement).all()
    if not periods:
        raise InvestigationError("No indexed evidence for the requested primary reporting period.")
    if goal.period_end and len(periods) != 1:
        raise InvestigationError("Specify the exact reporting period start date.")
    return Period.from_dates(*periods[0])


def plan_rows(report, issuer_id, symbol, targets, recipes):
    for row in report.rows:
        keys = {}
        for slot, period, source, gap in [
            ("current", report.selected_period, row.current, row.current_gap_reason),
            ("baseline", report.baseline_period, row.baseline, None if row.baseline else row.gap_reason or "missing_period"),
        ]:
            key = f"{issuer_id}:{row.metric}:{slot}"
            keys[slot] = key
            targets.append({
                "key": key, "issuer_id": issuer_id, "symbol": symbol, "metric": row.metric, "slot": slot,
                "start": period.period_start.isoformat(), "end": period.period_end.isoformat(),
                "period_type": period.period_type,
                "expected_id": source.id if source and not gap else None, "known_gap": gap,
            })
        if row.current_value is not None:
            recipes.append({"metric": row.metric, "label": f"{symbol} reported value", "kind": "level",
                            "value": row.current_value, "scale": row.scale, "requires": [keys["current"]], "formula": None})
        for name, value, scale, formula in [
            ("Absolute change", row.absolute_change, row.scale, "current − baseline"),
            ("Growth", row.growth_percent, "percent", row.formula),
            ("Margin change", row.percentage_point_change, "percentage_points", row.formula),
        ]:
            if value is not None:
                recipes.append({"metric": row.metric, "label": f"{symbol} {name.lower()}", "kind": "change",
                                "value": value, "scale": scale, "requires": list(keys.values()),
                                "formula": formula, "material_change": row.material_change})


STATEMENT_TOPICS = (
    (re.compile(r"\b(balance sheet|assets|liabilit(?:y|ies)|equity|debt|borrowings|cash equivalents)\b", re.I), "balance", (
        "total_assets", "total_liabilities", "total_equity", "cash_equivalents", "reported_total_borrowings",
        "current_borrowings", "noncurrent_borrowings",
    )),
    (re.compile(r"\b(cash[ -]flows?|capex|capital expenditures?)\b", re.I), "cash_flow", (
        "operating_cash_flow", "investing_cash_flow", "financing_cash_flow", "net_capital_cash_flow",
        "purchase_ppe", "purchase_intangibles",
    )),
    (re.compile(r"\b(income statement|profit and loss|p&l)\b", re.I), "income", (
        "revenue_from_operations", "total_income", "total_expenses", "profit_before_tax", "net_profit",
    )),
)


def question_statement_evidence(db, issuers, period, question, cutoff, pinned_ids):
    topics = [(section, metrics) for pattern, section, metrics in STATEMENT_TOPICS if pattern.search(question)]
    if not topics:
        return []
    evidence = []
    for issuer in issuers:
        groups = load_statement_groups(db, issuer, period.start, period.end, as_of=cutoff, revision_ids=pinned_ids)
        for section, metrics in topics:
            matches = [(start, group) for (kind, start, end), group in groups.items()
                       if kind == section and end == period.end and (section != "income" or start == period.start)]
            if not matches:
                continue
            _, group = min(matches, key=lambda pair: pair[0] or period.end)
            for metric in metrics:
                if metric in group:
                    source = group[metric]
                    evidence.append({**source, "symbol": issuer.nse_symbol, "section": section,
                                     "citation_id": f"statement-{len(evidence) + 1}"})
    return evidence


def prepare_goal(request: dict, source_mode: str) -> dict:
    goal = InvestigationRequest.model_validate(request)
    issuer_ids = [goal.primary_issuer_id] + ([goal.peer_issuer_id] if goal.peer_issuer_id else [])
    with SessionLocal.begin() as db:
        issuers = [db.get(Issuer, identifier) for identifier in issuer_ids]
        if any(issuer is None for issuer in issuers):
            raise InvestigationError("An issuer was not found.")
        intake = []
        for issuer in sorted(issuers, key=lambda item: item.id):
            if source_mode == "live":
                state = refresh_issuer(db, issuer)
                intake.append({"issuer_id": issuer.id, "status": state.status if state else "unsupported",
                               "message": state.error if state else "No live source configured."})
            else:
                intake.append({"issuer_id": issuer.id, "status": "fixture", "message": None})

        cutoff = datetime.now(timezone.utc)
        try:
            period = select_period(db, goal.primary_issuer_id, goal, cutoff, source_mode)
            if goal.baseline == "qoq" and period.kind != "quarter":
                raise InvestigationError("QoQ requires an actual three-month reporting period.")
        except ValueError as exc:
            raise InvestigationError(str(exc)) from exc

        histories = [
            load_history(db, issuer.id, period, goal.baseline, source_mode, cutoff) for issuer in issuers
        ]
        if not histories[0].rows:
            raise InvestigationError("No eligible primary facts.")
        targets, recipes, comparison_gaps = [], [], []
        for issuer, history in zip(issuers, histories, strict=True):
            plan_rows(history, issuer.id, issuer.nse_symbol, targets, recipes)
            comparison_gaps.extend(
                {"issuer_id": issuer.id, "metric": row.metric, "reason": row.growth_gap_reason}
                for row in history.rows if row.growth_gap_reason
            )
        metrics = {target["metric"] for target in targets if target["issuer_id"] == issuers[0].id}
        if len(histories) == 2 and not histories[1].rows:
            peer = issuers[1]
            for metric in metrics:
                targets.append({
                    "key": f"{peer.id}:{metric}:current", "issuer_id": peer.id,
                    "symbol": peer.nse_symbol, "metric": metric, "slot": "current",
                    "start": period.start.isoformat(), "end": period.end.isoformat(), "period_type": period.kind,
                    "expected_id": None, "known_gap": "missing_period",
                })
        if len(histories) == 2:
            for row in compare_reports(histories[0], histories[1]):
                if row.spread_gap_reason and row.spread_gap_reason != "per_share_context":
                    comparison_gaps.append({"metric": row.metric, "reason": row.spread_gap_reason, "slot": "peer_difference"})
                current_keys = [f"{issuer.id}:{row.metric}:current" for issuer in issuers]
                if row.spread is not None:
                    recipes.append({
                        "metric": row.metric, "label": f"{issuers[0].nse_symbol} − {issuers[1].nse_symbol} difference",
                        "kind": "peer_spread", "value": row.spread, "scale": row.spread_scale,
                        "requires": current_keys, "formula": "primary − peer",
                    })
                if row.growth_spread_pp is not None:
                    recipes.append({
                        "metric": row.metric, "label": f"{issuers[0].nse_symbol} − {issuers[1].nse_symbol} YoY spread",
                        "kind": "peer_spread", "value": row.growth_spread_pp, "scale": "percentage_points",
                        "requires": current_keys + [f"{issuer.id}:{row.metric}:baseline" for issuer in issuers],
                        "formula": "primary YoY − peer YoY (unrounded rates)",
                    })

        # Every published fact must come from the run's pinned source versions.
        ends = {period.end, period.shift(-12 if goal.baseline == "yoy" else -3).end}
        statement = (
            select(EvidenceRevision.id, Filing.issuer_id, EvidenceRevision.reporting_period_end, Filing.accepted_at)
            .join(Filing, EvidenceRevision.filing_id == Filing.id)
            .join(Fact, Fact.revision_id == EvidenceRevision.id)
            .where(Filing.issuer_id.in_(issuer_ids), EvidenceRevision.source_mode == source_mode, Fact.period_end.in_(ends))
            .distinct().order_by(Filing.accepted_at.desc().nulls_last(), EvidenceRevision.id.desc())
        )
        if source_mode == "live":
            statement = statement.where(Filing.accepted_at <= cutoff, EvidenceRevision.fetched_at <= cutoff)
        pinned = list(db.execute(statement))
        narrative = []
        for identifier in issuer_ids:
            exact_revisions = [
                row.id for row in pinned if row.issuer_id == identifier and row.reporting_period_end == period.end
            ]
            narrative.extend(exact_revisions[:3])
        pinned_ids = [row.id for row in pinned]
        statement_evidence = question_statement_evidence(db, issuers, period, goal.question, cutoff, pinned_ids) if source_mode == "live" else []
        return {
            "cutoff": cutoff.isoformat(), "selected_period": period.output().model_dump(mode="json"),
            "issuer_ids": issuer_ids, "symbols": {issuer.id: issuer.nse_symbol for issuer in issuers},
            "pinned_revision_ids": pinned_ids, "narrative_revision_ids": narrative, "statement_evidence": statement_evidence,
            "targets": targets, "recipes": recipes, "intake": intake, "comparison_gaps": comparison_gaps,
        }
