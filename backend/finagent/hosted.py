"""Start the hosted API and its investigation worker."""

import logging
import os
from pathlib import Path
from threading import Event, Thread

import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from finagent.catalog_sync import sync_catalog
from finagent.config import settings
from finagent.db import SessionLocal
from finagent.evidence import IntakeError
from finagent.models import Issuer
from finagent.worker import run_investigation_worker, seed_fixture


def initialize_database() -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    if settings.data_mode == "fixture":
        with SessionLocal.begin() as db:
            observations = seed_fixture(db)
        logging.info("Hosted fixture ready (%s revenue observations).", observations)
        return

    try:
        with SessionLocal.begin() as db:
            synced = db.scalar(select(Issuer.id).where(Issuer.catalog_synced_at.is_not(None)).limit(1))
            if synced is None:
                logging.info("Nifty 500 catalog synchronized (%s constituents).", sync_catalog(db))
    except IntakeError as exc:
        logging.warning("Catalog refresh unavailable at startup: %s", exc)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    initialize_database()
    stop = Event()
    worker = Thread(target=run_investigation_worker, args=(stop,), name="investigation-worker", daemon=True)
    worker.start()
    print("Hosted investigation worker started.", flush=True)
    try:
        uvicorn.run("finagent.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
    finally:
        stop.set()
        # Interrupted work can resume from its persisted LangGraph checkpoint.
        worker.join(timeout=5)


if __name__ == "__main__":
    main()
