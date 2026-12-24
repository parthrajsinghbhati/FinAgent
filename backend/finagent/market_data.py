"""Cache dated, official NSE closing prices for the educational research workspace."""

import csv
import hashlib
import io
import re
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from finagent.evidence import IntakeError
from finagent.models import MarketPrice, MarketSession
from finagent.nse import IST, NseClient, NseHttpError

RESEARCH_DELAY_DAYS = 30
MAX_EXPANDED_BYTES = 10_000_000
REQUIRED_FIELDS = {"TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "ISIN", "TckrSymb",
                   "SctySrs", "ClsPric", "TtlTradgVol"}


def latest_research_date() -> date:
    return datetime.now(IST).date() - timedelta(days=RESEARCH_DELAY_DAYS)


def archive_name(day: date) -> str:
    return f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv"


def archive_url(day: date) -> str:
    return f"https://nsearchives.nseindia.com/content/cm/{archive_name(day)}.zip"


def parse_bhavcopy(raw: bytes, day: date) -> list[dict]:
    """Accept only the dated cash-market final CSV and unambiguous EQ stock rows."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            member = archive.getinfo(archive_name(day))
            if member.file_size > MAX_EXPANDED_BYTES or len(archive.namelist()) != 1:
                raise IntakeError("Unexpected market archive size or layout.")
            with archive.open(member) as stream:
                content = stream.read(MAX_EXPANDED_BYTES + 1)
        if len(content) > MAX_EXPANDED_BYTES:
            raise IntakeError("Market archive exceeded the expanded size limit.")
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        if not REQUIRED_FIELDS.issubset(reader.fieldnames or []):
            raise IntakeError("Market archive did not contain the expected NSE fields.")
        found = {}
        conflicts = set()
        for row_no, row in enumerate(reader, 2):
            if row["TradDt"] != day.isoformat() or row["BizDt"] != day.isoformat():
                raise IntakeError("Market archive contains a different trading date.")
            if (row["Sgmt"], row["Src"], row["FinInstrmTp"], row["SctySrs"]) != ("CM", "NSE", "STK", "EQ"):
                continue
            symbol, isin = row["TckrSymb"].strip(), row["ISIN"].strip()
            if not re.fullmatch(r"[A-Z0-9&-]{1,20}", symbol) or not re.fullmatch(r"IN[A-Z0-9]{10}", isin):
                continue
            try:
                close, volume = Decimal(row["ClsPric"]), Decimal(row["TtlTradgVol"])
                if (not close.is_finite() or not volume.is_finite() or close <= 0 or volume <= 0
                        or volume != volume.to_integral_value() or close > Decimal("1000000000")):
                    continue
            except (InvalidOperation, TypeError):
                continue
            key = isin, symbol
            values = (close, volume)
            if key in found:
                if (found[key]["close"], found[key]["traded_volume"]) != values:
                    conflicts.add(key)
                continue
            found[key] = {"trade_date": day, "isin": isin, "symbol": symbol, "close": close,
                          "traded_volume": volume, "raw_close": row["ClsPric"], "source_row": row_no}
        result = [row for key, row in found.items() if key not in conflicts]
        if not result:
            raise IntakeError("No eligible closing-price rows in the archive.")
        return result
    except (zipfile.BadZipFile, KeyError, UnicodeError, csv.Error, ValueError) as exc:
        raise IntakeError("Invalid market archive.") from exc


def load_session(db, day: date, *, client: NseClient | None = None) -> MarketSession | None:
    # Each final archive is fetched once per date, even for concurrent readers.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"market:{day.isoformat()}"})
    session = db.get(MarketSession, day)
    now = datetime.now(timezone.utc)
    if session and session.status == "available":
        return session
    if session:
        ttl = timedelta(days=7) if session.status == "not_found" else timedelta(hours=6)
        if now - session.checked_at < ttl:
            return None
    url = archive_url(day)
    try:
        if client is not None:
            raw = client.get(url)
        else:
            with NseClient() as archive_client:
                raw = archive_client.get(url)
        rows = parse_bhavcopy(raw, day)
    except IntakeError as exc:
        status = "not_found" if isinstance(exc, NseHttpError) and exc.status_code == 404 else "unavailable"
        db.execute(insert(MarketSession).values(
            trade_date=day, status=status, official_url=url, checked_at=now,
        ).on_conflict_do_update(index_elements=["trade_date"], set_={"checked_at": now, "status": status}))
        return None
    db.execute(insert(MarketSession).values(
        trade_date=day, status="available", official_url=url, checked_at=now,
        raw_archive=raw, content_hash=hashlib.sha256(raw).hexdigest(),
    ).on_conflict_do_update(index_elements=["trade_date"], set_={
        "status": "available", "official_url": url, "checked_at": now,
        "raw_archive": raw, "content_hash": hashlib.sha256(raw).hexdigest(),
    }, where=MarketSession.status != "available"))
    # Chunk the bulk insert to keep database bind counts bounded.
    for index in range(0, len(rows), 400):
        db.execute(insert(MarketPrice).values(rows[index:index + 400]).on_conflict_do_nothing())
    db.flush()
    return db.get(MarketSession, day, populate_existing=True)


def market_snapshot(db, requested: date | None = None) -> MarketSession | None:
    latest = latest_research_date()
    if requested and requested > latest:
        raise ValueError("Choose an eligible historical research date.")
    target = requested or latest
    for delta in range(10):
        day = target - timedelta(days=delta)
        session = load_session(db, day)
        if session:
            return session
    return None


def closing_price(db, session: MarketSession, issuer) -> dict | None:
    return closing_prices(db, session, [issuer]).get(issuer.nse_symbol)


def closing_prices(db, session: MarketSession, issuers) -> dict[str, dict]:
    identities = {(issuer.isin, issuer.nse_symbol) for issuer in issuers if issuer.isin}
    prices = db.scalars(select(MarketPrice).where(
        MarketPrice.trade_date == session.trade_date,
        MarketPrice.symbol.in_([symbol for _, symbol in identities]),
    )).all()
    raw = session.raw_archive
    if not prices or not raw or hashlib.sha256(raw).hexdigest() != session.content_hash:
        return {}
    # Reconfirm persisted prices against their original values and row locators.
    originals = {(row["isin"], row["symbol"]): row for row in parse_bhavcopy(raw, session.trade_date)
                 if (row["isin"], row["symbol"]) in identities}
    results = {}
    for price in prices:
        original = originals.get((price.isin, price.symbol))
        if (original and original["close"] == price.close and original["source_row"] == price.source_row
                and original["raw_close"] == price.raw_close):
            results[price.symbol] = closing_evidence(price, session)
    return results


def closing_evidence(price: MarketPrice, session: MarketSession) -> dict:
    return {"metric": "closing_price", "row_label": f"{price.symbol} NSE EQ closing price", "value": str(price.close),
            "scale": "per_share", "raw_value": price.raw_close, "period_start": None,
            "period_end": session.trade_date.isoformat(), "official_url": session.official_url,
            "locator": f"csv:row:{price.source_row};column:ClsPric", "content_hash": session.content_hash,
            "provider": "nse_market", "basis": "unadjusted closing price", "scope": "equity",
            "currency": "INR"}
