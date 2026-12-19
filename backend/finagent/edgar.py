"""Bounded EDGAR discovery for the Infosys quarterly results exhibit."""

import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from finagent.evidence import DownloadedResult, FilingCandidate, IntakeError
from finagent.infosys import PARSER_VERSION, parse_infosys

SEC_DATA = "https://data.sec.gov"
SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
ACCESSION = re.compile(r"\d{10}-\d{2}-\d{6}")
EXHIBIT = re.compile(r"EX-99\.(\d+)(?:\s|$)", re.I)
MAX_DOCUMENT_BYTES = 5_000_000
_request_lock = threading.Lock()
_last_request = 0.0


def eligible_filings(payload: dict, cik: str) -> list[FilingCandidate]:
    try:
        if str(payload["cik"]).zfill(10) != cik:
            raise IntakeError("EDGAR returned a different issuer.")
        recent = payload["filings"]["recent"]
        rows = zip(recent["accessionNumber"], recent["form"], recent["acceptanceDateTime"], strict=True)
        filings = [
            FilingCandidate(accession, form, datetime.fromisoformat(accepted.replace("Z", "+00:00")))
            for accession, form, accepted in rows
            if form in {"6-K", "6-K/A"} and ACCESSION.fullmatch(accession)
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise IntakeError("EDGAR submissions could not be validated.") from exc
    return sorted(filings, key=lambda filing: filing.accepted_at, reverse=True)


def exhibit_links(index: bytes, archive_path: str) -> list[tuple[str, str]]:
    candidates = []
    soup = BeautifulSoup(index, "html.parser")
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 4:
            continue
        description = cells[1].get_text(" ", strip=True).lower()
        match = EXHIBIT.match(cells[3].get_text(" ", strip=True))
        anchor = cells[2].find("a", href=True)
        if not match or not anchor:
            continue
        # Infosys labels the full Ind AS statement as the form of release
        # to stock exchanges. Also consider explicitly described results.
        if not any(term in description for term in ("release to stock exchange", "financial result", "ind as", "ind-as")):
            continue
        href = anchor["href"]
        prefix = urlsplit(archive_path).path + "/"
        path = urlsplit(href)
        if path.scheme or path.netloc or path.query or path.fragment or not path.path.startswith(prefix):
            continue
        filename = path.path[len(prefix):]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.html?", filename, re.I):
            continue
        candidates.append((f"99.{int(match.group(1)):02d}", archive_path + "/" + filename))
    return candidates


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

    def get(self, url: str) -> bytes:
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
                            if len(content) > MAX_DOCUMENT_BYTES:
                                raise IntakeError("EDGAR document exceeded the download limit.")
                        return bytes(content)
                time.sleep(delay)
            except httpx.HTTPError as exc:
                if attempt == 1:
                    raise IntakeError("EDGAR request failed.") from exc
                time.sleep(1)
        raise IntakeError("EDGAR request failed.")

    def discover_infosys(self, cik: str) -> list[DownloadedResult]:
        import json

        try:
            payload = json.loads(self.get(f"{SEC_DATA}/submissions/CIK{cik}.json"))
        except ValueError as exc:
            raise IntakeError("EDGAR did not return valid submissions JSON.") from exc
        now = datetime.now(timezone.utc)
        results = []
        for filing in eligible_filings(payload, cik)[:12]:
            if filing.accepted_at > now:
                continue
            base = f"{SEC_ARCHIVES}/{int(cik)}/{filing.accession.replace('-', '')}"
            index = self.get(f"{base}/{filing.accession}-index.htm")
            for exhibit, url in exhibit_links(index, base)[:3]:
                raw = self.get(url)
                parsed = parse_infosys(raw)
                if parsed and parsed.period_end <= filing.accepted_at.date():
                    results.append(DownloadedResult(filing, exhibit, url, raw, parsed, "edgar", PARSER_VERSION, url))
            # Obtain two different reporting quarters, with the newest
            # accepted filings considered first. The parser identifies periods.
            if len({result.parsed.period_end for result in results}) >= 2:
                break
        if not results:
            raise IntakeError("No eligible consolidated Infosys quarterly results found.")
        return results
