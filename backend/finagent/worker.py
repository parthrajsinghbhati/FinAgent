"""Run the configured fixture or live evidence intake."""

import argparse
import hashlib
import json
import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from threading import Event

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from finagent.catalog_sync import sync_catalog
from finagent.config import settings
from finagent.db import SessionLocal
from finagent.evidence import IntakeError
from finagent.intake import refresh_issuer, SUPPORTED_ISSUER
from finagent.models import EvidenceRevision, Fact, Filing, Issuer

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def seed_fixture(session: Session) -> int:
    count = 0
    for path in sorted(FIXTURES.glob("*-revenue.json")):
        raw = path.read_bytes()
        data = json.loads(raw)
        filing_fields = {key: data[key] for key in ("issuer_id", "accession", "exhibit", "official_url")}
        session.execute(
            insert(Filing).values(**filing_fields, provider=data.get("provider", "edgar")).on_conflict_do_nothing(
                index_elements=["issuer_id", "accession", "exhibit"]
            )
        )
        filing_id = session.scalar(select(Filing.id).where(
            Filing.issuer_id == data["issuer_id"],
            Filing.accession == data["accession"],
            Filing.exhibit == data["exhibit"],
        ))
        revision_fields = {
            "filing_id": filing_id,
            "content_hash": hashlib.sha256(raw).hexdigest(),
            "parser_version": "prd-fixture-v1",
            "source_mode": "fixture",
        }
        period = data.get("reporting_period_end")
        session.execute(insert(EvidenceRevision).values(
            **revision_fields, raw_document=raw,
            reporting_period_end=date.fromisoformat(period) if period else None,
        ).on_conflict_do_nothing())
        revision_id = session.scalar(select(EvidenceRevision.id).filter_by(**revision_fields))
        for fact in data["facts"]:
            session.execute(
                insert(Fact).values(
                    revision_id=revision_id, metric="revenue_from_operations",
                    period_start=date.fromisoformat(fact["period_start"]),
                    period_end=date.fromisoformat(fact["period_end"]),
                    value=Decimal(fact["value"]), currency="INR", scale="crore",
                    basis="Ind AS", scope="consolidated",
                    locator=fact.get("locator", "PRD demonstration: consolidated revenue from operations"),
                ).on_conflict_do_nothing()
            )
        count += len(data["facts"])
    return count


def run_investigation_worker(stop: Event, *, once: bool = False) -> int:
    from finagent.investigations import process_pending

    while not stop.is_set():
        try:
            process_pending()
        except Exception as exc:
            logging.warning("Investigation queue unavailable (%s)", type(exc).__name__)
            if once:
                return 1
        if once:
            break
        stop.wait(2)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Sync the catalog or retrieve official filings.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--investigations", action="store_true", help="Process queued and interrupted investigations.")
    group.add_argument("--sync-catalog", action="store_true", help="Refresh the official Nifty 500 constituents.")
    group.add_argument("--issuer", help="Fetch one issuer by NSE symbol.")
    parser.add_argument("--once", action="store_true", help="Process one investigation queue pass.")
    parser.add_argument("--force", action="store_true", help="Refresh an issuer even if cached.")
    args = parser.parse_args()

    if args.investigations:
        logging.basicConfig(level=logging.INFO)
        return run_investigation_worker(Event(), once=args.once)

    if args.sync_catalog or (settings.data_mode == "live" and not args.issuer):
        try:
            with SessionLocal.begin() as session:
                count = sync_catalog(session)
            print(f"Nifty 500 catalog synchronized ({count} constituents).")
        except IntakeError as exc:
            print(str(exc))
            if args.sync_catalog:
                return 1
            # The API may still serve a previously synchronized catalog.
            return 0
        if args.sync_catalog:
            return 0

    if settings.data_mode == "live":
        with SessionLocal.begin() as session:
            issuer = (
                session.scalar(select(Issuer).where(Issuer.nse_symbol == args.issuer.upper()))
                if args.issuer else session.get(Issuer, SUPPORTED_ISSUER)
            )
            if issuer is None:
                print("Issuer not found. Sync the catalog and check the NSE symbol.")
                return 1
            state = refresh_issuer(session, issuer, force=args.force)
            if state is None:
                print("No official source is configured for this issuer.")
                return 1
            status, error, symbol = state.status, state.error, issuer.nse_symbol
        if status == "unavailable":
            print(error)
            return 1 if args.issuer else 0
        if error:
            print(error)
        print(f"Live {symbol} results indexed.")
        return 0

    with SessionLocal.begin() as session:
        count = seed_fixture(session)
    print(f"Development fixture ready ({count} revenue observations).")


if __name__ == "__main__":
    raise SystemExit(main())
