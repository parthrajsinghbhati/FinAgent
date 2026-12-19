"""Synchronize the searchable universe with the official Nifty 500 snapshot."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from finagent.evidence import IntakeError
from finagent.models import Issuer
from finagent.nse import CONSTITUENTS_URL, NseClient


@dataclass(frozen=True)
class Constituent:
    name: str
    symbol: str
    isin: str
    industry: str
    segment: str


def parse_constituents(raw: bytes) -> list[Constituent]:
    try:
        rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        expected = {"Company Name", "Industry", "Symbol", "Series", "ISIN Code"}
        if not expected.issubset(set(rows.fieldnames or [])):
            raise ValueError("Unexpected constituent columns")
        companies = []
        for row in rows:
            isin, symbol = row["ISIN Code"].strip(), row["Symbol"].strip()
            name, industry = row["Company Name"].strip(), row["Industry"].strip()
            if (
                not re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", isin)
                or not re.fullmatch(r"[A-Z0-9&_-]{1,20}", symbol)
                or not name or len(name) > 150 or not industry or len(industry) > 100
            ):
                raise ValueError("Malformed constituent")
            name = re.sub(r"\bLtd\.$", "Limited", name, flags=re.I)
            segment = "reitsinvits" if row["Series"].strip() == "RR" else "equities"
            companies.append(Constituent(name, symbol, isin, industry, segment))
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, csv.Error) as exc:
        raise IntakeError("The Nifty 500 constituent file could not be validated.") from exc
    # Corporate actions can temporarily produce an extra constituent.
    if not 500 <= len(companies) <= 505 or len({c.isin for c in companies}) != len(companies) or len({c.symbol for c in companies}) != len(companies):
        raise IntakeError("The Nifty 500 constituent snapshot is incomplete or contains duplicate securities.")
    return companies


def sync_catalog(db: Session, *, raw: bytes | None = None) -> int:
    if raw is None:
        with NseClient() as client:
            raw = client.get(CONSTITUENTS_URL)
    constituents = parse_constituents(raw)
    checked_at = datetime.now(timezone.utc)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('nifty500-catalog'))"))
    existing = list(db.scalars(select(Issuer)).all())
    by_isin = {c.isin: c for c in existing if c.isin}
    by_symbol = {c.nse_symbol: c for c in existing}
    active_ids = set()
    for company in constituents:
        match_isin = by_isin.get(company.isin)
        match_symbol = by_symbol.get(company.symbol)
        if match_isin is not None and match_symbol is not None and match_isin.id != match_symbol.id:
            raise IntakeError("A symbol changed issuer identity; catalog refresh was not applied.")
        issuer = match_isin or match_symbol
        if issuer is None:
            issuer = Issuer(
                id=f"issuer_{company.isin.lower()}", name=company.name,
                symbol=company.symbol, nse_symbol=company.symbol, aliases=[],
            )
            db.add(issuer)
        elif issuer.isin is not None and issuer.isin != company.isin and issuer.name.casefold() != company.name.casefold():
            raise IntakeError("A reused symbol could not be safely matched to its previous issuer.")
        else:
            aliases = set(issuer.aliases or [])
            if issuer.name != company.name:
                aliases.add(issuer.name)
            if issuer.nse_symbol != company.symbol:
                aliases.add(issuer.nse_symbol)
            issuer.aliases = sorted(aliases)
            # Preserve the US exchange identifier on the two original SEC issuers.
            if issuer.cik is None:
                issuer.symbol = company.symbol
        issuer.name = company.name
        issuer.nse_symbol = company.symbol
        issuer.isin = company.isin
        issuer.industry = company.industry
        issuer.market_segment = company.segment
        issuer.catalog_active = True
        issuer.catalog_synced_at = checked_at
        active_ids.add(issuer.id)
    for issuer in existing:
        if issuer.id not in active_ids:
            issuer.catalog_active = False
    db.flush()
    return len(constituents)
