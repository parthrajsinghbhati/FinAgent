from datetime import date
from decimal import Decimal

import pytest

from finagent.dcf import CAPEX_LINES, DcfAssumptions, blended_discount, cash_flow_base, discounted_value


def test_calendar_aligned_cash_flow_adds_only_operating_interest_and_deducts_lease_payments():
    ends = date(2026, 9, 30)
    groups = {}

    def cash_window(start, end, cfo):
        inputs = dict(zip(CAPEX_LINES, (20, 2, 3, 1, 1, 0), strict=True))
        inputs.update(operating_cash_flow=cfo, operating_interest_paid=4, financing_lease_payments=3)
        groups["cash_flow", start, end] = {
            key: {"value": str(value), "official_url": "https://example.test/filing",
                  "locator": key, "period_end": end.isoformat()}
            for key, value in inputs.items()
        }

    cash_window(date(2025, 4, 1), date(2026, 3, 31), 120)
    cash_window(date(2026, 4, 1), ends, 80)
    assert cash_flow_base(groups, ends, Decimal(".25")).value is None
    cash_window(date(2025, 4, 1), date(2025, 9, 30), 60)

    result = cash_flow_base(groups, ends, Decimal(".25"))
    assert result.value == Decimal(119)
    assert len(result.sources) == 27
    assert {line["period_end"] for line in result.sources} == {"2025-09-30", "2026-03-31", "2026-09-30"}


def test_discounting_reconciles_terminal_present_value_and_equity_bridge():
    forecast = [Decimal(10)] * 5
    scenario = discounted_value(forecast, Decimal(".1"), Decimal(0), Decimal(4), Decimal(10_000_000))
    _, terminal, _, enterprise, equity, per_share = scenario
    assert terminal == Decimal(100)
    assert enterprise == pytest.approx(Decimal(100))
    assert equity == pytest.approx(Decimal(104))
    assert per_share == pytest.approx(Decimal(104))
    assert discounted_value(forecast, Decimal(".03"), Decimal(".03"), Decimal(4), Decimal(10_000_000)) is None
    assert discounted_value(forecast, Decimal(".1"), Decimal(0), Decimal(-150), Decimal(10_000_000))[-1] == 0


def test_capm_and_wacc_use_market_equity_and_after_tax_debt_cost():
    assumptions = DcfAssumptions(risk_free=5, beta="1.25", equity_premium=4, cost_of_debt=8, tax_rate=25)
    assert assumptions.cost_of_equity == Decimal(".1")
    assert blended_discount(Decimal(75), Decimal(25), assumptions.cost_of_equity, Decimal(".06")) == Decimal(".09")
    assert blended_discount(Decimal(75), Decimal(0), assumptions.cost_of_equity, Decimal(".06")) == Decimal(".1")
    assert blended_discount(Decimal(0), Decimal(25), assumptions.cost_of_equity, Decimal(".06")) is None
