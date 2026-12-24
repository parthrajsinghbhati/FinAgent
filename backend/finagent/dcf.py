"""Cited operating-company cash-flow scenarios and conditional research findings."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from finagent.config import settings
from finagent.statements import load_statement_groups, statement_format
from finagent.valuation import (
    Amount, CRORE, combine, latest_research_date, missing, number, source_value,
    targeted_infosys_supplement, trailing_statement_dates, trailing_total,
    trailing_windows, valuation_snapshot, valuation_subject,
)

HUNDRED = Decimal(100)
STEP = Decimal("0.01")
FORECAST_YEARS = 5

CAPEX_LINES = ("purchase_ppe", "sale_ppe", "purchase_intangibles", "sale_intangibles",
               "purchase_intangibles_development", "sale_intangibles_development")


class DcfAssumptions(BaseModel):
    risk_free: Decimal = Field(Decimal("6.5"), ge=0, le=25, decimal_places=4)
    beta: Decimal = Field(Decimal("1"), ge=0, le=5, decimal_places=4)
    equity_premium: Decimal = Field(Decimal("5.5"), ge=0, le=25, decimal_places=4)
    cost_of_debt: Decimal = Field(Decimal("8"), ge=0, le=40, decimal_places=4)
    tax_rate: Decimal = Field(Decimal("25"), ge=0, le=50, decimal_places=4)
    forecast_growth: Decimal = Field(Decimal("7"), ge=-30, le=35, decimal_places=4)
    terminal_growth: Decimal = Field(Decimal("3"), ge=-2, le=6, decimal_places=4)

    @property
    def cost_of_equity(self) -> Decimal:
        return (self.risk_free + self.beta * self.equity_premium) / HUNDRED


def cash_flow_base(groups, end: date, tax_rate: Decimal) -> Amount:
    def cash_flow(window):
        group = groups.get(("cash_flow", *window), {})

        def fact(key):
            return source_value(group.get(key), f"Missing {key.replace('_', ' ')} for {window[0]} to {window[1]}")

        capex = combine([fact(key) for key in CAPEX_LINES],
                        lambda p, s, i, si, d, sd: p - s + i - si + d - sd)
        return combine([fact("operating_cash_flow"), fact("operating_interest_paid"),
                        capex, fact("financing_lease_payments")],
                       lambda cfo, interest, net_capex, lease: cfo + interest * (1 - tax_rate) - net_capex - lease)

    return trailing_total(end, cash_flow, "operating cash flow, net capex, interest and financing lease payments")


def blended_discount(equity: Decimal, borrowings: Decimal, cost_of_equity: Decimal,
                     cost_of_debt_after_tax: Decimal) -> Decimal | None:
    if equity <= 0 or borrowings < 0:
        return None
    return (equity * cost_of_equity + borrowings * cost_of_debt_after_tax) / (equity + borrowings)


def discounted_value(forecast: list[Decimal], wacc: Decimal, terminal_growth: Decimal,
                     bridge: Decimal, shares: Decimal):
    if wacc <= max(Decimal(0), terminal_growth):
        return None
    discounted = [cash / (1 + wacc) ** year for year, cash in enumerate(forecast, 1)]
    terminal_value = forecast[-1] * (1 + terminal_growth) / (wacc - terminal_growth)
    terminal_pv = terminal_value / (1 + wacc) ** len(forecast)
    firm_value = sum(discounted) + terminal_pv
    equity_value = firm_value + bridge
    return discounted, terminal_value, terminal_pv, firm_value, equity_value, max(equity_value, Decimal(0)) * CRORE / shares


def evidence_row(label, value: Amount, scale, formula):
    return {"label": label, "value": number(value.value), "inputs": list(value.sources),
            "gap": value.gap, "scale": scale, "formula": formula}


def dcf_report(db, issuer, peer, start, end, price_date, assumptions: DcfAssumptions):
    session, cutoff = valuation_snapshot(db, price_date)
    after_tax_debt = assumptions.cost_of_debt / HUNDRED * (1 - assumptions.tax_rate / HUNDRED)
    report = {
        "symbol": issuer.nse_symbol,
        "period_end": end.isoformat(),
        "price_date": session.trade_date.isoformat() if session else None,
        "latest_eligible_date": latest_research_date().isoformat(),
        "assumptions": assumptions.model_dump(mode="json"),
        "cost_of_equity": number(assumptions.cost_of_equity * HUNDRED),
        "after_tax_cost_of_debt": number(after_tax_debt * HUNDRED),
        "wacc": None, "inputs": [], "scenario": None, "assessment": [], "gap": None,
    }
    if settings.data_mode != "live":
        return {**report, "gap": "Fixture mode has no live cash-flow or market archive."}
    if not session:
        return {**report, "gap": "No eligible historical NSE closing session was found."}

    if issuer.id == "issuer_infosys":
        annual, _, fiscal_year, _, previous_ytd = trailing_windows(end)
        targeted_infosys_supplement(db, issuer, {annual[1], fiscal_year[1], previous_ytd[1]}, cutoff)
        # Finish the targeted filing refresh before acquiring locks for two subjects.
        db.commit()

    subjects = [issuer] + ([peer] if peer else [])
    results = {subject.id: valuation_subject(db, subject, start, end, session, cutoff)
               for subject in sorted(subjects, key=lambda subject: subject.id)}
    primary, values = results[issuer.id]
    comparison, peer_values = results[peer.id] if peer else (None, None)
    eligible = primary["basis"] in {"Ind AS", "Non-Ind AS"}
    unsupported = "This operating-company DCF requires a verified nonfinancial statement format."
    base = missing(unsupported)
    if eligible:
        groups = load_statement_groups(db, issuer, start, end, as_of=cutoff,
                                       additional_ends=trailing_statement_dates(end), provider="nse")
        if statement_format(groups) != (primary["scope"], primary["basis"]):
            base = missing("A matching accounting basis and reporting scope was unavailable for NSE cash flows.")
        else:
            base = cash_flow_base(groups, end, assumptions.tax_rate / HUNDRED)
    bridge = combine([values[key] for key in ("cash", "borrowings", "minority")], lambda cash, debt, nci: cash - debt - nci)
    wacc = combine([values["market_cap"], values["borrowings"]],
                   lambda equity, debt: blended_discount(equity, debt, assumptions.cost_of_equity, after_tax_debt),
                   "The market equity and reported debt weights are unavailable or invalid.")
    comparable = (comparison and primary["industry"] and primary["industry"] == comparison["industry"]
                  and (primary["scope"], primary["basis"]) == (comparison["scope"], comparison["basis"]))
    report["inputs"] = [
        evidence_row("Trailing cash flow to the firm proxy", base, "crore",
                     "Trailing (operating cash flow + operating-classified cash interest × (1 − tax rate) − net capital expenditure − financing lease payments). Use a reported year, four quarters, or prior fiscal year + current YTD − comparable YTD."),
        evidence_row("Cash less borrowings and minority interests", bridge, "crore",
                     "Cash and cash equivalents − reported borrowings − non-controlling interest. Financing lease payments are included in the cash flow proxy and lease liabilities are excluded from borrowings."),
        evidence_row("Implied market capitalization", values["market_cap"], "crore",
                     "NSE closing price × reported shares ÷ 10,000,000"),
        evidence_row("Reported borrowings", values["borrowings"], "crore",
                     "Current plus non-current borrowings, used as a proxy for market debt"),
        evidence_row("Reported shares", values["shares"], "shares", "Filed shareholding total"),
        evidence_row("Closing price", values["closing_price"], "per_share", "Historical NSE unadjusted closing price"),
        evidence_row("Trailing earnings attributable to owners", values["earnings"], "crore",
                     "Trailing 12-month owner-attributable profit"),
    ]
    if comparable:
        report["inputs"].extend([
            evidence_row(f"{issuer.nse_symbol} P/E", values["pe"], "multiple", "Market capitalization ÷ trailing earnings"),
            evidence_row(f"{peer.nse_symbol} P/E", peer_values["pe"], "multiple", "Market capitalization ÷ trailing earnings"),
        ])
    report["wacc"] = number(wacc.value * HUNDRED) if eligible and wacc.value is not None else None
    assessment = report["assessment"]
    if values["earnings"].value is not None:
        assessment.append({"label": "Financial health", "text": (
            "Trailing owner-attributable earnings were positive." if values["earnings"].value > 0
            else "Trailing owner-attributable earnings were zero or negative."
        )})
    if comparable and values["pe"].value is not None and peer_values["pe"].value is not None:
        current, other = values["pe"].value, peer_values["pe"].value
        relation = "higher than" if current > other else "lower than" if current < other else "equal to"
        assessment.append({"label": "Peer context", "text":
                           f"{issuer.nse_symbol} P/E of {number(current)}× is {relation} {peer.nse_symbol} at {number(other)}× on the same closing date. The gap deserves context from growth, risk and business mix."})
    if base.value is not None:
        assessment.append({"label": "Cash generation", "text":
                           "The trailing cash-flow proxy is positive." if base.value > 0
                           else "The trailing cash-flow proxy is zero or negative."})
    if not eligible:
        return {**report, "gap": unsupported}
    if base.value is None or bridge.value is None or wacc.value is None:
        return {**report, "gap": "A complete cited cash-flow base, equity bridge and discount rate are required."}
    if base.value <= 0:
        return {**report, "gap": "The constant-growth model requires a positive trailing cash-flow base."}
    growth = assumptions.forecast_growth / HUNDRED
    terminal_growth = assumptions.terminal_growth / HUNDRED
    forecast = [base.value * (1 + growth) ** year for year in range(1, FORECAST_YEARS + 1)]
    shares = values["shares"].value
    result = discounted_value(forecast, wacc.value, terminal_growth, bridge.value, shares)
    if result is None:
        return {**report, "gap": "WACC must be positive and strictly above terminal growth. Adjust the assumptions."}
    discounted, terminal, terminal_pv, firm_value, equity_value, price = result
    sensitivity = []
    valid_prices = []
    for rate in (wacc.value - STEP, wacc.value, wacc.value + STEP):
        cells = []
        for terminal_rate in (terminal_growth - STEP, terminal_growth, terminal_growth + STEP):
            estimate = discounted_value(forecast, rate, terminal_rate, bridge.value, shares)
            cell = estimate[-1] if estimate else None
            cells.append(number(cell))
            if cell is not None:
                valid_prices.append(cell)
        sensitivity.append({"wacc": number(rate * HUNDRED), "values": cells})
    low, high = min(valid_prices), max(valid_prices)
    close = values["closing_price"].value
    if close is not None:
        position = "below" if close < low else "above" if close > high else "inside"
        assessment.append({"label": "Valuation context", "text":
                           f"The {session.trade_date} NSE close was {position} the modeled sensitivity range under these assumptions."})
    if equity_value <= 0:
        assessment.append({"label": "Residual equity", "text":
                           "The modeled equity bridge leaves no positive residual value for shareholders in the base scenario."})
    terminal_share = terminal_pv / firm_value * HUNDRED
    assessment.append({"label": "Model risk", "text":
                       f"Terminal value contributes {number(terminal_share)}% of the firm's estimated present value. The range holds forecast growth fixed and varies WACC and terminal growth. Beta, premiums and rates are scenario inputs."})
    report["scenario"] = {
        "forecast": [{"year": year, "cash_flow": number(cash), "present_value": number(pv)}
                     for year, (cash, pv) in enumerate(zip(forecast, discounted, strict=True), 1)],
        "terminal_value": number(terminal), "terminal_present_value": number(terminal_pv),
        "enterprise_value": number(firm_value), "equity_value": number(equity_value),
        "per_share": number(price), "range_low": number(low), "range_high": number(high),
        "growth_columns": [number((terminal_growth + movement) * HUNDRED) for movement in (-STEP, Decimal(0), STEP)],
        "sensitivity": sensitivity,
    }
    return report
