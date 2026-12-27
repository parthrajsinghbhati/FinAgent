"""Validate stored facts against the immutable original filing and target."""

import hashlib
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from finagent.financial_facts import fact_output
from finagent.edgar import parse_company_facts
from finagent.models import EvidenceRevision, Fact, Filing, Issuer
from finagent.us_scope import SOURCE_MODE, us_issuer_id


def fact_candidates(db: Session, targets: list[dict], revision_ids: list[int], *, exact: bool) -> dict[str, int | None]:
    """Initial candidate retrieval uses metric relevance, then exact windows on retry."""

    candidates = {}
    for target in targets:
        statement = (
            select(Fact.id)
            .join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id)
            .join(Filing, EvidenceRevision.filing_id == Filing.id)
            .where(Filing.issuer_id == target["issuer_id"], Fact.metric == target["metric"],
                   Fact.revision_id.in_(revision_ids))
        )
        if exact:
            statement = statement.where(
                Fact.period_start == date.fromisoformat(target["start"]),
                Fact.period_end == date.fromisoformat(target["end"]),
                Fact.period_type == target["period_type"],
            )
            if target["expected_id"] is not None:
                statement = statement.order_by((Fact.id == target["expected_id"]).desc())
        statement = statement.order_by(Filing.accepted_at.desc().nulls_last(), Fact.period_end.desc(), Fact.id.desc()).limit(1)
        candidates[target["key"]] = db.scalar(statement)
    return candidates


def verify_candidate(
    db: Session, target: dict, candidate_id: int | None, revision_ids: list[int], parsed: dict,
) -> tuple[dict | None, str | None]:
    if candidate_id is None:
        return None, target.get("known_gap") or "no_candidate"
    record = db.execute(
        select(Fact, EvidenceRevision, Filing, Issuer)
        .join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id)
        .join(Filing, EvidenceRevision.filing_id == Filing.id)
        .join(Issuer, Filing.issuer_id == Issuer.id)
        .where(Fact.id == candidate_id)
    ).one_or_none()
    if record is None:
        return None, "no_candidate"
    fact, revision, filing, issuer = record
    if revision.id not in revision_ids or issuer.id != target["issuer_id"]:
        return None, "outside_pinned_evidence"
    if fact.metric != target["metric"]:
        return None, "metric_mismatch"
    if (fact.period_start.isoformat(), fact.period_end.isoformat(), fact.period_type) != (
        target["start"], target["end"], target["period_type"],
    ):
        return None, "period_mismatch"
    if target["expected_id"] is None:
        # The deterministic comparison rejected every usable candidate for this slot.
        return None, target.get("known_gap") or "comparison_gap"
    if fact.id != target["expected_id"]:
        return None, "different_comparison_revision"

    if revision.source_mode != SOURCE_MODE or filing.provider != "edgar" or fact.currency != "USD" or not us_issuer_id(issuer.id):
        return None, "outside_pinned_evidence"
    if revision.id not in parsed:
        parsed[revision.id] = (
            parse_company_facts(revision.raw_document, issuer.cik, filing.accession)
            if revision.raw_document and hashlib.sha256(revision.raw_document).hexdigest() == revision.content_hash
            else None
        )
    result = parsed[revision.id]
    if not result or not any(
        observation.metric == fact.metric
        and observation.period_start == fact.period_start and observation.period_end == fact.period_end
        and observation.value == fact.value and observation.scale == fact.scale
        and observation.basis == fact.basis and observation.scope == fact.scope
        and observation.period_type == fact.period_type and observation.definition == fact.definition
        and observation.locator == fact.locator and observation.raw_value == fact.raw_value
        for observation in result.observations
    ):
        return None, "source_fact_mismatch"
    return fact_output(fact, revision, filing).model_dump(mode="json"), None
