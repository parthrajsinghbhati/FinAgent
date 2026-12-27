"""Scope newly indexed evidence and investigations to the U.S. workspace."""

import re

SOURCE_MODE = "us"
SEC_CONTACT = "FinAgent Delta parthrajsinghbhati@gmail.com"
US_EXCHANGES = {"Nasdaq", "NYSE", "NYSE American", "CBOE"}
US_STATES = set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV "
    "NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)


def us_issuer_id(value: str) -> bool:
    return re.fullmatch(r"issuer_us_\d{10}", value) is not None


def is_domestic_issuer(submissions: dict) -> bool:
    business = submissions.get("addresses", {}).get("business", {})
    return (
        business.get("stateOrCountry") in US_STATES
        and bool(US_EXCHANGES.intersection(submissions.get("exchanges") or []))
        and bool({"10-K", "10-Q"}.intersection(submissions.get("filings", {}).get("recent", {}).get("form") or []))
    )
