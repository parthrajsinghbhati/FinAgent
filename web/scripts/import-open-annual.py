"""Build the public annual-statement snapshot from the pinned Phddata checkout."""

import argparse
import json
import math
import re
import subprocess
from pathlib import Path


REVISION = "51a6909436220536e7aedf91bcf1d3624b80776c"
SOURCE = "https://github.com/PhdSatyam/Phddata"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
SCOPES = ("consolidated", "standalone")
FIELDS = (
    ("revenue_from_operations", "Revenue from operations", "income"),
    ("total_income", "Total income", "income"),
    ("total_expenses", "Total expenses", "income"),
    ("profit_before_tax", "Profit before tax", "income"),
    ("profit_for_year", "Profit for the year", "income"),
    ("pat_attributable_owners", "Profit attributable to owners", "income"),
    ("eps_basic", "Basic earnings per share", "income"),
    ("total_assets", "Total assets", "balance"),
    ("total_current_assets", "Current assets", "balance"),
    ("total_equity", "Total equity", "balance"),
    ("cash_and_equivalents", "Cash and cash equivalents", "balance"),
    ("total_current_liabilities", "Current liabilities", "balance"),
    ("total_non_current_liabilities", "Non-current liabilities", "balance"),
    ("current_borrowings", "Current borrowings", "balance"),
    ("non_current_borrowings", "Non-current borrowings", "balance"),
    ("cfo", "Cash flow from operations", "cash"),
    ("cfi", "Cash flow from investing", "cash"),
    ("cff", "Cash flow from financing", "cash"),
    ("capex", "Capital expenditure as reported", "cash"),
    ("net_change_in_cash", "Net change in cash", "cash"),
)


def usable_rows(source, symbol):
    if source["s"] != symbol:
        raise ValueError(f"Dataset symbol does not match its file: {symbol}")
    years = source["years"]
    if years != sorted(set(years)) or any(type(year) is not int for year in years):
        raise ValueError(f"Invalid year sequence: {symbol}")
    scopes = {}
    for scope in SCOPES:
        if scope not in source["b"]:
            continue
        data = source["b"][scope]
        selected = {key: data["x"][key] for key, *_ in FIELDS if key in data["x"]}
        if any(len(series) != len(years) for series in selected.values()):
            raise ValueError(f"Statement and fiscal-year lengths differ: {symbol}/{scope}")
        statements = []
        for index, year in enumerate(years):
            if year in data["o"]:
                continue
            values = {key: series[index] for key, series in selected.items()
                      if type(series[index]) in (int, float) and math.isfinite(series[index])}
            if values:
                statements.append({"year": year, "calendarYear": year in data["cal"], "values": values})
        if statements:
            scopes[scope] = statements[-5:]
    return scopes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    revision = subprocess.check_output(["git", "-C", str(args.checkout), "rev-parse", "HEAD"], text=True).strip()
    if revision != REVISION or LICENSE not in (args.checkout / "LICENSE").read_text():
        raise SystemExit("Use the pinned Phddata revision with its published data license.")
    companies = {}
    for file in sorted((args.checkout / "data/f").glob("*.json")):
        if not re.fullmatch(r"[A-Z0-9&_-]{1,20}", file.stem):
            raise ValueError(f"Unexpected ticker: {file.stem}")
        source = json.loads(file.read_text())
        scopes = usable_rows(source, file.stem)
        if scopes:
            companies[file.stem] = {"name": source["name"], "kind": source["kind"], "scopes": scopes}
    if len(companies) < 500:
        raise SystemExit("The dataset checkout is incomplete.")
    snapshot = {"source": SOURCE, "revision": REVISION, "license": LICENSE, "fields": FIELDS, "companies": companies}
    target = Path(__file__).resolve().parents[1] / "data/open-annual.json"
    target.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
    print(f"Included {len(companies)} public company statements in {target.name}.")


if __name__ == "__main__":
    main()
