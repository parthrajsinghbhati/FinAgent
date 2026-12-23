"""Validate stored facts against the immutable original filing and target."""

import hashlib
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from finagent.financial_facts import fact_output
from finagent.infosys import parse_infosys
from finagent.models import EvidenceRevision, Fact, Filing, Issuer
from finagent.nse_xbrl import parse_financial_xbrl

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "infosys-revenue.json"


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


def _fixture_matches(fact: Fact, revision: EvidenceRevision, filing: Filing):
    raw = revision.raw_document or FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != revision.content_hash:
        return False
    data = json.loads(raw)
    return (
        data["issuer_id"] == filing.issuer_id and data["accession"] == filing.accession
        and data["exhibit"] == filing.exhibit and data["official_url"] == filing.official_url
        and fact.metric == "revenue_from_operations" and fact.scale == "crore"
        and fact.currency == "INR" and fact.basis == "Ind AS" and fact.scope == "consolidated"
        and fact.period_type == "quarter"
        and any(
            item["period_start"] == fact.period_start.isoformat()
            and item["period_end"] == fact.period_end.isoformat()
            and Decimal(item["value"]) == fact.value
            and item.get("locator", "PRD demonstration: consolidated revenue from operations") == fact.locator
            for item in data["facts"]
        )
    )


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

    if revision.source_mode == "fixture":
        verified = _fixture_matches(fact, revision, filing)
    else:
        if not revision.raw_document or hashlib.sha256(revision.raw_document).hexdigest() != revision.content_hash:
            return None, "source_hash_mismatch"
        cache_key = (revision.id, fact.scope)
        if cache_key not in parsed:
            if filing.provider == "edgar":
                parsed[cache_key] = parse_infosys(revision.raw_document)
            elif filing.provider == "nse" and issuer.isin and revision.reporting_period_end:
                parsed[cache_key] = parse_financial_xbrl(
                    revision.raw_document, filing.document_url or filing.official_url,
                    issuer.nse_symbol, issuer.isin, revision.reporting_period_end, fact.scope,
                )
            else:
                parsed[cache_key] = None
        result = parsed[cache_key]
        verified = fact.currency == "INR" and result is not None and any(
            observation.metric == fact.metric
            and observation.period_start == fact.period_start and observation.period_end == fact.period_end
            and observation.value == fact.value and observation.scale == fact.scale
            and observation.basis == fact.basis and observation.scope == fact.scope
            and observation.period_type == fact.period_type and observation.definition == fact.definition
            and observation.locator == fact.locator and observation.raw_value == fact.raw_value
            for observation in result.observations
        )
    if not verified:
        return None, "source_fact_mismatch"
    return fact_output(fact, revision, filing).model_dump(mode="json"), None
