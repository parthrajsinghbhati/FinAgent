"""Check source metadata and reconcile published values across live NSE issuers."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
import json
import re
from urllib.parse import urlsplit

import httpx

from finagent.release_smoke import require

ISSUERS = ("LT", "BHARTIARTL", "TATAPOWER", "DRREDDY", "ASIANPAINT", "MARUTI", "SUNPHARMA",
           "ICICIBANK", "HDFCLIFE", "SBIN", "DLF", "ADANIPORTS")
MULTIPLES = {"pe": ("market_cap", "earnings"), "pb": ("market_cap", "book_equity"),
             "ps": ("market_cap", "revenue"), "ev_revenue": ("ev", "revenue"), "ev_ebitda": ("ev", "ebitda")}
SOURCE_HOSTS = {"nsearchives.nseindia.in", "nsearchives.nseindia.com", "www.sec.gov", "sec.gov"}


def get(client, path, params=None):
    return client.get(path, params=params).raise_for_status().json()


def find_issuer(client, symbol):
    rows = get(client, "/v1/issuers", {"q": symbol})
    issuer = next((row for row in rows if row["nse_symbol"] == symbol), None)
    require(issuer is not None, f"{symbol} was absent from the catalog.")
    return issuer


def check_source(source, cutoff=None):
    url = urlsplit(source["official_url"])
    require(url.scheme == "https" and url.netloc in SOURCE_HOSTS, "Unexpected source URL.")
    require(bool(source.get("locator")) and bool(re.fullmatch(r"[a-f0-9]{64}", source["content_hash"])),
            "A source lacked its row locator or document hash.")
    if cutoff and source.get("accepted_at"):
        require(datetime.fromisoformat(source["accepted_at"]) <= cutoff, "A source was published after the snapshot.")


def check_rows(rows, cutoff=None):
    for row in rows:
        if row["value"] is None:
            require(bool(row["gap"]), "An unavailable calculation lacked a gap reason.")
        else:
            require(bool(row["inputs"]), "A published calculation lacked input evidence.")
        for source in row["inputs"]:
            check_source(source, cutoff)


def reconcile(actual, expected, detail, tolerance="0.02"):
    require(abs(Decimal(actual) - expected) <= Decimal(tolerance), detail)


def review_company(client, symbol, args):
    issuer = find_issuer(client, symbol)
    root = f"/v1/issuers/{issuer['id']}/periods"
    response = client.get(root).raise_for_status()
    report = {"symbol": symbol, "industry": issuer["industry"], "intake": response.headers.get("X-Intake-Status")}
    start, end = args.period_start, args.period_end
    if not any(row["period_start"] == start and row["period_end"] == end for row in response.json()):
        return {**report, "coverage_gap": response.headers.get("X-Intake-Message") or "Requested period is not indexed."}

    period = f"{root}/{end}"
    parameters = {"period_start": start}
    facts = get(client, period + "/facts", parameters)
    require(bool(facts) and all(fact["source_mode"] == "live" for fact in facts), "Live indexed facts are missing.")
    for fact in facts:
        check_source(fact)
    fundamentals = get(client, period + "/fundamentals", parameters)
    check_rows(fundamentals["ratios"])
    for section in fundamentals["statements"].values():
        for source in section:
            check_source(source)

    price_parameters = {**parameters, "price_date": args.price_date}
    valuation = get(client, period + "/valuation", price_parameters)
    require(valuation["price_date"] in {None, args.price_date}, "The actual closing session differs from the review date.")
    cutoff = datetime.fromisoformat(valuation["cutoff"]) if valuation.get("cutoff") else None
    rows = {row["key"]: row for row in valuation["primary"]["rows"]}
    check_rows(rows.values(), cutoff)

    def amount(key):
        return Decimal(rows[key]["value"])

    if rows["market_cap"]["value"] is not None:
        reconcile(amount("market_cap"), amount("closing_price") * amount("shares") / 10_000_000,
                  "Market capitalization did not reconcile.", "0.01")
    for key, (numerator, denominator) in MULTIPLES.items():
        if rows[key]["value"] is not None:
            reconcile(amount(key), amount(numerator) / amount(denominator), f"{key} did not reconcile.")
    report.update(basis=fundamentals["basis"], scope=fundamentals["scope"],
                  statement_sections=fundamentals["statement_coverage"], verified_ratios=fundamentals["verified_ratio_count"],
                  pricing_session=valuation["price_date"], market_cap_available=rows["market_cap"]["value"] is not None,
                  verified_multiples=[key for key in MULTIPLES if rows[key]["value"] is not None],
                  multiple_gaps={key: rows[key]["gap"] for key in MULTIPLES if rows[key]["value"] is None})
    if args.dcf:
        dcf = get(client, period + "/dcf", price_parameters)
        check_rows(dcf["inputs"], cutoff)
        scenario = dcf["scenario"]
        if scenario:
            price = max(Decimal(0), Decimal(scenario["equity_value"])) * 10_000_000 / amount("shares")
            reconcile(scenario["per_share"], price, "DCF equity value per share did not reconcile.")
            require(len(scenario["forecast"]) == 5 and scenario["sensitivity"][1]["values"][1] == scenario["per_share"],
                    "The DCF sensitivity center differs from the base scenario.")
        report["dcf"] = {"scenario_available": scenario is not None, "gap": dcf["gap"]}
    return report


def review_risk(client, symbols, end):
    primary, peer = [find_issuer(client, symbol) for symbol in symbols]
    report = get(client, f"/v1/issuers/{primary['id']}/risk",
                 {"peer_issuer_id": peer["id"], "end": end, "days": 45, "weight": 100})
    result = {"pair": symbols, "observations": report["observations"], "gap": report["gap"], "warnings": report["warnings"]}
    if report["gap"]:
        return result
    for row in report["sources"]:
        for name in ("primary", "benchmark", "peer"):
            if row[name]:
                check_source(row[name])
    layers = {row["key"]: row for row in report["series"]}
    require(len(report["sources"]) == report["observations"] + 1, "Risk citations do not cover all aligned sessions.")
    if "portfolio" in layers:
        require(layers["portfolio"]["period_return"] == layers["primary"]["period_return"],
                "The 100% allocation did not reproduce the primary return.")
    return {**result, "portfolio_available": "portfolio" in layers, "corporate_actions": report["actions"]}


def run(args):
    with httpx.Client(base_url=args.api, timeout=240) as client:
        require(get(client, "/ready")["data_mode"] == "live", "This review requires a dedicated live-mode API.")

        def review(symbol):
            try:
                return review_company(client, symbol, args)
            except (httpx.HTTPError, RuntimeError, KeyError, ArithmeticError, ValueError) as error:
                return {"symbol": symbol, "error": str(error)}

        with ThreadPoolExecutor(max_workers=3) as pool:
            companies = list(pool.map(review, args.symbols or ISSUERS))
        risk = review_risk(client, args.risk_pair, args.price_date) if args.risk_pair else None
    print(json.dumps({"period_start": args.period_start, "period_end": args.period_end, "price_date": args.price_date,
                      "companies": companies, "risk": risk}, indent=2))
    return 1 if any("error" in issuer for issuer in companies) else 0


def normalized_date(value):
    return date.fromisoformat(value).isoformat()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8002")
    for name in ("period-start", "period-end", "price-date"):
        parser.add_argument("--" + name, required=True, type=normalized_date)
    parser.add_argument("--dcf", action="store_true")
    parser.add_argument("--risk-pair", nargs=2, metavar=("PRIMARY", "PEER"))
    parser.add_argument("symbols", nargs="*")
    raise SystemExit(run(parser.parse_args()))


if __name__ == "__main__":
    main()
