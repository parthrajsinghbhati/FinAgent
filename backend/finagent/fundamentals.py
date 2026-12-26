"""Deterministic, period-aligned statement and ratio calculations."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from finagent.config import settings
from finagent.statements import FINANCIAL_BASES, load_statement_groups, statement_format


def divide(numerator: Decimal, denominator: Decimal, factor: int = 1):
    return numerator * factor / denominator if denominator > 0 else None


def average(first: Decimal, second: Decimal):
    return (first + second) / 2


def format_decimal(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def ratio(label, category, scale, formula, inputs, calculate, start, end):
    facts = [group.get(key) for group, key in inputs]
    missing = list(dict.fromkeys(key for (_, key), fact in zip(inputs, facts, strict=True) if fact is None))
    value = None if missing else calculate(*(Decimal(fact["value"]) for fact in facts))
    return {
        "label": label, "category": category, "scale": scale, "formula": formula,
        "value": format_decimal(value) if value is not None else None,
        "inputs": [fact for fact in facts if fact is not None],
        "period_start": start.isoformat() if start else None, "period_end": end.isoformat(),
        "gap": "missing source: " + ", ".join(missing) if missing else
               "nonpositive denominator or incompatible inputs" if value is None else None,
    }


def calculate_fundamentals(groups: dict, start: date, end: date) -> dict:
    scope, basis = statement_format(groups)
    income = groups.get(("income", start, end), {})
    balance = groups.get(("balance", None, end), {})
    cash_windows = sorted((s for section, s, e in groups if section == "cash_flow" and e == end and s), reverse=False)
    cash_start = cash_windows[0] if cash_windows else None
    cash = groups.get(("cash_flow", cash_start, end), {}) if cash_start else {}
    flow_income = groups.get(("income", cash_start, end), {}) if cash_start else {}
    # Use the longest reported cash-flow window ending on the selected date;
    # balance-based return ratios use the exact matching opening and closing snapshots.
    return_start = cash_start or start
    return_income = groups.get(("income", return_start, end), {})
    opening_balance = groups.get(("balance", None, return_start - timedelta(days=1)), {})
    rows = []

    def add(label, category, scale, formula, inputs, calculation, period_start=None):
        row = ratio(label, category, scale, formula, inputs, calculation, period_start, end)
        if (basis in FINANCIAL_BASES and (
            category in {"Liquidity", "Efficiency"}
            or label in {"Operating profit proxy", "Operating margin proxy", "Finance cost coverage",
                         "Return on capital employed proxy", "Cash after net capital expenditure"}
        )):
            row.update(value=None, gap=f"This operating-company ratio is unavailable for {basis} filings.")
        rows.append(row)

    add("Current ratio", "Liquidity", "multiple", "Current assets ÷ current liabilities",
        [(balance, "current_assets"), (balance, "current_liabilities")], divide)
    add("Quick ratio", "Liquidity", "multiple", "(Current assets − inventory − prepaid expenses) ÷ current liabilities",
        [(balance, "current_assets"), (balance, "inventory"), (balance, "prepaid_expenses"), (balance, "current_liabilities")],
        lambda assets, inventory, prepaid, liabilities: divide(assets - inventory - prepaid, liabilities))
    add("Cash coverage", "Liquidity", "multiple", "Cash and cash equivalents ÷ current liabilities",
        [(balance, "cash_equivalents"), (balance, "current_liabilities")], divide)
    add("Net working capital", "Liquidity", "crore", "Current assets − current liabilities",
        [(balance, "current_assets"), (balance, "current_liabilities")], lambda a, b: a - b)
    add("Equity multiplier", "Solvency", "multiple", "Total assets ÷ total equity",
        [(balance, "total_assets"), (balance, "total_equity")], divide)
    add("Liabilities to equity", "Solvency", "multiple", "Total liabilities ÷ total equity (assets less equity)",
        [(balance, "total_assets"), (balance, "total_equity")], lambda a, e: divide(a - e, e))
    add("Borrowings to equity", "Solvency", "multiple", "Reported current and non-current borrowings ÷ total equity",
        [(balance, "current_borrowings"), (balance, "noncurrent_borrowings"), (balance, "total_equity")],
        lambda current, long_term, equity: divide(current + long_term, equity))
    add("Net profit margin", "Profitability", "percent", "Profit for the period ÷ total income × 100",
        [(income, "net_profit"), (income, "total_income")], lambda p, r: divide(p, r, 100), start)
    operating = [(income, "revenue_from_operations"), (income, "total_expenses"), (income, "finance_costs")]
    add("Operating profit proxy", "Profitability", "crore", "Revenue from operations − total expenses + finance costs",
        operating, lambda r, e, f: r - e + f, start)
    add("Operating margin proxy", "Profitability", "percent", "(Revenue from operations − total expenses + finance costs) ÷ revenue × 100",
        operating, lambda r, e, f: divide(r - e + f, r, 100), start)
    add("Finance cost coverage", "Solvency", "multiple", "Operating profit proxy ÷ reported finance costs",
        operating, lambda r, e, f: divide(r - e + f, f), start)
    if "income_tax_expense" in income:
        add("Effective tax rate", "Profitability", "percent", "Tax expense ÷ profit before tax × 100",
            [(income, "income_tax_expense"), (income, "profit_before_tax")], lambda t, p: divide(t, p, 100), start)
    else:
        add("Effective tax rate", "Profitability", "percent", "(Current tax + deferred tax) ÷ profit before tax × 100",
            [(income, "current_tax"), (income, "deferred_tax"), (income, "profit_before_tax")],
            lambda c, d, p: divide(c + d, p, 100), start)
    add("Return on equity", "Profitability", "percent", "Owner-attributable profit ÷ average owners' equity × 100",
        [(return_income, "profit_attributable_to_owners"), (opening_balance, "owners_equity"), (balance, "owners_equity")],
        lambda p, a, b: divide(p, average(a, b), 100), return_start)
    add("Return on assets", "Profitability", "percent", "Profit for the period ÷ average total assets × 100",
        [(return_income, "net_profit"), (opening_balance, "total_assets"), (balance, "total_assets")],
        lambda p, a, b: divide(p, average(a, b), 100), return_start)
    return_operating = [(return_income, key) for key in ("revenue_from_operations", "total_expenses", "finance_costs")]
    capital_inputs = [(group, key) for group in (opening_balance, balance)
                      for key in ("total_equity", "current_borrowings", "noncurrent_borrowings")]
    add("Return on capital employed proxy", "Profitability", "percent",
        "Operating profit proxy ÷ average capital employed (total equity and reported borrowings) × 100",
        [*return_operating, *capital_inputs],
        lambda r, e, f, a, b, c, d, g, h: divide(r - e + f, average(a + b + c, d + g + h), 100), return_start)
    add("Asset turnover", "Efficiency", "multiple", "Total income ÷ average total assets",
        [(return_income, "total_income"), (opening_balance, "total_assets"), (balance, "total_assets")],
        lambda r, a, b: divide(r, average(a, b)), return_start)
    days = (end - return_start).days + 1
    add("Receivable days", "Efficiency", "days", "Average trade receivables ÷ operating revenue × days in period",
        [(return_income, "revenue_from_operations"), (opening_balance, "trade_receivables"), (balance, "trade_receivables")],
        lambda r, a, b: divide(average(a, b), r, days), return_start)
    add("Fixed asset turnover", "Efficiency", "multiple", "Operating revenue ÷ average net property, plant and equipment",
        [(return_income, "revenue_from_operations"), (opening_balance, "net_ppe"), (balance, "net_ppe")],
        lambda r, a, b: divide(r, average(a, b)), return_start)
    add("Operating cash conversion", "Cash flow", "multiple", "Operating cash flow ÷ profit over the same reporting period",
        [(cash, "operating_cash_flow"), (flow_income, "net_profit")], divide, cash_start)
    if "net_capital_cash_flow" in cash:
        capital = [(cash, "net_capital_cash_flow")]
        net_capital = lambda flow: -flow
        capital_formula = "− reported net cash flow for property, plant, equipment and intangibles"
    else:
        capital = [(cash, key) for key in ("purchase_ppe", "sale_ppe", "purchase_intangibles", "sale_intangibles",
                                           "purchase_intangibles_development", "sale_intangibles_development")]
        net_capital = lambda p, s, i, si, d, sd: p - s + i - si + d - sd
        capital_formula = "Purchase payments minus sale proceeds for property, plant, equipment and intangibles"
    add("Net capital expenditure", "Cash flow", "crore", capital_formula, capital, net_capital, cash_start)
    add("Cash after net capital expenditure", "Cash flow", "crore", "Operating cash flow − net capital expenditure",
        [(cash, "operating_cash_flow"), *capital], lambda operating, *capital_values: operating - net_capital(*capital_values), cash_start)

    if basis == "Banking":
        add("Advances to deposits", "Banking", "percent", "Reported advances ÷ deposits × 100",
            [(balance, "bank_advances"), (balance, "bank_deposits")], lambda a, d: divide(a, d, 100))
        add("Net interest income", "Banking", "crore", "Interest earned − interest expended",
            [(income, "interest_earned"), (income, "interest_expended")], lambda earned, paid: earned - paid, start)
    if basis in {"Life insurance", "General insurance"}:
        premium = "gross_premium_income" if basis == "Life insurance" else "gross_premiums_written"
        add("Profit to gross premiums", "Insurance", "percent", "Reported profit after tax ÷ reported gross premiums × 100",
            [(income, "insurance_profit_after_tax"), (income, premium)], lambda p, r: divide(p, r, 100), start)

    return {
        "scope": scope,
        "basis": basis,
        "selected_period": {"period_start": start.isoformat(), "period_end": end.isoformat()},
        "cash_flow_period_start": cash_start.isoformat() if cash_start else None,
        "return_period_start": return_start.isoformat(),
        "statements": {
            "income": list(income.values()), "balance": list(balance.values()), "cash_flow": list(cash.values()),
        },
        "ratios": rows,
        "verified_ratio_count": sum(row["value"] is not None for row in rows),
        "statement_coverage": sum(bool(group) for group in (income, balance, cash)),
    }


def fundamentals_report(db, issuer, start, end, *, fixture_facts=()):
    if settings.data_mode == "live":
        groups = load_statement_groups(db, issuer, start, end)
    else:
        income = {fact.metric: {**fact.model_dump(mode="json"), "row_label": fact.row_label or "Revenue from operations"}
                  for fact in fixture_facts if fact.metric == "revenue_from_operations"}
        groups = {("income", start, end): income} if income else {}
    return {
        "issuer_id": issuer.id, "name": issuer.name, "symbol": issuer.nse_symbol,
        "evidence_cutoff": datetime.now(timezone.utc).isoformat(),
        **calculate_fundamentals(groups, start, end),
    }
