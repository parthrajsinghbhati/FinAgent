"""Comparable valuation from dated market prices, shareholding and trailing statements."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Callable
import json

from sqlalchemy import select, text

from finagent.config import settings
from finagent.evidence import DownloadedResult, FilingCandidate, IntakeError
from finagent.intake import save_result
from finagent.market_data import RESEARCH_DELAY_DAYS, closing_price, latest_research_date, market_snapshot
from finagent.models import EvidenceRevision, Filing, Issuer
from finagent.nse import IST, NSE_BASE, NseClient, filing_candidates
from finagent.nse_xbrl import PARSER_VERSION, parse_financial_xbrl
from finagent.shareholding import get_share_count
from finagent.statements import FINANCIAL_BASES, load_statement_groups, start_month, statement_format

CRORE = Decimal("10000000")


@dataclass(frozen=True)
class Amount:
    value: Decimal | None
    sources: tuple[dict, ...] = ()
    gap: str | None = None


def missing(reason: str) -> Amount:
    return Amount(None, gap=reason)


def source_value(fact: dict | None, reason: str) -> Amount:
    return Amount(Decimal(fact["value"]), (fact,)) if fact else missing(reason)


def combine(inputs: list[Amount], formula: Callable, invalid: str = "Nonpositive denominator or unsupported input") -> Amount:
    sources = tuple({(s.get("revision_id"), s["official_url"], s["locator"], s["period_end"]): s
                     for item in inputs for s in item.sources}.values())
    gaps = [item.gap for item in inputs if item.value is None]
    if gaps:
        return Amount(None, sources, "; ".join(dict.fromkeys(gaps)))
    value = formula(*(item.value for item in inputs))
    return Amount(value, sources, invalid if value is None else None)


def divide(a, b):
    return a / b if b > 0 else None


def number(value: Decimal | None) -> str | None:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if value is not None else None


def month_end_shift(end: date, months: int) -> date:
    year, offset = divmod(end.year * 12 + end.month - 1 + months, 12)
    month = offset + 1
    return date(year, month, monthrange(year, month)[1])


def trailing_windows(end: date):
    quarter_ends = [month_end_shift(end, -3 * offset) for offset in range(4)]
    quarters = [(start_month(d, 3), d) for d in quarter_ends]
    annual = (start_month(end, 12), end)
    prior_fy_end = date(end.year if end.month > 3 else end.year - 1, 3, 31)
    prior_fy = (start_month(prior_fy_end, 12), prior_fy_end)
    ytd_start = date(prior_fy_end.year, 4, 1)
    prior_ytd = (date(ytd_start.year - 1, 4, 1), month_end_shift(end, -12))
    return annual, quarters, prior_fy, (ytd_start, end), prior_ytd


def trailing_total(end: date, value: Callable, label: str) -> Amount:
    annual, quarters, prior_fy, ytd, prior_ytd = trailing_windows(end)

    exact = value(annual)
    if exact.value is not None:
        return exact
    # Prefer a full set of four distinct, non-overlapping reported quarters.
    quarter_values = [value(window) for window in quarters]
    if all(item.value is not None for item in quarter_values):
        return combine(quarter_values, lambda *values: sum(values))
    bridges = [(prior_fy, ytd, prior_ytd)] if end.month != 3 else []
    for ytd_months in (3, 6, 9):
        fy_end = month_end_shift(end, -ytd_months)
        if fy_end == prior_fy[1]:
            continue
        previous_end = month_end_shift(end, -12)
        bridges.append(((start_month(fy_end, 12), fy_end),
                        (start_month(end, ytd_months), end),
                        (start_month(previous_end, ytd_months), previous_end)))
    for windows in bridges:
        bridge = [value(window) for window in windows]
        if all(item.value is not None for item in bridge):
            return combine(bridge, lambda fiscal, current, previous: fiscal + current - previous)
    return missing(f"No complete, compatible trailing 12-month {label}")


def trailing_metric(groups, metric: str, end: date) -> Amount:
    label = metric.replace("_", " ")

    def value(window):
        return source_value(groups.get(("income", *window), {}).get(metric),
                            f"{label} missing for {window[0]} to {window[1]}")

    return trailing_total(end, value, label)


def trailing_statement_dates(end: date) -> set[date]:
    annual, quarters, fiscal_year, ytd, previous_ytd = trailing_windows(end)
    return {finish for _, finish in (annual, *quarters, fiscal_year, ytd, previous_ytd)}


def targeted_infosys_supplement(db, issuer: Issuer, ends: set[date], cutoff: datetime):
    """Save the missing consolidated NSE filings for the requested dates."""
    if issuer.id != "issuer_infosys" or not issuer.isin:
        return
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": issuer.id})
    existing = set(db.scalars(select(EvidenceRevision.reporting_period_end).join(Filing).where(
        Filing.issuer_id == issuer.id, Filing.provider == "nse", Filing.exhibit == "financials",
        EvidenceRevision.reporting_period_end.in_(ends), Filing.accepted_at <= cutoff,
    )))
    missing_ends = ends - existing
    if not missing_ends:
        return
    try:
        with NseClient() as client:
            payload = json.loads(client.get(NSE_BASE + "/api/integrated-filing-results", params={
                "index": "equities", "symbol": issuer.nse_symbol, "period_ended": "all",
                "type": "Integrated Filing- Financials", "page": 1, "size": 40,
            }))
            candidates = [row for row in filing_candidates(payload, issuer.nse_symbol, "equities")
                          if row["end"] in missing_ends and row["scope"] == "consolidated" and row["accepted_at"] <= cutoff]
            for candidate in candidates[:2 * len(missing_ends)]:
                end = candidate["end"]
                if end not in missing_ends:
                    continue
                raw = client.get(candidate["document"])
                parsed = parse_financial_xbrl(raw, candidate["document"], issuer.nse_symbol, issuer.isin, end, "consolidated")
                if parsed:
                    save_result(db, issuer, DownloadedResult(
                        filing=FilingCandidate(candidate["accession"], "NSE-IF", candidate["accepted_at"]),
                        exhibit="financials", url=candidate["display"], raw=raw, parsed=parsed,
                        provider="nse", parser_version=PARSER_VERSION, document_url=candidate["document"],
                    ), datetime.now(timezone.utc))
                    missing_ends.remove(end)
                    if not missing_ends:
                        break
    except (IntakeError, ValueError):
        pass


def balance_with_supplement(db, issuer, groups, start, end, cutoff):
    balance = groups.get(("balance", None, end), {})
    debt_fields = ("current_borrowings", "noncurrent_borrowings")
    if issuer.id != "issuer_infosys" or all(key in balance for key in debt_fields):
        return balance
    targeted_infosys_supplement(db, issuer, {end}, cutoff)
    supplement = load_statement_groups(db, issuer, start, end, as_of=cutoff, provider="nse").get(("balance", None, end), {})
    anchors = ("total_assets", "owners_equity", "cash_equivalents", "total_equity")
    # A second provider may fill a missing row only if its matching anchors
    # corroborate the selected statement. Do not silently combine restatements.
    if not balance:
        return supplement
    if all(key in balance and key in supplement and Decimal(balance[key]["value"]) == Decimal(supplement[key]["value"])
           for key in anchors):
        return {**balance, **{key: supplement[key] for key in debt_fields if key in supplement and key not in balance}}
    return balance


METRICS = [
    ("closing_price", "Closing price", "per_share", "NSE official unadjusted closing price"),
    ("shares", "Reported shares", "shares", "Filed total or sum of aggregate shareholding categories at the disclosure date"),
    ("market_cap", "Implied market capitalization", "crore", "Closing price × reported shares ÷ 10,000,000"),
    ("revenue", "Trailing revenue from operations", "crore", "Sum of four reported quarters or annual + current YTD − comparative YTD"),
    ("earnings", "Trailing earnings attributable to owners", "crore", "Trailing 12-month owner-attributable profit"),
    ("ebitda", "Trailing operating EBITDA proxy", "crore", "Trailing revenue − total expenses + finance costs + depreciation and amortisation"),
    ("book_equity", "Owners' book equity", "crore", "Equity attributable to owners at the selected statement date"),
    ("borrowings", "Reported borrowings", "crore", "Current borrowings + non-current borrowings"),
    ("cash", "Cash and cash equivalents", "crore", "Reported consolidated cash and cash equivalents"),
    ("ev", "Enterprise value proxy", "crore", "Market capitalization + reported borrowings + non-controlling interest − cash and cash equivalents"),
    ("pe", "P/E", "multiple", "Implied market capitalization ÷ trailing owner-attributable profit"),
    ("pb", "P/B", "multiple", "Implied market capitalization ÷ owners' book equity"),
    ("ps", "P/S", "multiple", "Implied market capitalization ÷ trailing revenue from operations"),
    ("ev_revenue", "EV/Revenue proxy", "multiple", "Enterprise value proxy ÷ trailing revenue from operations"),
    ("ev_ebitda", "EV/EBITDA proxy", "multiple", "Enterprise value proxy ÷ trailing operating EBITDA proxy"),
]


def compute_valuation(price: dict | None, shares: dict | None, groups: dict, balance: dict, end: date):
    scope, basis = statement_format(groups)
    def trailing(metric):
        return trailing_metric(groups, metric, end)

    def snapshot(metric):
        return source_value(balance.get(metric), f"{metric.replace('_', ' ')} unavailable at selected statement date")

    values = {
        "closing_price": source_value(price, "No verified closing price for the matched security"),
        "shares": Amount(shares["value"], tuple(shares["sources"])) if shares else missing("No eligible shareholding disclosure"),
        "revenue": trailing("revenue_from_operations"),
        "earnings": trailing("profit_attributable_to_owners"),
        "book_equity": snapshot("owners_equity"),
        "cash": snapshot("cash_equivalents"),
    }
    if basis == "Banking":
        values["earnings"] = trailing("bank_profit_after_tax")
        values["book_equity"] = combine([snapshot("bank_capital"), snapshot("bank_reserves_and_surplus")], lambda a, b: a + b)
    if scope == "standalone" and values["earnings"].value is None:
        fallback = "insurance_profit_after_tax" if basis in {"Life insurance", "General insurance"} else "net_profit"
        values["earnings"] = trailing(fallback)
    values["market_cap"] = combine([values["closing_price"], values["shares"]], lambda p, s: p * s / CRORE)
    values["ebitda"] = combine([values["revenue"], trailing("total_expenses"), trailing("finance_costs"),
                                  trailing("depreciation_amortisation")], lambda r, e, f, d: r - e + f + d)
    values["borrowings"] = combine([snapshot("current_borrowings"), snapshot("noncurrent_borrowings")], lambda a, b: a + b)
    values["minority"] = snapshot("noncontrolling_interest")
    if values["minority"].value is None:
        values["minority"] = combine([snapshot("total_equity"), snapshot("owners_equity")],
                                     lambda total, owners: total - owners if total >= owners else None)
    values["ev"] = combine([values["market_cap"], values["borrowings"], values["minority"], values["cash"]],
                           lambda m, d, n, c: m + d + n - c)
    for key, numerator, denominator in [
        ("pe", "market_cap", "earnings"), ("pb", "market_cap", "book_equity"), ("ps", "market_cap", "revenue"),
        ("ev_revenue", "ev", "revenue"), ("ev_ebitda", "ev", "ebitda"),
    ]:
        values[key] = combine([values[numerator], values[denominator]],
                              lambda n, d: divide(n, d) if n > 0 else None)
    if basis in FINANCIAL_BASES or basis == "REIT/InvIT":
        for key in ("ebitda", "ev", "ps", "ev_revenue", "ev_ebitda"):
            values[key] = missing(f"This multiple or operating proxy is unavailable for {basis} filings.")
        if "reported_total_borrowings" in balance:
            values["borrowings"] = snapshot("reported_total_borrowings")
    return values


def valuation_subject(db, issuer, start, end, session, cutoff):
    groups = load_statement_groups(db, issuer, start, end, as_of=cutoff, additional_ends=trailing_statement_dates(end))
    balance = balance_with_supplement(db, issuer, groups, start, end, cutoff)
    price = closing_price(db, session, issuer) if session else None
    shares = get_share_count(db, issuer, cutoff) if session else None
    values = compute_valuation(price, shares, groups, balance, end)
    scope, basis = statement_format(groups)
    formulas = {}
    if basis == "Banking":
        formulas["book_equity"] = "Reported bank capital + reserves and surplus"
        formulas["earnings"] = "Trailing profit after taxes, minority interest and share of profit or loss of associates"
        formulas["pe"] = "Implied market capitalization ÷ trailing reported bank profit after tax"
    if scope == "standalone" and basis != "Banking":
        formulas["earnings"] = "Trailing standalone profit after tax"
    if basis in FINANCIAL_BASES and "reported_total_borrowings" in balance:
        formulas["borrowings"] = "Reported aggregate borrowings"
    return {
        "issuer_id": issuer.id, "symbol": issuer.nse_symbol, "name": issuer.name, "industry": issuer.industry,
        "scope": scope, "basis": basis,
        "share_count_date": shares["date"] if shares else None,
        "rows": [{"key": key, "label": label, "scale": scale, "formula": formulas.get(key, formula),
                  "value": number(values[key].value), "inputs": list(values[key].sources), "gap": values[key].gap}
                 for key, label, scale, formula in METRICS],
    }, values


def implied_prices(primary, peer):
    results = []
    for multiple, driver, label in [
        ("pe", "earnings", "P/E"), ("pb", "book_equity", "P/B"), ("ps", "revenue", "P/S"),
        ("ev_ebitda", "ebitda", "EV/EBITDA proxy"),
    ]:
        if multiple == "ev_ebitda":
            inputs = [peer[multiple], primary[driver], primary["borrowings"], primary["minority"], primary["cash"], primary["shares"]]
            result = combine(inputs, lambda m, d, debt, minority, cash, shares: divide((m * d - debt - minority + cash) * CRORE, shares)
                             if m > 0 and d > 0 and (m * d - debt - minority + cash) > 0 else None)
            formula = "(Peer EV/EBITDA × primary EBITDA − borrowings − non-controlling interest + cash) × 10,000,000 ÷ reported shares"
        else:
            result = combine([peer[multiple], primary[driver], primary["shares"]],
                             lambda m, d, shares: divide(m * d * CRORE, shares) if m > 0 and d > 0 else None)
            formula = f"Peer {label} × primary matched financial measure × 10,000,000 ÷ reported shares"
        results.append({"label": label, "value": number(result.value), "scale": "per_share",
                        "formula": formula, "inputs": list(result.sources), "gap": result.gap})
    return results


def valuation_snapshot(db, price_date):
    if price_date and price_date > latest_research_date():
        raise ValueError("Choose a historical research date at least 30 days before today.")
    session = market_snapshot(db, price_date) if settings.data_mode == "live" else None
    cutoff = datetime.combine(session.trade_date, time(15, 30), IST).astimezone(timezone.utc) if session else datetime.now(timezone.utc)
    return session, cutoff


def valuation_report(db, issuer, peer, start, end, price_date=None):
    session, cutoff = valuation_snapshot(db, price_date)
    if settings.data_mode != "live":
        empty = compute_valuation(None, None, {}, {}, end)
        primary = {"issuer_id": issuer.id, "name": issuer.name, "symbol": issuer.nse_symbol,
                   "industry": issuer.industry, "share_count_date": None,
                   "rows": [{"key": key, "label": label, "scale": scale, "formula": formula,
                             "value": None, "inputs": [], "gap": empty[key].gap} for key, label, scale, formula in METRICS]}
        return {"primary": primary, "peer": None, "price_date": None, "price_source": None,
                "latest_eligible_date": latest_research_date().isoformat(), "research_delay_days": RESEARCH_DELAY_DAYS,
                "period_end": end.isoformat(), "implied_prices": [], "peer_gap": "Fixture mode has no market price archive."}
    subjects = [issuer] + ([peer] if peer else [])
    outputs = {subject.id: valuation_subject(db, subject, start, end, session, cutoff)
               for subject in sorted(subjects, key=lambda subject: subject.id)}
    primary, values = outputs[issuer.id]
    comparison, implied, gap = None, [], None
    if peer:
        comparison, peer_values = outputs[peer.id]
        if not issuer.industry or issuer.industry != peer.industry:
            gap = "Different industry classifications. Review individual multiples independently."
        else:
            if not primary["basis"] or (primary["basis"], primary["scope"]) != (comparison["basis"], comparison["scope"]):
                gap = "Different or unavailable statement formats or reporting scopes. Review individual multiples independently."
            else:
                implied = implied_prices(values, peer_values)
                if primary["basis"] in FINANCIAL_BASES:
                    implied = implied[:2]
    return {
        "primary": primary, "peer": comparison, "price_date": session.trade_date.isoformat() if session else None,
        "price_source": session.official_url if session else None,
        "latest_eligible_date": latest_research_date().isoformat(), "research_delay_days": RESEARCH_DELAY_DAYS,
        "period_end": end.isoformat(), "implied_prices": implied,
        "peer_gap": gap, "cutoff": cutoff.isoformat(),
    }
