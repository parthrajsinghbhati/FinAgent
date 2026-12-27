"""Persist, claim and run bounded LangGraph investigations."""

import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from finagent.agent_goal import InvestigationError
from finagent.agent_graph import build_graph
from finagent.config import settings
from finagent.db import SessionLocal
from finagent.models import AnalysisRun
from finagent.us_scope import SOURCE_MODE
from finagent.schemas import AnalysisRunOut, InvestigationRequest

logger = logging.getLogger(__name__)


class QueueLimitError(Exception):
    pass


def run_output(run: AnalysisRun) -> AnalysisRunOut:
    return AnalysisRunOut(
        id=run.id, status=run.status, progress=run.progress, created_at=run.created_at,
        updated_at=run.updated_at, trace=run.trace, report=run.result, error=run.error,
        request=run.request, attempts=run.attempts, started_at=run.started_at, finished_at=run.finished_at,
    )


def create_run(db: Session, goal: InvestigationRequest, key: str | None, owner_id: str) -> tuple[AnalysisRun, bool]:
    request = goal.model_dump(mode="json")
    # Serialize per-owner admission and replays across concurrent API processes.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(owner_id, 1))))
    if key:
        prior = db.scalar(select(AnalysisRun).where(AnalysisRun.owner_id == owner_id, AnalysisRun.idempotency_key == key))
        if prior:
            if prior.request != request or prior.source_mode != SOURCE_MODE:
                raise InvestigationError("The idempotency key already belongs to a different investigation.")
            return prior, False
    active = db.scalar(select(func.count()).select_from(AnalysisRun).where(
        AnalysisRun.owner_id == owner_id, AnalysisRun.source_mode == SOURCE_MODE, AnalysisRun.status.in_(["queued", "running"])
    ))
    if active >= settings.max_active_runs_per_user:
        raise QueueLimitError("Too many active investigations. Wait for one to finish.")
    run_id = str(uuid4())
    now = datetime.now(timezone.utc)
    inserted_id = db.scalar(insert(AnalysisRun).values(
        id=run_id, owner_id=owner_id, idempotency_key=key, request=request, source_mode=SOURCE_MODE,
        status="queued", progress="queued", created_at=now, updated_at=now, trace=[],
    ).on_conflict_do_nothing(index_elements=["owner_id", "idempotency_key"]).returning(AnalysisRun.id))
    if inserted_id is not None:
        run = db.get(AnalysisRun, run_id)
        return run, True
    run = db.scalar(select(AnalysisRun).where(AnalysisRun.owner_id == owner_id, AnalysisRun.idempotency_key == key))
    if run.request != request or run.source_mode != SOURCE_MODE:
        raise InvestigationError("The idempotency key already belongs to a different investigation.")
    return run, False


def checkpoint_connection():
    url = make_url(settings.database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    return psycopg.connect(
        url, autocommit=True, prepare_threshold=0, row_factory=dict_row,
        options="-c search_path=langgraph",
    )


MAX_ATTEMPTS = 3
QUEUE_DEADLINE = timedelta(minutes=15)


def run_analysis(run_id: str) -> bool:
    """Hold a session lock across graph execution; a crashed worker releases it."""
    with checkpoint_connection() as connection:
        acquired = connection.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS acquired", (run_id,)
        ).fetchone()["acquired"]
        if not acquired:
            return False
        with SessionLocal.begin() as db:
            run = db.get(AnalysisRun, run_id, with_for_update=True)
            if not run or run.source_mode != SOURCE_MODE or not run.owner_id or run.status not in {"queued", "running"}:
                return False
            now = datetime.now(timezone.utc)
            exhausted = run.attempts >= MAX_ATTEMPTS or now - run.created_at > QUEUE_DEADLINE
            if not exhausted:
                run.attempts += 1
            run.status, run.progress = "running", "recovering" if run.attempts > 1 else "starting"
            run.started_at = run.started_at or now
            run.updated_at = now
            state = {"run_id": run_id, "request": run.request, "source_mode": run.source_mode, "trace": []}
        try:
            connection.execute("SELECT pg_advisory_lock(hashtext('finagent-checkpoint-setup'))")
            try:
                checkpointer = PostgresSaver(connection)
                checkpointer.setup()
            finally:
                connection.execute("SELECT pg_advisory_unlock(hashtext('finagent-checkpoint-setup'))")
            graph = build_graph(checkpointer)
            config = {"configurable": {"thread_id": run_id}, "recursion_limit": 20}
            snapshot = graph.get_state(config)
            if snapshot.values.get("report") and not snapshot.next:
                result = snapshot.values
            elif exhausted:
                with SessionLocal.begin() as db:
                    now = datetime.now(timezone.utc)
                    db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == "running").values(
                        status="failed", progress="failed", error="Investigation recovery budget exhausted.",
                        finished_at=now, updated_at=now,
                    ))
                return True
            else:
                result = graph.invoke(None if snapshot.values else state, config)
            report = result["report"]
            with SessionLocal.begin() as db:
                now = datetime.now(timezone.utc)
                db.execute(update(AnalysisRun).where(
                    AnalysisRun.id == run_id, AnalysisRun.status == "running", AnalysisRun.result.is_(None)
                ).values(status=report["status"], progress="finished", result=report, trace=report["trace"],
                         updated_at=now, finished_at=now))
            logger.info("Investigation %s finished: %s", run_id, report["status"])
        except InvestigationError as exc:
            with SessionLocal.begin() as db:
                now = datetime.now(timezone.utc)
                db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == "running").values(
                    status="failed", progress="failed", error=str(exc), finished_at=now, updated_at=now,
                ))
        except Exception as exc:
            # Preserve the checkpoint and retry on the next worker pass.
            logger.warning("Investigation %s interrupted (%s); recovery pending", run_id, type(exc).__name__)
        return True


def process_pending() -> int:
    with SessionLocal() as db:
        ids = db.scalars(select(AnalysisRun.id).where(
            AnalysisRun.source_mode == SOURCE_MODE, AnalysisRun.owner_id.is_not(None), AnalysisRun.status.in_(["queued", "running"])
        ).order_by(AnalysisRun.created_at).limit(50)).all()
    return sum(run_analysis(run_id) for run_id in ids)
