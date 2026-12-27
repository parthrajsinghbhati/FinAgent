"""Build a pinned investigation goal from deterministic comparison results."""

import re
from datetime import datetime, timezone
from sqlalchemy import func, select

from finagent.db import SessionLocal
from finagent.historical import Period, load_history
from finagent.evidence import IntakeError
from finagent.intake import refresh_issuer
from finagent.models import EvidenceRevision, Fact, Filing, IssuerIntakeState
from finagent.peer import compare_reports
from finagent.schemas import InvestigationRequest
from finagent.us_scope import SOURCE_MODE
from finagent.verification import verify_candidate


class InvestigationError(Exception):
    """A safe error describing an unresolvable investigation request."""


def select_period(db, issuer_id, goal, cutoff, source_mode):
    statement = (
        select(Fact.period_start, Fact.period_end, Fact.period_type)
        .join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id)
        .join(Filing, EvidenceRevision.filing_id == Filing.id)
        .where(Filing.issuer_id == issuer_id, EvidenceRevision.source_mode == source_mode, Fact.period_type.in_(["annual", "quarter"]),
               EvidenceRevision.reporting_period_end == Fact.period_end)
        .group_by(Fact.period_start, Fact.period_end, Fact.period_type)
        .order_by(Fact.period_end.desc(), func.count(Fact.id).desc(), Fact.period_start.desc())
    )
    statement = statement.where(Filing.accepted_at <= cutoff, EvidenceRevision.fetched_at <= cutoff)
    if goal.period_end:
        statement = statement.where(Fact.period_end == goal.period_end)
    if goal.period_start:
        statement = statement.where(Fact.period_start == goal.period_start)
    selected = db.execute(statement.limit(1)).one_or_none()
    if selected is None:
        raise InvestigationError("No indexed evidence for the requested primary reporting period.")
    return Period.from_dates(*selected)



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


def question_statement_evidence(db, issuers, period, question, pinned_ids):
    topics = [(section, metrics) for pattern, section, metrics in STATEMENT_TOPICS if pattern.search(question)]
    if not topics:
        return []
    evidence = []
    parsed = {}
    for issuer in issuers:
        facts = db.scalars(
            select(Fact).join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id).join(Filing)
            .where(Filing.issuer_id == issuer.id, Fact.revision_id.in_(pinned_ids), Fact.period_end == period.end)
            .order_by(Filing.accepted_at.desc(), Fact.period_start, Fact.id)
        )
        by_metric = {}
        for fact in facts:
            by_metric.setdefault(fact.metric, fact)
        for section, metrics in topics:
            for metric in metrics:
                fact = by_metric.get(metric)
                if not fact:
                    continue
                target = {"issuer_id": issuer.id, "metric": metric, "expected_id": fact.id,
                          "start": fact.period_start.isoformat(), "end": fact.period_end.isoformat(),
                          "period_type": fact.period_type}
                source, _ = verify_candidate(db, target, fact.id, pinned_ids, parsed)
                if source:
                    evidence.append({**source, "symbol": issuer.symbol, "section": section,
                                     "citation_id": f"statement-{len(evidence) + 1}"})
    return evidence


def prepare_goal(request: dict, source_mode: str) -> dict:
    goal = InvestigationRequest.model_validate(request)
    issuer_ids = [goal.primary_issuer_id] + ([goal.peer_issuer_id] if goal.peer_issuer_id else [])
    with SessionLocal.begin() as db:
        if source_mode != SOURCE_MODE:
            raise InvestigationError("This investigation is outside the U.S. workspace.")
        issuers_by_id = {}
        intake = []
        for identifier in sorted(issuer_ids):
            try:
                issuer = refresh_issuer(db, identifier)
            except IntakeError as exc:
                raise InvestigationError(str(exc)) from exc
            issuers_by_id[identifier] = issuer
            state = db.get(IssuerIntakeState, issuer.id)
            intake.append({"issuer_id": issuer.id, "status": state.status, "message": state.error})
        issuers = [issuers_by_id[identifier] for identifier in issuer_ids]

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
            plan_rows(history, issuer.id, issuer.symbol, targets, recipes)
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
                    "symbol": peer.symbol, "metric": metric, "slot": "current",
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
                        "metric": row.metric, "label": f"{issuers[0].symbol} − {issuers[1].symbol} difference",
                        "kind": "peer_spread", "value": row.spread, "scale": row.spread_scale,
                        "requires": current_keys, "formula": "primary − peer",
                    })
                if row.growth_spread_pp is not None:
                    recipes.append({
                        "metric": row.metric, "label": f"{issuers[0].symbol} − {issuers[1].symbol} YoY spread",
                        "kind": "peer_spread", "value": row.growth_spread_pp, "scale": "percentage_points",
                        "requires": current_keys + [f"{issuer.id}:{row.metric}:baseline" for issuer in issuers],
                        "formula": "primary YoY − peer YoY (unrounded rates)",
                    })

        # Every published fact must come from the run's pinned source versions.
        ends = {period.end, *(datetime.fromisoformat(target["end"]).date() for target in targets)}
        statement = (
            select(EvidenceRevision.id, Filing.issuer_id, EvidenceRevision.reporting_period_end, Filing.accepted_at)
            .join(Filing, EvidenceRevision.filing_id == Filing.id)
            .join(Fact, Fact.revision_id == EvidenceRevision.id)
            .where(Filing.issuer_id.in_(issuer_ids), EvidenceRevision.source_mode == source_mode, Fact.period_end.in_(ends))
            .distinct().order_by(Filing.accepted_at.desc().nulls_last(), EvidenceRevision.id.desc())
        )
        statement = statement.where(Filing.accepted_at <= cutoff, EvidenceRevision.fetched_at <= cutoff)
        pinned = list(db.execute(statement))
        narrative = []
        for identifier in issuer_ids:
            exact_revisions = [
                row.id for row in pinned if row.issuer_id == identifier and row.reporting_period_end == period.end
            ]
            narrative.extend(exact_revisions[:3])
        pinned_ids = [row.id for row in pinned]
        statement_evidence = question_statement_evidence(db, issuers, period, goal.question, pinned_ids)
        return {
            "cutoff": cutoff.isoformat(), "selected_period": period.output().model_dump(mode="json"),
            "issuer_ids": issuer_ids, "symbols": {issuer.id: issuer.symbol for issuer in issuers},
            "pinned_revision_ids": pinned_ids, "narrative_revision_ids": narrative, "statement_evidence": statement_evidence,
            "targets": targets, "recipes": recipes, "intake": intake, "comparison_gaps": comparison_gaps,
        }
