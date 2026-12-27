"""Start the hosted API and its investigation worker."""

import logging
import os
from pathlib import Path
from threading import Event, Thread

import uvicorn
from alembic import command
from alembic.config import Config
from finagent.worker import run_investigation_worker


def initialize_database() -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")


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
