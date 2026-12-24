"""Discover aggregate, date-stamped share counts from official NSE filings."""

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from finagent.evidence import IntakeError
from finagent.models import EvidenceRevision, Filing
from finagent.nse import ARCHIVE_HOSTS, NSE_BASE, NseClient, published_at
from finagent.nse_xbrl import XBRL, text_of
from finagent.statements import entity_identifier

PARSER_VERSION = "nse-shareholding-v1"
TAXONOMY = re.compile(r"^\{https?://www\.bseindia\.com/xbrl/shp/[^}]+\}")
TOTAL_MEMBER = "ShareholdingPatternMember"
CATEGORIES = {
    "ShareholdingOfPromoterAndPromoterGroupMember": "Promoter and promoter group",
    "PublicShareholdingMember": "Public shareholding",
    "SharesHeldByNonPromoterNonPublicShareholdersMember": "Non-promoter non-public shareholding",
}


def parse_shareholding(raw: bytes, symbol: str, isin: str, report_date: date) -> list[dict]:
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    if root.tag != XBRL + "xbrl":
        return []
    contexts = {element.get("id"): element for element in root.findall(XBRL + "context")}
    units = {element.get("id"): element for element in root.findall(XBRL + "unit")}
    main = contexts.get("MainD")
    if main is None or text_of(main.find(f"{XBRL}period/{XBRL}endDate")) != report_date.isoformat():
        return []
    metadata = {}
    for element in root:
        if TAXONOMY.match(element.tag) and element.get("contextRef") == "MainD":
            metadata.setdefault(element.tag.rsplit("}", 1)[-1], set()).add(text_of(element))
    if metadata.get("Symbol") != {symbol} or metadata.get("ISIN") != {isin}:
        return []
    identity = entity_identifier(main)
    found: dict[str, list[dict]] = {}
    for element in root:
        if not TAXONOMY.match(element.tag) or element.tag.rsplit("}", 1)[-1] != "NumberOfShares":
            continue
        context_id = element.get("contextRef")
        context = contexts.get(context_id)
        unit = units.get(element.get("unitRef"))
        if context is None or unit is None or identity is None or entity_identifier(context) != identity:
            continue
        if text_of(context.find(f"{XBRL}period/{XBRL}instant")) != report_date.isoformat():
            continue
        dimensions = [node for node in context.iter() if node.tag.rsplit("}", 1)[-1] in {"explicitMember", "typedMember"}]
        if len(dimensions) != 1 or dimensions[0].tag.rsplit("}", 1)[-1] != "explicitMember":
            continue
        dimension = dimensions[0]
        member = text_of(dimension).split(":")[-1]
        if dimension.get("dimension", "").split(":")[-1] != "CategoryOfShareholdersAxis" or member not in (TOTAL_MEMBER, *CATEGORIES):
            continue
        if text_of(unit.find(XBRL + "measure")).split(":")[-1] != "shares" or unit.find(XBRL + "divide") is not None:
            continue
        raw_value = text_of(element)
        try:
            value = Decimal(raw_value)
            if not value.is_finite() or value < 0 or value != value.to_integral_value():
                continue
        except InvalidOperation:
            continue
        found.setdefault(member, []).append({"label": CATEGORIES.get(member, "Total reported shares"), "value": str(value), "raw_value": raw_value,
                                              "locator": f"xbrl:NumberOfShares;context:{context_id}"})
    if any(len({Decimal(row["value"]) for row in rows}) != 1 for rows in found.values()):
        return []
    parts = [found[member][0] for member in CATEGORIES if member in found]
    total = found.get(TOTAL_MEMBER)
    sum_parts = sum(Decimal(row["value"]) for row in parts)
    # Some issuers omit zero-share categories. Accept the filed overall total
    # when it reconciles with the nonempty categories, without inventing zeros.
    if total and Decimal(total[0]["value"]) == sum_parts > 0:
        return parts if len(parts) == len(CATEGORIES) else total
    if total or len(parts) != len(CATEGORIES) or sum_parts <= 0:
        return []
    return parts


def shareholding_candidates(payload, issuer, cutoff: datetime):
    if not isinstance(payload, list):
        return []
    result = []
    for row in payload:
        # The index can carry a different security ISIN for the same symbol.
        # The filing itself must match both the ordinary-share ISIN and symbol.
        if not isinstance(row, dict) or row.get("symbol") != issuer.nse_symbol:
            continue
        try:
            report_date = datetime.strptime(row["date"], "%d-%b-%Y").date()
            accepted = published_at(row.get("revisedDate") or row["broadcastDate"])
            # A date-only revision with no verifiable broadcast timestamp must
            # not be used to reconstruct an earlier market snapshot.
            if row.get("revisionDate") and datetime.strptime(row["revisionDate"], "%d-%b-%Y").date() > accepted.date():
                continue
            url = urlsplit(row["xbrl"])
        except (KeyError, TypeError, ValueError):
            continue
        match = re.fullmatch(r"/corporate/xbrl/SHP_(\d+)_\d+_WEB\.xml", url.path, re.I)
        if (accepted > cutoff or report_date > cutoff.date() or report_date > accepted.date()
                or url.scheme != "https" or url.netloc not in ARCHIVE_HOSTS or url.query or url.fragment or not match):
            continue
        result.append((report_date, accepted, row["xbrl"], "SHP-" + match.group(1)))
    return sorted(result, reverse=True)


def cached_shareholding(db, issuer, cutoff):
    return db.execute(select(EvidenceRevision, Filing).join(Filing).where(
        Filing.issuer_id == issuer.id, EvidenceRevision.parser_version == PARSER_VERSION,
        Filing.accepted_at <= cutoff, EvidenceRevision.reporting_period_end <= cutoff.date(),
    ).order_by(EvidenceRevision.reporting_period_end.desc(), Filing.accepted_at.desc(), EvidenceRevision.id.desc()).limit(1)).first()


def store_shareholding(db, issuer, report_date, accepted, url, accession, raw):
    db.execute(insert(Filing).values(
        issuer_id=issuer.id, accession=accession, exhibit="shareholding", official_url=url,
        document_url=url, form="SHP", provider="nse", accepted_at=accepted,
    ).on_conflict_do_nothing())
    filing_id = db.scalar(select(Filing.id).where(Filing.issuer_id == issuer.id, Filing.accession == accession,
                                                 Filing.exhibit == "shareholding"))
    db.execute(insert(EvidenceRevision).values(
        filing_id=filing_id, content_hash=hashlib.sha256(raw).hexdigest(), parser_version=PARSER_VERSION,
        source_mode="live", raw_document=raw, fetched_at=datetime.now(timezone.utc), reporting_period_end=report_date,
    ).on_conflict_do_nothing())
    db.flush()


def get_share_count(db, issuer, cutoff: datetime) -> dict | None:
    if not issuer.isin:
        return None
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"shares:{issuer.id}"})
    cached = cached_shareholding(db, issuer, cutoff)
    if not cached or datetime.now(timezone.utc) - cached[0].fetched_at >= timedelta(hours=12):
        try:
            with NseClient() as client:
                payload = json.loads(client.get(NSE_BASE + "/api/corporate-share-holdings-master",
                                                params={"index": "equities", "symbol": issuer.nse_symbol}))
                candidates = shareholding_candidates(payload, issuer, cutoff)
                for report_date, accepted, url, accession in candidates[:3]:
                    if cached and cached[0].reporting_period_end == report_date and cached[1].official_url == url:
                        break
                    raw = client.get(url)
                    if parse_shareholding(raw, issuer.nse_symbol, issuer.isin, report_date):
                        store_shareholding(db, issuer, report_date, accepted, url, accession, raw)
                        break
        except (IntakeError, ValueError):
            pass
        cached = cached_shareholding(db, issuer, cutoff)
    if not cached:
        return None
    revision, filing = cached
    if not revision.raw_document or hashlib.sha256(revision.raw_document).hexdigest() != revision.content_hash:
        return None
    components = parse_shareholding(revision.raw_document, issuer.nse_symbol, issuer.isin, revision.reporting_period_end)
    if not components:
        return None
    sources = [{
        "metric": "reported_shareholding", "row_label": row["label"], "value": row["value"], "raw_value": row["raw_value"],
        "scale": "shares", "period_start": None, "period_end": revision.reporting_period_end.isoformat(),
        "official_url": filing.official_url, "provider": "nse", "locator": row["locator"],
        "revision_id": revision.id, "content_hash": revision.content_hash, "scope": "aggregate equity shareholding",
        "basis": "SEBI shareholding pattern", "accepted_at": filing.accepted_at.isoformat(),
    } for row in components]
    return {"value": sum(Decimal(row["value"]) for row in components),
            "sources": sources, "date": revision.reporting_period_end.isoformat()}
