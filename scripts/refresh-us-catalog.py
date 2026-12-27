"""Filter the SEC exchange catalog using the SEC submissions archive."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from finagent.us_scope import US_EXCHANGES, is_domestic_issuer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exchange_catalog", type=Path)
    parser.add_argument("submissions_archive", type=Path)
    args = parser.parse_args()
    catalog = json.loads(args.exchange_catalog.read_text())
    if catalog["fields"] != ["cik", "name", "ticker", "exchange"]:
        raise ValueError("Unexpected SEC catalog format.")
    eligible = {}
    rows = []
    with ZipFile(args.submissions_archive) as archive:
        for row in catalog["data"]:
            cik, _, _, exchange = row
            if exchange not in US_EXCHANGES:
                continue
            if cik not in eligible:
                try:
                    with archive.open(f"CIK{cik:010d}.json") as file:
                        eligible[cik] = is_domestic_issuer(json.load(file))
                except KeyError:
                    eligible[cik] = False
            if eligible[cik]:
                rows.append(row)
    output = ROOT / "web" / "data" / "sec-listed-companies.json"
    output.write_text("[\n" + ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n]\n")
    print(f"Catalog contains {len(rows)} exchange listings across {sum(eligible.values())} U.S. issuers.")


if __name__ == "__main__":
    main()
