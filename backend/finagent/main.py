from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from finagent.agent_goal import InvestigationError
from finagent.auth import Owner
from finagent.db import get_session
from finagent.investigations import QueueLimitError, create_run, run_output
from finagent.models import AnalysisRun, Issuer
from finagent.reports import owned_run, router as reports_router
from finagent.schemas import AnalysisRunOut, InvestigationRequest
from finagent.us_scope import SOURCE_MODE, us_issuer_id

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
            AnalysisRun.source_mode == SOURCE_MODE, AnalysisRun.owner_id.is_not(None), AnalysisRun.status.in_(["queued", "running"])
        ).group_by(AnalysisRun.status)).all()
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable or migrations pending") from exc
    now = datetime.now(timezone.utc)
    active = {status: {"count": count, "oldest_seconds": round((now - oldest).total_seconds())}
              for status, count, oldest in queue}
    return {"status": "ready", "data_mode": SOURCE_MODE, "investigations": active}


@app.post("/v1/analysis-runs", response_model=AnalysisRunOut, status_code=202)
def start_analysis(
    goal: InvestigationRequest, db: Database, owner: Owner,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
):
    if not us_issuer_id(goal.primary_issuer_id) or (
        goal.peer_issuer_id and not us_issuer_id(goal.peer_issuer_id)
    ):
        raise HTTPException(status_code=404, detail="U.S. issuer not found.")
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
