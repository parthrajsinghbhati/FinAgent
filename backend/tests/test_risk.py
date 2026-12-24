from datetime import date
from decimal import Decimal
from types import SimpleNamespace
import json

import pytest

from finagent.evidence import IntakeError
from finagent.risk import Observation, eligible_suffix, price_metrics, security_returns
from finagent.risk_sources import action_treatment, parse_actions, parse_benchmark


def day(offset):
    return date(2026, 11, offset)


def test_nifty_close_requires_unique_index_row_and_exact_session():
    header = b"Index Name,Index Date,Closing Index Value\n"
    close = b"Nifty 50,23-11-2026,25349.65\n"
    actual = parse_benchmark(header + b"Nifty 100,23-11-2026,47890\n" + close, day(23))
    assert actual == (Decimal("25349.65"), "25349.65", 3)
    with pytest.raises(IntakeError):
        parse_benchmark(header + close + close, day(23))
    with pytest.raises(IntakeError):
        parse_benchmark(header + close, day(24))


def test_corporate_actions_distinguish_adjustments_dividends_and_unknown_events():
    assert action_treatment("Bonus 1:1") == (Decimal(2), "bonus adjusted")
    assert action_treatment("Sub-Division of Equity Shares From Rs.10/- to Re.1/-")[0] == 10
    assert action_treatment("Interim Dividend - Rs 26 Per Share") == (Decimal(1), "cash dividend excluded")
    assert action_treatment("Final Dividend Rs 10 and Bonus 1:1")[0] is None

    issuer = SimpleNamespace(nse_symbol="TEST", isin="INE000A01010")
    raw = json.dumps([{"symbol": "TEST", "series": "EQ", "isin": "INE000A01011",
                       "exDate": "23-Nov-2026", "subject": "Bonus 1:1"}]).encode()
    [event] = parse_actions(raw, issuer, day(20), day(23))
    assert event.factor is None
    assert event.day == day(23)


def test_bonus_neutralizes_mechanical_price_drop_and_missing_days_break_window():
    def quote(offset, price):
        return Observation(day(offset), {}, {"TEST": {"value": price}} if price else {})

    issuer = SimpleNamespace(nse_symbol="TEST", isin="INE000A01010")
    raw = b'[{"symbol":"TEST","series":"EQ","isin":"INE000A01010","exDate":"23-Nov-2026","subject":"Bonus 1:1"}]'
    actions = parse_actions(raw, issuer, day(17), day(24))
    all_sessions = [quote(17, "100"), quote(18, None), quote(20, "200"), quote(23, "100"), quote(24, "102")]
    aligned, factors = eligible_suffix(all_sessions, "TEST", actions)
    assert [item.day for item in aligned] == [day(20), day(23), day(24)]
    assert security_returns(aligned, "TEST", factors) == pytest.approx([0, .02])
    unknown = parse_actions(raw.replace(b"Bonus 1:1", b"Rights Issue"), issuer, day(17), day(24))
    aligned, _ = eligible_suffix(all_sessions, "TEST", unknown)
    assert [item.day for item in aligned] == [day(23), day(24)]


def test_risk_metrics_compound_and_withhold_undefined_ratios():
    returns = [.1, -.2, .05]
    result = price_metrics(returns, returns, Decimal(0))
    assert result["period_return"] == pytest.approx(-7.6)
    assert result["max_drawdown"] == pytest.approx(-20)
    assert result["beta"] == pytest.approx(1)
    flat = price_metrics([0, 0, 0], [0, 0, 0], Decimal(0))
    assert flat["volatility"] == 0 and flat["beta"] is None and flat["sharpe"] is None
