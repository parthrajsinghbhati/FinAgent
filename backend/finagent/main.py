from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from finagent.agent_goal import InvestigationError
from finagent.auth import Owner
from finagent.reports import owned_run, router as reports_router
from finagent.catalog import search_catalog
from finagent.config import settings
from finagent.dcf import DcfAssumptions, dcf_report
from finagent.db import get_session
from finagent.financial_facts import fact_output
from finagent.fundamentals import fundamentals_report
from finagent.valuation import valuation_report
from finagent.risk import DEFAULT_RATE, DEFAULT_WEIGHT, risk_report
from finagent.historical import Period, load_history
from finagent.intake import has_live_source, refresh_issuer
from finagent.investigations import QueueLimitError, create_run, run_output
from finagent.models import AnalysisRun, EvidenceRevision, Fact, Filing, Issuer
from finagent.peer import compare_reports, earlier_common_periods
from finagent.schemas import AnalysisRunOut, InvestigationRequest, FactOut, HistoricalReport, IssuerOut, PeerReport, PeerSubject, QuarterOut

app = FastAPI(title="FinAgent Delta", version="0.1.0")
app.include_router(reports_router)
Database = Annotated[Session, Depends(get_session)]


@app.middleware("http")
async def response_headers(request: Request, call_next):
    request.state.request_id = str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    if request.url.path.startswith(("/v1/analysis-runs", "/v1/reports")):
        response.headers["Cache-Control"] = "private, no-store"
    return response



@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    codes = {401: "unauthenticated", 404: "not_found", 409: "conflict", 422: "invalid_request",
             429: "usage_limit", 503: "service_unavailable"}
    return JSONResponse(status_code=exc.status_code, headers=exc.headers,
                        content={"detail": exc.detail, "code": codes.get(exc.status_code, "request_failed"),
                                 "request_id": getattr(request.state, "request_id", None)})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def readiness(db: Database):
    try:
        db.execute(text("SELECT 1"))
        db.execute(select(Issuer.id).limit(1))
        queue = db.execute(select(AnalysisRun.status, func.count(), func.min(AnalysisRun.created_at)).where(
            AnalysisRun.owner_id.is_not(None), AnalysisRun.status.in_(["queued", "running"])
        ).group_by(AnalysisRun.status)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or migrations pending") from exc
    now = datetime.now(timezone.utc)
    active = {status: {"count": count, "oldest_seconds": round((now - oldest).total_seconds())}
              for status, count, oldest in queue}
    return {"status": "ready", "data_mode": settings.data_mode, "investigations": active}


@app.get("/v1/issuers", response_model=list[IssuerOut])
def list_issuers(
    db: Database,
    q: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    industry: Annotated[str | None, Query(max_length=100)] = None,
    exclude: Annotated[str | None, Query(max_length=40)] = None,
):
    statement = select(Issuer).where(Issuer.catalog_active.is_(True))
    if industry:
        statement = statement.where(Issuer.industry == industry)
    if exclude:
        statement = statement.where(Issuer.id != exclude)
    issuers = list(db.scalars(statement).all())
    matches = search_catalog(issuers, q, limit)
    return [
        IssuerOut.model_validate(issuer).model_copy(update={
            "live_data_available": settings.data_mode == "live" and has_live_source(issuer),
        })
        for issuer in matches
    ]


@app.get("/v1/catalog")
def catalog_summary(db: Database):
    count, checked_at = db.execute(
        select(func.count(), func.max(Issuer.catalog_synced_at)).where(Issuer.catalog_active.is_(True))
    ).one()
    return {"count": count, "checked_at": checked_at, "data_mode": settings.data_mode}


@app.get("/v1/issuers/{issuer_id}", response_model=IssuerOut)
def get_issuer(issuer_id: str, db: Database):
    issuer = db.get(Issuer, issuer_id)
    if issuer is None:
        raise HTTPException(status_code=404, detail="Issuer not found")
    return IssuerOut.model_validate(issuer).model_copy(update={"live_data_available": settings.data_mode == "live" and has_live_source(issuer)})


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
    return [fact_output(fact, revision, filing) for fact in facts]


@app.get("/v1/issuers/{issuer_id}/periods/{period_end}/historical", response_model=HistoricalReport)
def issuer_historical(
    issuer_id: str,
    period_end: date,
    db: Database,
    response: Response,
    period_start: date | None = None,
    baseline: Literal["yoy", "qoq"] = "yoy",
):
    # This endpoint also works directly for an issuer whose filings have not
    # yet been indexed. Cache-backed intake is shared with the company page.
    periods = list_periods(issuer_id, db, response)
    selected = requested_period(periods, period_end, period_start)
    try:
        if baseline == "qoq" and selected.kind != "quarter":
            raise ValueError("Quarter-over-quarter comparison requires a three-month reporting period.")
        report = load_history(db, issuer_id, selected, baseline, settings.data_mode, datetime.now(timezone.utc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not report.rows:
        raise HTTPException(status_code=404, detail="No eligible facts for the selected period.")
    return report

def requested_period(periods: list[QuarterOut], period_end: date, period_start: date | None) -> Period:
    matches = [
        period for period in periods if period.period_end == period_end
        and (period_start is None or period.period_start == period_start)
    ]
    if not matches:
        raise HTTPException(status_code=404, detail="The requested reporting period is not indexed.")
    if len(matches) != 1:
        raise HTTPException(status_code=422, detail="Specify the reporting period start date.")
    match = matches[0]
    try:
        return Period.from_dates(match.period_start, match.period_end, match.period_type)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def peer_subject(issuer: Issuer, source_response: Response, has_period: bool) -> PeerSubject:
    checked_at = source_response.headers.get("X-Intake-Checked-At")
    return PeerSubject(
        issuer_id=issuer.id, name=issuer.name, nse_symbol=issuer.nse_symbol, industry=issuer.industry,
        intake_status=source_response.headers.get("X-Intake-Status", "unavailable"),
        checked_at=datetime.fromisoformat(checked_at) if checked_at else None,
        intake_message=source_response.headers.get("X-Intake-Message"),
        has_selected_period=has_period,
    )


@app.get("/v1/issuers/{issuer_id}/periods/{period_end}/fundamentals")
def issuer_fundamentals(issuer_id: str, period_end: date, db: Database, response: Response,
                        period_start: date | None = None):
    periods = list_periods(issuer_id, db, response)
    selected = requested_period(periods, period_end, period_start)
    issuer = db.get(Issuer, issuer_id)
    fixture_facts = period_facts(issuer_id, selected.end, db, period_start=selected.start) if settings.data_mode == "fixture" else ()
    return fundamentals_report(db, issuer, selected.start, selected.end, fixture_facts=fixture_facts)


@app.get("/v1/issuers/{issuer_id}/periods/{period_end}/valuation")
def issuer_valuation(issuer_id: str, period_end: date, db: Database, response: Response,
                     period_start: date | None = None, peer_issuer_id: str | None = None,
                     price_date: date | None = None):
    if peer_issuer_id == issuer_id:
        raise HTTPException(status_code=422, detail="Choose two distinct companies.")
    periods = list_periods(issuer_id, db, response)
    selected = requested_period(periods, period_end, period_start)
    issuer = db.get(Issuer, issuer_id)
    peer = db.get(Issuer, peer_issuer_id) if peer_issuer_id else None
    if peer_issuer_id and not peer:
        raise HTTPException(status_code=404, detail="Peer issuer not found.")
    if peer:
        list_periods(peer.id, db, Response())
    try:
        report = valuation_report(db, issuer, peer, selected.start, selected.end, price_date)
        db.commit()
        return report
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/issuers/{issuer_id}/risk")
def issuer_risk(
    issuer_id: str, db: Database, end: date | None = None,
    peer_issuer_id: Annotated[str | None, Query(max_length=40)] = None,
    days: Literal["45", "90"] = "45",
    weight: Annotated[Decimal, Query(ge=0, le=100, decimal_places=4)] = DEFAULT_WEIGHT,
    rate: Annotated[Decimal, Query(ge=0, le=25, decimal_places=4)] = DEFAULT_RATE,
):
    if peer_issuer_id == issuer_id:
        raise HTTPException(status_code=422, detail="Choose two distinct companies.")
    issuer = db.get(Issuer, issuer_id)
    peer = db.get(Issuer, peer_issuer_id) if peer_issuer_id else None
    if not issuer or (peer_issuer_id and not peer):
        raise HTTPException(status_code=404, detail="Issuer not found.")
    try:
        return risk_report(db, issuer, peer, end, int(days), weight, rate)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/issuers/{issuer_id}/periods/{period_end}/dcf")
def issuer_dcf(issuer_id: str, period_end: date, db: Database, response: Response,
               assumptions: Annotated[DcfAssumptions, Depends()],
               period_start: date | None = None, peer_issuer_id: str | None = None,
               price_date: date | None = None):
    if issuer_id == peer_issuer_id:
        raise HTTPException(status_code=422, detail="Choose two distinct companies.")
    selected = requested_period(list_periods(issuer_id, db, response), period_end, period_start)
    issuer = db.get(Issuer, issuer_id)
    peer = db.get(Issuer, peer_issuer_id) if peer_issuer_id else None
    if peer_issuer_id and not peer:
        raise HTTPException(status_code=404, detail="Peer issuer not found.")
    if peer:
        list_periods(peer.id, db, Response())
    try:
        report = dcf_report(db, issuer, peer, selected.start, selected.end, price_date, assumptions)
        db.commit()
        return report
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/v1/issuers/{issuer_id}/periods/{period_end}/peer", response_model=PeerReport)
def issuer_peer(
    issuer_id: str,
    period_end: date,
    db: Database,
    peer_issuer_id: Annotated[str, Query(max_length=40)],
    period_start: date | None = None,
):
    if issuer_id == peer_issuer_id:
        raise HTTPException(status_code=422, detail="Choose two distinct companies.")
    primary_issuer, peer_issuer = db.get(Issuer, issuer_id), db.get(Issuer, peer_issuer_id)
    if primary_issuer is None or peer_issuer is None:
        raise HTTPException(status_code=404, detail="Issuer not found.")

    primary_response, peer_response = Response(), Response()
    primary_periods = list_periods(issuer_id, db, primary_response)
    selected = requested_period(primary_periods, period_end, period_start)
    peer_periods = list_periods(peer_issuer_id, db, peer_response)
    cutoff = datetime.now(timezone.utc)
    primary_history = load_history(db, issuer_id, selected, "yoy", settings.data_mode, cutoff)
    peer_history = load_history(db, peer_issuer_id, selected, "yoy", settings.data_mode, cutoff)
    if not primary_history.rows:
        raise HTTPException(status_code=404, detail="No eligible facts for the selected period.")

    peer_gap = None
    if not peer_history.rows:
        exact = any(
            period.period_start == selected.start and period.period_end == selected.end
            and period.period_type == selected.kind for period in peer_periods
        )
        peer_gap = "period_mismatch" if not exact and any(period.period_end == selected.end for period in peer_periods) else "missing_period"
    common = earlier_common_periods(primary_periods, peer_periods, selected.output())
    return PeerReport(
        primary=peer_subject(primary_issuer, primary_response, True),
        peer=peer_subject(peer_issuer, peer_response, bool(peer_history.rows)),
        selected_period=selected.output(), prior_year_period=selected.shift(-12).output(),
        earlier_common_periods=common, evidence_cutoff=cutoff,
        rows=compare_reports(primary_history, peer_history, peer_period_gap=peer_gap),
    )


@app.post("/v1/analysis-runs", response_model=AnalysisRunOut, status_code=202)
def start_analysis(
    goal: InvestigationRequest, db: Database, owner: Owner,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
):
    if db.get(Issuer, goal.primary_issuer_id) is None or (
        goal.peer_issuer_id and db.get(Issuer, goal.peer_issuer_id) is None
    ):
        raise HTTPException(status_code=404, detail="Issuer not found.")
    try:
        run, created = create_run(db, goal, idempotency_key, owner)
    except InvestigationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except QueueLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    output = run_output(run)
    db.commit()
    return output


@app.get("/v1/analysis-runs/{run_id}", response_model=AnalysisRunOut)
def analysis_status(run_id: str, db: Database, owner: Owner):
    return run_output(owned_run(db, owner, run_id))
