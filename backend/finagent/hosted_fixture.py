"""Start the hosted fixture API and its investigation worker."""

import logging
import os
from pathlib import Path
from threading import Event, Thread

import uvicorn
from alembic import command
from alembic.config import Config

from finagent.config import settings
from finagent.db import SessionLocal
from finagent.worker import run_investigation_worker, seed_fixture


def main() -> None:
    if settings.data_mode != "fixture":
        raise SystemExit("The hosted fixture entry point requires DATA_MODE=fixture.")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    with SessionLocal.begin() as db:
        observations = seed_fixture(db)
    print(f"Hosted fixture ready ({observations} revenue observations).", flush=True)
    logging.basicConfig(level=logging.INFO)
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
