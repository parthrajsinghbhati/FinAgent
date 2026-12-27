"""Retrieve U.S. SEC Company Facts and original filing text."""

import json
import re
import threading
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx

from finagent.evidence import DownloadedResult, FilingCandidate, IntakeError, Observation, ParsedResult
from finagent.us_scope import is_domestic_issuer

SEC_DATA = "https://data.sec.gov"
SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
ACCESSION = re.compile(r"\d{10}-\d{2}-\d{6}")
DOCUMENT = re.compile(r"[A-Za-z0-9_.-]+\.html?")
MAX_DOCUMENT_BYTES = 12_000_000
PARSER_VERSION = "sec-us-companyfacts-v1"
_request_lock = threading.Lock()
_last_request = 0.0

# Store the original SEC observation with each source tag. Financial facts use
# USD millions and per-share facts retain their filing precision.
TAGS = {
    "revenue_from_operations": ("USD", "duration", ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet")),
    "profit_attributable_to_owners": ("USD", "duration", ("NetIncomeLoss", "ProfitLoss")),
    "diluted_eps": ("USD/shares", "duration", ("EarningsPerShareDiluted",)),
    "operating_income": ("USD", "duration", ("OperatingIncomeLoss",)),
    "gross_profit": ("USD", "duration", ("GrossProfit",)),
    "total_assets": ("USD", "instant", ("Assets",)),
    "total_liabilities": ("USD", "instant", ("Liabilities",)),
    "total_equity": ("USD", "instant", ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")),
    "cash_equivalents": ("USD", "instant", ("CashAndCashEquivalentsAtCarryingValue",)),
    "operating_cash_flow": ("USD", "cash_flow", ("NetCashProvidedByUsedInOperatingActivities",)),
    "investing_cash_flow": ("USD", "cash_flow", ("NetCashProvidedByUsedInInvestingActivities",)),
    "financing_cash_flow": ("USD", "cash_flow", ("NetCashProvidedByUsedInFinancingActivities",)),
    "purchase_ppe": ("USD", "cash_flow", ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets")),
}


class EdgarClient:
    def __init__(self, user_agent: str, *, transport: httpx.BaseTransport | None = None):
        if not user_agent.strip() or "@" not in user_agent:
            raise IntakeError("SEC contact details must be configured before fetching live filings.")
        self.client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
            timeout=httpx.Timeout(10, connect=5),
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def get(self, url: str, *, limit: int = MAX_DOCUMENT_BYTES) -> bytes:
        global _last_request
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in {"www.sec.gov", "data.sec.gov"}:
            raise IntakeError("Unexpected EDGAR source URL.")
        for attempt in range(2):
            # Shared request spacing across threads in this worker.
            with _request_lock:
                time.sleep(max(0, 0.5 - (time.monotonic() - _last_request)))
                _last_request = time.monotonic()
            try:
                with self.client.stream("GET", url) as response:
                    if response.status_code in {429, 502, 503, 504} and attempt == 0:
                        retry_after = response.headers.get("Retry-After", "1")
                        delay = min(5, int(retry_after)) if retry_after.isdigit() else 2
                    else:
                        if response.status_code != 200:
                            raise IntakeError(f"EDGAR returned HTTP {response.status_code}.")
                        content = bytearray()
                        for chunk in response.iter_bytes():
                            content.extend(chunk)
                            if len(content) > limit:
                                raise IntakeError("EDGAR document exceeded the download limit.")
                        return bytes(content)
                time.sleep(delay)
            except httpx.HTTPError as exc:
                if attempt == 1:
                    raise IntakeError("EDGAR request failed.") from exc
                time.sleep(1)
        raise IntakeError("EDGAR request failed.")

    def json(self, path: str, *, limit: int = MAX_DOCUMENT_BYTES) -> dict:
        try:
            result = json.loads(self.get(f"{SEC_DATA}/{path}", limit=limit), parse_float=Decimal)
        except ValueError as exc:
            raise IntakeError("EDGAR returned invalid JSON.") from exc
        if not isinstance(result, dict):
            raise IntakeError("EDGAR returned invalid filing data.")
        return result

    def submissions(self, cik: str) -> dict:
        if not re.fullmatch(r"\d{10}", cik):
            raise IntakeError("Invalid SEC identifier.")
        payload = self.json(f"submissions/CIK{cik}.json")
        if str(payload.get("cik")).zfill(10) != cik or not is_domestic_issuer(payload):
            raise IntakeError("This issuer has no eligible U.S. exchange-listed 10-K or 10-Q filings.")
        return payload

    def discover(self, cik: str, submissions: dict) -> list[DownloadedResult]:
        company = self.json(f"api/xbrl/companyfacts/CIK{cik}.json", limit=32_000_000)
        if str(company.get("cik")).zfill(10) != cik:
            raise IntakeError("SEC Company Facts returned a different issuer.")
        taxonomy = company.get("facts", {}).get("us-gaap", {})
        recent = submissions["filings"]["recent"]
        results = []
        retrieved = set()
        for accession, form, accepted, end, document in zip(
            recent["accessionNumber"], recent["form"], recent["acceptanceDateTime"],
            recent["reportDate"], recent["primaryDocument"], strict=True,
        ):
            if form not in {"10-K", "10-Q"} or not ACCESSION.fullmatch(accession) or not DOCUMENT.fullmatch(document):
                continue
            try:
                accepted_at = datetime.fromisoformat(accepted.replace("Z", "+00:00"))
                end_date = date.fromisoformat(end)
            except (ValueError, TypeError):
                continue
            if accepted_at.tzinfo is None or not end_date <= accepted_at.date() or accepted_at > datetime.now(timezone.utc):
                continue
            if (form, end) in retrieved:
                continue
            source_facts = {}
            for unit, _, tags in TAGS.values():
                for tag in tags:
                    entries = taxonomy.get(tag, {}).get("units", {}).get(unit, [])
                    source_facts[tag] = [
                        {**item, "val": str(item["val"])}
                        for item in entries if item.get("accn") == accession and "val" in item
                    ]
            raw = json.dumps({
                "cik": cik, "accession": accession, "form": form, "end": end, "document": document, "facts": source_facts,
            }, separators=(",", ":"), sort_keys=True).encode()
            parsed = parse_company_facts(raw, cik, accession)
            if parsed and any(item.period_type in {"annual", "quarter"} for item in parsed.observations):
                url = filing_url(cik, accession, document)
                results.append(DownloadedResult(
                    FilingCandidate(accession, form, accepted_at), "primary", url, raw, parsed, "edgar", PARSER_VERSION, url,
                ))
                retrieved.add((form, end))
            if len(results) >= 10:
                break
        if not results:
            raise IntakeError("No matching USD observations were found in SEC Company Facts.")
        return results


def filing_url(cik: str, accession: str, document: str) -> str:
    if not (re.fullmatch(r"\d{10}", cik) and ACCESSION.fullmatch(accession) and DOCUMENT.fullmatch(document)):
        raise IntakeError("Invalid EDGAR document identifiers.")
    return f"{SEC_ARCHIVES}/{int(cik)}/{accession.replace('-', '')}/{document}"


def parse_company_facts(raw: bytes, cik: str, accession: str) -> ParsedResult | None:
    try:
        data = json.loads(raw)
        if data["cik"] != cik or data["accession"] != accession or data["form"] not in {"10-K", "10-Q"}:
            return None
        filing_end = date.fromisoformat(data["end"])
        annual = data["form"] == "10-K"
        taxonomy = data["facts"]
        observations = []
        for metric, (unit, timing, tags) in TAGS.items():
            by_period = {}
            for tag in tags:
                for item in taxonomy.get(tag, []):
                    if item.get("accn") != accession:
                        continue
                    end = date.fromisoformat(item["end"])
                    start = date.fromisoformat(item["start"]) if item.get("start") else end
                    # Historical comparisons can use the prior-year comparative
                    # in the same accession, but never an unrelated longer period.
                    if end > filing_end or (filing_end - end).days > 390:
                        continue
                    duration = (end - start).days
                    kind = None
                    if timing == "instant" and not item.get("start") and end == filing_end:
                        kind = "instant"
                    elif timing != "instant" and annual and 350 <= duration <= 380:
                        kind = "annual"
                    elif timing != "instant" and not annual and 75 <= duration <= 110:
                        kind = "quarter"
                    elif timing == "cash_flow" and not annual and end == filing_end and 140 <= duration <= 290:
                        kind = "ytd"
                    if not kind or (start, end) in by_period:
                        continue
                    value = Decimal(item["val"])
                    if not value.is_finite() or abs(value) >= Decimal("1e20"):
                        continue
                    scale = "per_share" if unit == "USD/shares" else "million"
                    if scale == "million":
                        value /= Decimal(1_000_000)
                    by_period[start, end] = Observation(
                        metric, start, end, value, str(item["val"]), tag, scale, tag,
                        f"us-gaap:{tag};{unit};{start}/{end}", period_type=kind,
                    )
                if by_period and any(end == filing_end for _, end in by_period):
                    break
            observations.extend(by_period.values())
        return ParsedResult(filing_end, tuple(observations))
    except (KeyError, ValueError, TypeError, InvalidOperation):
        return None
