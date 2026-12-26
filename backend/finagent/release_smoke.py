"""Run the read-only acceptance checks against a running fixture staging stack."""

import argparse
from decimal import Decimal
from time import perf_counter

import httpx
from bs4 import BeautifulSoup

INFY = "issuer_infosys"
WIPRO = "issuer_wipro"
START = "2026-07-01"
END = "2026-09-30"


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise RuntimeError(detail)


def run_smoke(api_url: str, web_url: str) -> None:
    started = perf_counter()
    with httpx.Client(base_url=api_url, timeout=20) as api, httpx.Client(base_url=web_url, timeout=20) as web:
        require(api.get("/health").raise_for_status().json()["status"] == "ok", "API health failed.")
        ready = api.get("/ready").raise_for_status()
        require(bool(ready.headers.get("X-Request-ID")), "Missing request ID on readiness.")
        require(ready.json()["data_mode"] == "fixture", "The smoke test requires isolated fixture mode.")
        print("PASS · API health, fixture readiness and request IDs", flush=True)

        search = api.get("/v1/issuers", params={"q": "wipro", "limit": 3}).raise_for_status().json()
        require(search and search[0]["id"] == WIPRO, "Catalog did not rank the exact Wipro symbol first.")
        periods = api.get(f"/v1/issuers/{INFY}/periods").raise_for_status()
        require(periods.headers.get("X-Intake-Status") == "fixture", "Expected fixture intake marker.")
        require(any(item["period_start"] == START and item["period_end"] == END for item in periods.json()),
                "Expected reporting period missing.")
        base = f"/v1/issuers/{INFY}/periods/{END}"
        historical = api.get(base + "/historical", params={"period_start": START}).raise_for_status().json()
        row = next(item for item in historical["rows"] if item["metric"] == "revenue_from_operations")
        require(Decimal(row["growth_percent"]) == Decimal("10.69") and bool(row["current"]["locator"]),
                "Historical growth or its source locator is incorrect.")
        peer = api.get(base + "/peer", params={"period_start": START, "peer_issuer_id": WIPRO}).raise_for_status().json()
        row = next(item for item in peer["rows"] if item["metric"] == "revenue_from_operations")
        require(Decimal(row["spread"]) == Decimal("24491.3") and
                all(row[side]["source"]["locator"] for side in ("primary", "peer")),
                "Peer spread or an independent source locator is incorrect.")
        print("PASS · issuer search, reporting periods, cited historical and peer values", flush=True)

        response = api.get("/v1/reports")
        require(response.status_code in {401, 503} and "no-store" in response.headers.get("Cache-Control", ""),
                "Private reports were not denied or lacked private cache headers.")
        response = api.get(f"/v1/issuers/{INFY}/periods/1900-01-01/historical")
        require(response.status_code == 404, "Unavailable reporting period did not return a gap.")
        print("PASS · anonymous private access denied and absent periods rejected", flush=True)

        scenarios = [
            ("historical", "Historical comparison", None),
            ("peer", "Peer comparison", None),
            ("fundamentals", "Financial statements & ratios", None),
            ("valuation", "Comparable company valuation", "Fixture mode has no market price archive."),
            ("dcf", "Discounted cash flow", "Fixture mode has no live cash-flow or market archive."),
            ("risk", "Market risk and portfolio", "Fixture mode has no historical market archive."),
        ]
        for view, title, gap in scenarios:
            response = web.get("/", params={"q": "INFY", "issuer": INFY, "quarter": END, "start": START,
                                            "peer": WIPRO, "view": view}).raise_for_status()
            page = BeautifulSoup(response.text, "html.parser")
            headings = {item.get_text(" ", strip=True) for item in page.select("h1, h2, h3")}
            require(any(heading.startswith(title) for heading in headings), f"Missing heading in {view}.")
            require(bool(page.select_one('a[aria-label="FinAgent Delta home"][href="/"]')), "The logo does not link home.")
            company_page = page.get_text(" ", strip=True)
            require(company_page.find("Ask FinAgent") >= 0 and company_page.index("Ask FinAgent") < company_page.index(title),
                    f"The question panel must precede the {view} results.")
            if gap:
                require(gap in page.get_text(" ", strip=True), f"The fixture gap is missing from {view}.")
        print("PASS · six web views render through the staging API", flush=True)
    print(f"Staging smoke passed in {perf_counter() - started:.2f}s.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8001")
    parser.add_argument("--web", default="http://localhost:3001")
    args = parser.parse_args()
    run_smoke(args.api, args.web)


if __name__ == "__main__":
    main()
