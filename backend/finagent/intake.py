"""Cache-aware live intake and immutable evidence persistence."""

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from finagent.config import settings
from finagent.edgar import EdgarClient
from finagent.evidence import DownloadedResult, IntakeError
from finagent.nse import NseClient
from finagent.models import EvidenceRevision, Fact, Filing, Issuer, IssuerIntakeState

SUPPORTED_ISSUER = "issuer_infosys"


def save_result(db: Session, issuer: Issuer, result: DownloadedResult, fetched_at: datetime) -> None:
    filing_insert = insert(Filing).values(
        issuer_id=issuer.id,
        accession=result.filing.accession,
        exhibit=result.exhibit,
        official_url=result.url,
        provider=result.provider,
        document_url=result.document_url,
        form=result.filing.form,
        accepted_at=result.filing.accepted_at,
    )
    db.execute(filing_insert.on_conflict_do_update(
        index_elements=["issuer_id", "accession", "exhibit"],
        set_={"form": filing_insert.excluded.form, "accepted_at": filing_insert.excluded.accepted_at},
        where=Filing.accepted_at.is_(None),
    ))
    filing_id = db.scalar(select(Filing.id).where(
        Filing.issuer_id == issuer.id,
        Filing.accession == result.filing.accession,
        Filing.exhibit == result.exhibit,
    ))
    revision_key = {
        "filing_id": filing_id,
        "content_hash": hashlib.sha256(result.raw).hexdigest(),
        "parser_version": result.parser_version,
        "source_mode": "live",
    }
    db.execute(insert(EvidenceRevision).values(
        **revision_key,
        fetched_at=fetched_at,
        raw_document=result.raw,
        reporting_period_end=result.parsed.period_end,
    ).on_conflict_do_nothing())
    revision_id = db.scalar(select(EvidenceRevision.id).filter_by(**revision_key))
    db.execute(insert(Fact).values([
        {
            "revision_id": revision_id,
            "metric": observation.metric,
            "period_start": observation.period_start,
            "period_end": observation.period_end,
            "period_type": observation.period_type,
            "value": observation.value,
            "currency": "INR",
            "scale": observation.scale,
            "basis": observation.basis,
            "scope": observation.scope,
            "locator": observation.locator,
            "row_label": observation.row_label,
            "raw_value": observation.raw_value,
            "definition": observation.definition,
        }
        for observation in result.parsed.observations
    ]).on_conflict_do_nothing())


def has_live_source(issuer: Issuer) -> bool:
    return (issuer.id == SUPPORTED_ISSUER and issuer.cik is not None) or (
        issuer.catalog_active and issuer.isin is not None and issuer.market_segment in {"equities", "reitsinvits"}
    )


def intake_is_fresh(state: IssuerIntakeState | None) -> bool:
    if state is None:
        return False
    ttl = timedelta(hours=12) if state.status == "ok" else timedelta(minutes=5)
    return datetime.now(timezone.utc) - state.checked_at < ttl


def refresh_issuer(db: Session, issuer: Issuer, *, force: bool = False) -> IssuerIntakeState | None:
    if not has_live_source(issuer):
        return None
    state = db.get(IssuerIntakeState, issuer.id)
    if not force and intake_is_fresh(state):
        return state
    # Serialize refreshes across API processes and recheck after the lock.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:issuer_id))"), {"issuer_id": issuer.id})
    state = db.get(IssuerIntakeState, issuer.id, populate_existing=True)
    if not force and intake_is_fresh(state):
        return state

    try:
        warning = None
        if issuer.id == SUPPORTED_ISSUER and issuer.cik:
            # Preserve the verified SEC pathway; use the same NSE source as
            # other constituents if the SEC source is temporarily unavailable.
            try:
                with EdgarClient(settings.sec_user_agent) as client:
                    results = client.discover_infosys(issuer.cik)
            except IntakeError:
                if issuer.isin is None:
                    raise
                with NseClient() as client:
                    results = client.discover(issuer.nse_symbol, issuer.isin, issuer.market_segment)
                    warning = client.warning
        else:
            with NseClient() as client:
                results = client.discover(issuer.nse_symbol, issuer.isin, issuer.market_segment)
                warning = client.warning
        checked_at = datetime.now(timezone.utc)
        for result in results:
            save_result(db, issuer, result, checked_at)
        status, error = ("partial", warning) if warning else ("ok", None)
    except IntakeError as exc:
        checked_at = datetime.now(timezone.utc)
        status, error = "unavailable", str(exc)

    values = {"issuer_id": issuer.id, "checked_at": checked_at, "status": status, "error": error}
    db.execute(insert(IssuerIntakeState).values(**values).on_conflict_do_update(
        index_elements=["issuer_id"],
        set_={"checked_at": checked_at, "status": status, "error": error},
    ))
    db.flush()
    return db.get(IssuerIntakeState, issuer.id, populate_existing=True)
