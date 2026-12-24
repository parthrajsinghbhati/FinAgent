"""Read official index closes and security corporate actions for aligned returns."""

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from finagent.evidence import IntakeError
from finagent.models import BenchmarkSession
from finagent.nse import NSE_BASE, NseClient, NseHttpError

BENCHMARK = "Nifty 50"
INDEX_CLOSE = "Closing Index Value"
ACTIONS_ENDPOINT = NSE_BASE + "/api/corporates-corporateActions"
BONUS = re.compile(r"bonus(?:\s+(?:issue|shares))?\s*[-:]?\s*(\d+)\s*:\s*(\d+)", re.I)
SPLIT = re.compile(
    r"(?:split|sub[ -]?division|consolidation).*?\bfrom\s+(?:rs\.?|re\.?)\s*(\d+(?:\.\d+)?)\s*(?:/-)?"
    r"\s+to\s+(?:rs\.?|re\.?)\s*(\d+(?:\.\d+)?)\s*(?:/-)?\s*(?:per\s+share)?\.?",
    re.I,
)
DIVIDEND = re.compile(r"(?:(?:interim|final|special|second|first|third)\s+)*dividend(?:\s+.*)?", re.I)
COMPOSITE = re.compile(r"bonus|split|sub[ -]?division|demerger|merger|rights|consolidation|arrangement", re.I)


@dataclass(frozen=True)
class CorporateAction:
    day: date
    subject: str
    factor: Decimal | None
    treatment: str
    locator: str


def benchmark_url(day: date) -> str:
    return f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{day:%d%m%Y}.csv"


def parse_benchmark(raw: bytes, day: date) -> tuple[Decimal, str, int]:
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        if not {"Index Name", "Index Date", INDEX_CLOSE}.issubset(reader.fieldnames or []):
            raise IntakeError("The index archive has an unexpected layout.")
        matches = []
        for row_no, row in enumerate(reader, 2):
            if (row.get("Index Name") or "").strip().casefold() != BENCHMARK.casefold():
                continue
            if row.get("Index Date") != day.strftime("%d-%m-%Y"):
                raise IntakeError("The index archive contains a different Nifty 50 session.")
            original = row[INDEX_CLOSE]
            value = Decimal(original)
            if not value.is_finite() or value <= 0 or value > Decimal("1000000000"):
                raise IntakeError("Invalid Nifty 50 closing level.")
            matches.append((value, original, row_no))
    except (UnicodeError, csv.Error, InvalidOperation, TypeError) as exc:
        raise IntakeError("Invalid index archive.") from exc
    if len(matches) != 1:
        raise IntakeError("The index archive does not provide one unambiguous Nifty 50 close.")
    return matches[0]


def load_benchmark(db, client: NseClient, day: date) -> tuple[str, dict | None]:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"nifty50:{day.isoformat()}"})
    record = db.get(BenchmarkSession, day)
    now = datetime.now(timezone.utc)
    url = benchmark_url(day)
    ttl = timedelta(days=7) if record and record.status == "not_found" else timedelta(minutes=15)
    if record is None or (record.status != "available" and now - record.checked_at >= ttl):
        raw = None
        digest = None
        try:
            raw = client.get(url)
            parse_benchmark(raw, day)
            digest = hashlib.sha256(raw).hexdigest()
            status = "available"
        except IntakeError as exc:
            raw = None
            status = "not_found" if isinstance(exc, NseHttpError) and exc.status_code == 404 else "unavailable"
        fields = {"status": status, "checked_at": now, "raw_archive": raw, "content_hash": digest}
        db.execute(insert(BenchmarkSession).values(trade_date=day, **fields).on_conflict_do_update(
            index_elements=["trade_date"], set_=fields,
        ))
        record = db.get(BenchmarkSession, day, populate_existing=True)
    if record.status != "available":
        return record.status, None
    if not record.raw_archive or hashlib.sha256(record.raw_archive).hexdigest() != record.content_hash:
        return "unavailable", None
    try:
        value, original, row = parse_benchmark(record.raw_archive, day)
    except IntakeError:
        return "unavailable", None
    return "available", {"value": str(value), "raw_value": original, "official_url": url,
                         "locator": f"csv:row:{row};column:{INDEX_CLOSE}", "content_hash": record.content_hash}


def action_treatment(subject: str) -> tuple[Decimal | None, str]:
    if match := BONUS.fullmatch(subject):
        new, old = map(Decimal, match.groups())
        if new > 0 and old > 0 and new + old <= old * 100:
            return (new + old) / old, "bonus adjusted"
    if match := SPLIT.fullmatch(subject):
        before, after = map(Decimal, match.groups())
        if before > 0 and after > 0 and Decimal("0.01") <= before / after <= 100:
            return before / after, "split adjusted"
    if (DIVIDEND.fullmatch(subject) and not COMPOSITE.search(subject)):
        return Decimal(1), "cash dividend excluded"
    return None, "window starts after unresolved action"


def parse_actions(raw: bytes, issuer, start: date, end: date) -> list[CorporateAction]:
    try:
        payload = json.loads(raw)
        if not isinstance(payload, list):
            raise TypeError
        found = {}
        for index, item in enumerate(payload):
            if not isinstance(item, dict) or not isinstance(item.get("symbol"), str):
                raise TypeError
            if item["symbol"] != issuer.nse_symbol or item.get("series") != "EQ":
                continue
            day = datetime.strptime(item["exDate"], "%d-%b-%Y").date()
            if not start <= day <= end:
                continue
            subject = " ".join(item["subject"].split())
            if not subject or len(subject) > 500:
                raise ValueError
            factor, treatment = action_treatment(subject)
            if item.get("isin") != issuer.isin:
                factor, treatment = None, "window starts at or after an unresolved security change"
            found[day, subject] = CorporateAction(day, subject, factor, treatment, f"json:row:{index + 1};exDate")
        return sorted(found.values(), key=lambda action: (action.day, action.subject))
    except (UnicodeError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise IntakeError("The NSE corporate-action response did not verify.") from exc


def corporate_actions(client: NseClient, issuer, start: date, end: date) -> tuple[list[CorporateAction], dict]:
    params = {"index": "equities", "symbol": issuer.nse_symbol,
              "from_date": start.strftime("%d-%m-%Y"), "to_date": end.strftime("%d-%m-%Y")}
    raw = client.get(ACTIONS_ENDPOINT, params=params)
    return parse_actions(raw, issuer, start, end), {
        "symbol": issuer.nse_symbol, "official_url": f"{ACTIONS_ENDPOINT}?{urlencode(params)}",
        "content_hash": hashlib.sha256(raw).hexdigest(),
    }
