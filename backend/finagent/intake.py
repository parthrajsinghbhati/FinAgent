"""Cache-aware live intake and immutable evidence persistence."""

import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from finagent.config import settings
from finagent.edgar import EdgarClient
from finagent.evidence import DownloadedResult, IntakeError
from finagent.models import EvidenceRevision, Fact, Filing, Issuer, IssuerIntakeState

from finagent.us_scope import SEC_CONTACT, SOURCE_MODE, us_issuer_id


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
        "source_mode": SOURCE_MODE,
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
            "currency": "USD",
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


def intake_is_fresh(state: IssuerIntakeState | None) -> bool:
    if state is None:
        return False
    ttl = timedelta(hours=12) if state.status == "ok" else timedelta(minutes=5)
    return datetime.now(timezone.utc) - state.checked_at < ttl


def refresh_issuer(db: Session, issuer_id: str) -> Issuer:
    if not us_issuer_id(issuer_id):
        raise IntakeError("Unknown U.S. issuer.")
    cik = issuer_id.removeprefix("issuer_us_")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:issuer_id))"), {"issuer_id": issuer_id})
    issuer = db.get(Issuer, issuer_id)
    state = db.get(IssuerIntakeState, issuer_id)
    if issuer is not None and intake_is_fresh(state):
        if state.status == "unavailable":
            exists = db.scalar(select(Filing.id).where(Filing.issuer_id == issuer_id).limit(1))
            if exists is None:
                raise IntakeError(state.error or "SEC data is unavailable.")
        return issuer

    try:
        with EdgarClient(settings.sec_user_agent or SEC_CONTACT) as client:
            submissions = client.submissions(cik)
            if issuer is None:
                tickers = submissions.get("tickers") or []
                if not tickers or not submissions.get("name"):
                    raise IntakeError("The SEC issuer has no listed ticker.")
                issuer = Issuer(id=issuer_id, cik=cik, symbol=tickers[0][:20], name=submissions["name"][:150])
                db.add(issuer)
                db.flush()
            results = client.discover(cik, submissions)
        checked_at = datetime.now(timezone.utc)
        for result in results:
            save_result(db, issuer, result, checked_at)
        status, error = "ok", None
    except IntakeError as exc:
        if issuer is None or not db.scalar(select(Filing.id).where(Filing.issuer_id == issuer_id).limit(1)):
            raise
        checked_at = datetime.now(timezone.utc)
        status, error = "unavailable", str(exc)

    values = {"issuer_id": issuer_id, "checked_at": checked_at, "status": status, "error": error}
    db.execute(insert(IssuerIntakeState).values(**values).on_conflict_do_update(
        index_elements=["issuer_id"],
        set_={"checked_at": checked_at, "status": status, "error": error},
    ))
    db.flush()
    return issuer
