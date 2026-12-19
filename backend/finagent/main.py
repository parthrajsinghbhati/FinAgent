from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from finagent.catalog import search_catalog
from finagent.config import settings
from finagent.db import get_session
from finagent.intake import has_live_source, refresh_issuer
from finagent.models import EvidenceRevision, Fact, Filing, Issuer
from finagent.schemas import FactOut, IssuerOut, QuarterOut

app = FastAPI(title="FinAgent Delta", version="0.1.0")
Database = Annotated[Session, Depends(get_session)]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def readiness(db: Database):
    try:
        db.execute(text("SELECT 1"))
        db.execute(select(Issuer.id).limit(1))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or migrations pending") from exc
    return {"status": "ready", "data_mode": settings.data_mode}


@app.get("/v1/issuers", response_model=list[IssuerOut])
def list_issuers(
    db: Database,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    issuers = list(db.scalars(select(Issuer).where(Issuer.catalog_active.is_(True))).all())
    matches = search_catalog(issuers, q, limit)
    return [
        IssuerOut.model_validate(issuer).model_copy(update={
            "live_data_available": has_live_source(issuer),
        })
        for issuer in matches
    ]


@app.get("/v1/catalog")
def catalog_summary(db: Database):
    count, checked_at = db.execute(
        select(func.count(), func.max(Issuer.catalog_synced_at)).where(Issuer.catalog_active.is_(True))
    ).one()
    return {"count": count, "checked_at": checked_at}


@app.get("/v1/issuers/{issuer_id}", response_model=IssuerOut)
def get_issuer(issuer_id: str, db: Database):
    issuer = db.get(Issuer, issuer_id)
    if issuer is None:
        raise HTTPException(status_code=404, detail="Issuer not found")
    return IssuerOut.model_validate(issuer).model_copy(update={"live_data_available": has_live_source(issuer)})


@app.get("/v1/issuers/{issuer_id}/quarters", response_model=list[QuarterOut])
def list_quarters(issuer_id: str, db: Database, response: Response):
    return list_periods(issuer_id, db, response, quarters_only=True)


@app.get("/v1/issuers/{issuer_id}/periods", response_model=list[QuarterOut])
def issuer_periods(issuer_id: str, db: Database, response: Response):
    return list_periods(issuer_id, db, response)


def list_periods(issuer_id: str, db: Session, response: Response, *, quarters_only: bool = False):
    issuer = db.get(Issuer, issuer_id)
    if issuer is None:
        raise HTTPException(status_code=404, detail="Issuer not found")
    if settings.data_mode == "live":
        state = refresh_issuer(db, issuer)
        if state is None:
            response.headers["X-Intake-Status"] = "unsupported"
        else:
            response.headers["X-Intake-Status"] = state.status
            response.headers["X-Intake-Checked-At"] = state.checked_at.isoformat()
            if state.error:
                response.headers["X-Intake-Message"] = state.error
        db.commit()
    else:
        response.headers["X-Intake-Status"] = "fixture"
    statement = (
        select(Fact.period_start, Fact.period_end, EvidenceRevision.source_mode, Fact.period_type)
        .join(EvidenceRevision, Fact.revision_id == EvidenceRevision.id)
        .join(Filing, EvidenceRevision.filing_id == Filing.id)
        .where(Filing.issuer_id == issuer_id, EvidenceRevision.source_mode == settings.data_mode)
        .distinct()
        .order_by(Fact.period_end.desc(), Fact.period_start.desc())
    )
    if quarters_only:
        statement = statement.where(Fact.period_type == "quarter")
    return [QuarterOut(**row._mapping) for row in db.execute(statement)]


@app.get("/v1/issuers/{issuer_id}/quarters/{quarter_end}/facts", response_model=list[FactOut])
def quarter_facts(issuer_id: str, quarter_end: date, db: Database):
    return period_facts(issuer_id, quarter_end, db, period_type="quarter")


@app.get("/v1/issuers/{issuer_id}/periods/{period_end}/facts", response_model=list[FactOut])
def issuer_period_facts(issuer_id: str, period_end: date, db: Database, period_start: date | None = None):
    return period_facts(issuer_id, period_end, db, period_start=period_start)


def period_facts(issuer_id: str, period_end: date, db: Session, *, period_start: date | None = None, period_type: str | None = None):
    if db.get(Issuer, issuer_id) is None:
        raise HTTPException(status_code=404, detail="Issuer not found")

    fact_filters = [Fact.period_end == period_end]
    if period_start is not None:
        fact_filters.append(Fact.period_start == period_start)
    if period_type is not None:
        fact_filters.append(Fact.period_type == period_type)

    # Use a single eligible revision, favoring consolidated and directly reported data.
    consolidated_revisions = select(Fact.revision_id).where(*fact_filters, Fact.scope == "consolidated")
    revision = db.scalar(
        select(EvidenceRevision)
        .join(Filing, EvidenceRevision.filing_id == Filing.id)
        .where(
            Filing.issuer_id == issuer_id,
            EvidenceRevision.source_mode == settings.data_mode,
            EvidenceRevision.id.in_(select(Fact.revision_id).where(*fact_filters)),
        )
        .order_by(
            EvidenceRevision.id.in_(consolidated_revisions).desc(),
            (EvidenceRevision.reporting_period_end == period_end).desc().nulls_last(),
            Filing.accepted_at.desc().nulls_last(),
            EvidenceRevision.id.desc(),
        )
        .limit(1)
    )
    if revision is None:
        return []
    filing = db.get(Filing, revision.filing_id)
    facts = db.scalars(select(Fact).where(
        Fact.revision_id == revision.id, *fact_filters,
    ).order_by(Fact.metric)).all()
    return [
        FactOut(
            id=fact.id, metric=fact.metric, period_start=fact.period_start,
            period_end=fact.period_end, period_type=fact.period_type, value=format(fact.value, "f"),
            currency=fact.currency, scale=fact.scale, basis=fact.basis,
            scope=fact.scope, row_label=fact.row_label, raw_value=fact.raw_value,
            definition=fact.definition, locator=fact.locator, source_mode=revision.source_mode,
            official_url=filing.official_url, provider=filing.provider, document_url=filing.document_url, accession=filing.accession,
            exhibit=filing.exhibit, revision_id=revision.id, content_hash=revision.content_hash,
        )
        for fact in facts
    ]
