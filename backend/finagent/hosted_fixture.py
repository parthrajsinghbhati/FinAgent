"""Migrate and seed the hosted read-only fixture workspace before serving HTTP."""

import os
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

from finagent.config import settings
from finagent.db import SessionLocal
from finagent.worker import seed_fixture


def main() -> None:
    if settings.data_mode != "fixture":
        raise SystemExit("The hosted fixture entry point requires DATA_MODE=fixture.")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    with SessionLocal.begin() as db:
        observations = seed_fixture(db)
    print(f"Hosted fixture ready ({observations} revenue observations).", flush=True)
    uvicorn.run("finagent.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))


if __name__ == "__main__":
    main()
