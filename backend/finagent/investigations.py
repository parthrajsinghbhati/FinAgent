"""Persist, claim and run bounded LangGraph investigations."""

import logging
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from finagent.agent_goal import InvestigationError
from finagent.agent_graph import build_graph
from finagent.config import settings
from finagent.db import SessionLocal
from finagent.models import AnalysisRun
from finagent.schemas import AnalysisRunOut, InvestigationRequest

logger = logging.getLogger(__name__)


def run_output(run: AnalysisRun) -> AnalysisRunOut:
    return AnalysisRunOut(
        id=run.id, status=run.status, progress=run.progress, created_at=run.created_at,
        updated_at=run.updated_at, trace=run.trace, report=run.result, error=run.error,
    )


def create_run(db: Session, goal: InvestigationRequest, key: str | None) -> tuple[AnalysisRun, bool]:
    request = goal.model_dump(mode="json")
    run_id = str(uuid4())
    now = datetime.now(timezone.utc)
    inserted_id = db.scalar(insert(AnalysisRun).values(
        id=run_id, idempotency_key=key, request=request, source_mode=settings.data_mode,
        status="queued", progress="queued", created_at=now, updated_at=now, trace=[],
    ).on_conflict_do_nothing(index_elements=["idempotency_key"]).returning(AnalysisRun.id))
    if inserted_id is not None:
        run = db.get(AnalysisRun, run_id)
        return run, True
    run = db.scalar(select(AnalysisRun).where(AnalysisRun.idempotency_key == key))
    if run.request != request or run.source_mode != settings.data_mode:
        raise InvestigationError("The idempotency key already belongs to a different investigation.")
    return run, False


def checkpoint_connection():
    url = make_url(settings.database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    return psycopg.connect(
        url, autocommit=True, prepare_threshold=0, row_factory=dict_row,
        options="-c search_path=langgraph",
    )


def run_analysis(run_id: str):
    with SessionLocal.begin() as db:
        claimed_id = db.scalar(
            update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == "queued")
            .values(status="running", progress="starting", updated_at=datetime.now(timezone.utc))
            .returning(AnalysisRun.id)
        )
        if claimed_id is None:
            return
        run = db.get(AnalysisRun, run_id)
        state = {"run_id": run_id, "request": run.request, "source_mode": run.source_mode, "trace": []}

    try:
        with checkpoint_connection() as connection:
            # Setup is idempotent. Serialize initial creation across workers.
            connection.execute("SELECT pg_advisory_lock(hashtext('finagent-checkpoint-setup'))")
            try:
                checkpointer = PostgresSaver(connection)
                checkpointer.setup()
            finally:
                connection.execute("SELECT pg_advisory_unlock(hashtext('finagent-checkpoint-setup'))")
            graph = build_graph(checkpointer)
            result = graph.invoke(state, {"configurable": {"thread_id": run_id}, "recursion_limit": 20})
            report = result["report"]
        with SessionLocal.begin() as db:
            db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == "running").values(
                status=report["status"], progress="finished", result=report, trace=report["trace"],
                updated_at=datetime.now(timezone.utc),
            ))
    except Exception as exc:
        logger.error("Investigation %s failed (%s)", run_id, type(exc).__name__)
        message = str(exc) if isinstance(exc, InvestigationError) else "The investigation could not finish. Try again."
        with SessionLocal.begin() as db:
            db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == "running").values(
                status="failed", progress="failed", error=message, updated_at=datetime.now(timezone.utc),
            ))
