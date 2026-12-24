"""Public NSE financial filing discovery and bounded downloads."""

import json
import re
import threading
import time
from datetime import date, datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from finagent.evidence import DownloadedResult, FilingCandidate, IntakeError
from finagent.nse_xbrl import PARSER_VERSION, parse_financial_xbrl

NSE_BASE = "https://www.nseindia.in"
CONSTITUENTS_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
ARCHIVE_HOSTS = {"nsearchives.nseindia.in", "nsearchives.nseindia.com"}
MAX_DOCUMENT_SIZE = 6_000_000
IST = ZoneInfo("Asia/Kolkata")
_request_lock = threading.Lock()
_last_request = 0.0


def archive_url(value: object, kind: str) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    suffix = "xml" if kind == "xbrl" else "html"
    pattern = rf"/corporate/{kind}/INTEGRATED_FILING_[A-Z0-9_]+\.{suffix}"
    if (
        parsed.scheme == "https" and parsed.netloc in ARCHIVE_HOSTS
        and not parsed.query and not parsed.fragment
        and re.fullmatch(pattern, parsed.path, re.I)
    ):
        return value
    return None


def published_at(value: str) -> datetime:
    return datetime.strptime(value, "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST).astimezone(timezone.utc)


def filing_candidates(payload: object, symbol: str, segment: str) -> list[dict]:
    records = payload if segment == "reitsinvits" else payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise IntakeError("NSE returned an unexpected filing index.")
    candidates = []
    now = datetime.now(timezone.utc)
    for row in records:
        if not isinstance(row, dict) or row.get("symbol") != symbol:
            continue
        url = archive_url(row.get("xbrl"), "xbrl")
        if not url:
            continue
        try:
            end = datetime.strptime(row.get("qe_Date") or row.get("periodEnded"), "%d-%b-%Y").date()
            stamp = published_at(row.get("revised_Date") or row.get("revisedDate") or row.get("broadcast_Date") or row.get("broadcast"))
        except (TypeError, ValueError):
            continue
        if stamp > now or end > stamp.date():
            continue
        scope = (row.get("consolidated") or row.get("consNoncons") or "").casefold()
        if scope not in {"consolidated", "standalone", "non-consolidated"}:
            continue
        filing_id = re.search(r"_(\d+)_\d+_WEB\.xml$", url, re.I)
        if filing_id is None:
            continue
        candidates.append({
            "end": end, "accepted_at": stamp, "scope": "consolidated" if scope == "consolidated" else "standalone",
            "document": url, "display": archive_url(row.get("ixbrl"), "ixbrl") or url,
            "accession": "NSE-" + filing_id.group(1),
        })
    return sorted(candidates, key=lambda row: (row["end"], row["scope"] == "consolidated", row["accepted_at"]), reverse=True)


class NseHttpError(IntakeError):
    def __init__(self, status_code: int):
        super().__init__(f"NSE returned HTTP {status_code}.")
        self.status_code = status_code


class NseClient:
    def __init__(self, *, transport: httpx.BaseTransport | None = None):
        self.warning: str | None = None
        self.client = httpx.Client(
            headers={"User-Agent": "FinAgent Delta research", "Accept": "*/*"},
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def get(self, url: str, *, params: dict | None = None) -> bytes:
        global _last_request
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in ARCHIVE_HOSTS | {"www.niftyindices.com", "www.nseindia.in"}:
            raise IntakeError("Unexpected NSE source URL.")
        for attempt in range(2):
            with _request_lock:
                time.sleep(max(0, 0.5 - (time.monotonic() - _last_request)))
                _last_request = time.monotonic()
            try:
                with self.client.stream("GET", url, params=params) as response:
                    if response.status_code in {429, 502, 503, 504} and attempt == 0:
                        delay = response.headers.get("Retry-After", "1")
                        delay = min(5, int(delay)) if delay.isdigit() else 2
                    else:
                        if response.status_code != 200:
                            raise NseHttpError(response.status_code)
                        raw = bytearray()
                        for chunk in response.iter_bytes():
                            raw.extend(chunk)
                            if len(raw) > MAX_DOCUMENT_SIZE:
                                raise IntakeError("NSE filing exceeded the download limit.")
                        return bytes(raw)
                time.sleep(delay)
            except httpx.HTTPError as exc:
                if attempt == 1:
                    raise IntakeError("NSE request failed.") from exc
                time.sleep(1)
        raise IntakeError("NSE request failed.")

    def discover(self, symbol: str, isin: str, segment: str) -> list[DownloadedResult]:
        self.warning = None
        if segment == "reitsinvits":
            parameters = {
                "index": segment, "symbol": symbol,
                "from_date": "01-01-2025", "to_date": date.today().strftime("%d-%m-%Y"),
            }
            endpoint = "/api/corporates-financial-results"
        else:
            parameters = {
                "index": "equities", "symbol": symbol, "period_ended": "all",
                "type": "Integrated Filing- Financials", "page": 1, "size": 40,
            }
            endpoint = "/api/integrated-filing-results"
        try:
            payload = json.loads(self.get(NSE_BASE + endpoint, params=parameters))
        except (ValueError, UnicodeDecodeError) as exc:
            raise IntakeError("NSE did not return valid filing metadata.") from exc

        candidates = filing_candidates(payload, symbol, segment)
        results = []
        seen_periods = set()
        downloads = 0
        # Prefer the most recent consolidated revision for each reporting period.
        # Five periods cover a current quarter and its prior-year counterpart.
        for candidate in candidates:
            if candidate["end"] in seen_periods:
                continue
            if downloads >= 10 or len(seen_periods) >= 5:
                break
            downloads += 1
            try:
                raw = self.get(candidate["document"])
            except IntakeError as exc:
                # Keep statements already validated during this check.
                self.warning = f"Some NSE filings could not be retrieved. {exc}"
                if not results:
                    raise
                break
            parsed = parse_financial_xbrl(
                raw, candidate["document"], symbol, isin,
                candidate["end"], candidate["scope"],
            )
            if parsed is None:
                self.warning = "Some published NSE filings could not be validated."
                continue
            seen_periods.add(candidate["end"])
            results.append(DownloadedResult(
                filing=FilingCandidate(candidate["accession"], "NSE-IF", candidate["accepted_at"]),
                exhibit="financials", url=candidate["display"], raw=raw, parsed=parsed,
                provider="nse", parser_version=PARSER_VERSION, document_url=candidate["document"],
            ))
        if not results:
            raise IntakeError("No eligible financial statement found in the NSE filing index.")
        return results
