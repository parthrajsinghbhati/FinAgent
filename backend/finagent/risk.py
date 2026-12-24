"""Aligned, cited historical price risk and two-stock portfolio scenarios."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from math import prod, sqrt
from statistics import correlation, covariance, mean, stdev, variance

from finagent.config import settings
from finagent.evidence import IntakeError
from finagent.market_data import closing_prices, latest_research_date, load_session
from finagent.models import MarketSession
from finagent.nse import NseClient
from finagent.risk_sources import BENCHMARK, CorporateAction, corporate_actions, load_benchmark

TRADING_DAYS = 252
MIN_RETURNS = 20
FIRST_ARCHIVE_DATE = date(2024, 8, 1)
DEFAULT_WEIGHT = Decimal(50)
DEFAULT_RATE = Decimal("6.5")


@dataclass(frozen=True)
class Observation:
    day: date
    benchmark: dict
    closes: dict[str, dict]


def market_window(db, client: NseClient, issuers, start: date, end: date):
    observations = []
    gap = None
    for offset in range((end - start).days + 1):
        day = end - timedelta(days=offset)
        market = load_session(db, day, client=client)
        benchmark_status, index = load_benchmark(db, client, day)
        try:
            closes = closing_prices(db, market, issuers) if market and index else {}
        except IntakeError:
            closes = {}
        if market is None:
            status = db.get(MarketSession, day, populate_existing=True)
            equity_status = status.status if status else "unavailable"
        else:
            equity_status = market.status
        db.commit()
        if equity_status == benchmark_status == "not_found":
            continue
        if market is None or index is None:
            gap = f"The exchange archives for {day.isoformat()} could not both be verified."
            break
        observations.append(Observation(day, index, closes))
    return list(reversed(observations)), gap


def eligible_suffix(observations: list[Observation], symbol: str, actions: list[CorporateAction]):
    dates = {item.day for item in observations}
    effective = [action for action in actions if observations and observations[0].day < action.day <= observations[-1].day]
    per_day = {}
    for action in effective:
        # Conflicting adjustment records must not be compounded on one session.
        if action.factor != 1:
            per_day.setdefault(action.day, []).append(action)
    unresolved = max((day for day, events in per_day.items()
                      if len(events) != 1 or events[0].factor is None or day not in dates), default=None)
    suffix = []
    for item in reversed(observations):
        if symbol not in item.closes or (unresolved and item.day < unresolved):
            break
        suffix.append(item)
    factors = {day: events[0].factor for day, events in per_day.items()
               if day in dates and len(events) == 1 and events[0].factor is not None}
    return list(reversed(suffix)), factors


def security_returns(aligned: list[Observation], symbol: str, factors: dict[date, Decimal]) -> list[float]:
    return [float(Decimal(current.closes[symbol]["value"]) * factors.get(current.day, Decimal(1))
                  / Decimal(previous.closes[symbol]["value"]) - 1)
            for previous, current in zip(aligned, aligned[1:])]


def growth_path(returns: list[float]) -> list[float]:
    path = [100.0]
    for item in returns:
        path.append(path[-1] * (1 + item))
    return path


def price_metrics(returns: list[float], benchmark_returns: list[float], rate: Decimal) -> dict:
    volatility = stdev(returns)
    benchmark_variance = variance(benchmark_returns)
    daily_rf = (1 + float(rate) / 100) ** (1 / TRADING_DAYS) - 1
    path = growth_path(returns)
    peak = path[0]
    worst = 0.0
    for value in path:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1)
    return {
        "period_return": (prod(1 + item for item in returns) - 1) * 100,
        "volatility": volatility * sqrt(TRADING_DAYS) * 100,
        "beta": covariance(returns, benchmark_returns) / benchmark_variance if benchmark_variance > 0 else None,
        "max_drawdown": worst * 100,
        "sharpe": (mean(returns) - daily_rf) / volatility * sqrt(TRADING_DAYS) if volatility > 0 else None,
    }


def risk_report(db, issuer, peer, end: date | None, days: int, weight: Decimal, rate: Decimal):
    latest = latest_research_date()
    end = end or latest
    if end > latest or end < FIRST_ARCHIVE_DATE + timedelta(days=days - 1):
        raise ValueError("Select a historical window within the supported archive and price-delay range.")
    start = end - timedelta(days=days - 1)
    report = {
        "primary_symbol": issuer.nse_symbol, "peer_symbol": peer.nse_symbol if peer else None,
        "benchmark": BENCHMARK, "latest_eligible_date": latest.isoformat(),
        "earliest_date": (FIRST_ARCHIVE_DATE + timedelta(days=days - 1)).isoformat(),
        "requested_start": start.isoformat(), "requested_end": end.isoformat(),
        "actual_start": None, "actual_end": None, "observations": 0, "window_days": days,
        "risk_free_rate": str(rate), "primary_weight": str(weight),
        "series": [], "path": [], "sources": [], "actions": [], "action_sources": [],
        "correlation": None, "warnings": [], "gap": None,
    }
    if settings.data_mode != "live":
        return {**report, "gap": "Fixture mode has no historical market archive."}
    if not issuer.isin or issuer.market_segment != "equities":
        return {**report, "gap": "The historical risk view requires a verified NSE EQ share series."}
    if peer and (not peer.isin or peer.market_segment != "equities"):
        report["warnings"].append("Portfolio unavailable because the peer has no supported EQ share series.")
        peer = None
    with NseClient() as client:
        try:
            actions, source = corporate_actions(client, issuer, start, end)
        except IntakeError:
            return {**report, "gap": "The primary company's corporate-action history could not be verified."}
        report["action_sources"].append(source)
        peer_actions = []
        if peer:
            try:
                peer_actions, source = corporate_actions(client, peer, start, end)
                report["action_sources"].append(source)
            except IntakeError:
                report["warnings"].append("Portfolio unavailable because the peer's corporate-action history could not be verified.")
                peer = None

        subjects = [issuer, peer] if peer else [issuer]
        all_sessions, archive_gap = market_window(db, client, subjects, start, end)

    symbol = issuer.nse_symbol
    aligned, factors = eligible_suffix(all_sessions, symbol, actions)
    report["actions"] = [action_output(symbol, item) for item in actions]
    if archive_gap:
        report["warnings"].append(archive_gap)
    if len(aligned) < len(all_sessions):
        report["warnings"].append("The primary window was shortened at a missing close or unresolved corporate action.")
    if len(aligned) <= MIN_RETURNS:
        return {**report, "gap": f"At least {MIN_RETURNS} consecutive daily returns are required."}
    if peer:
        paired, peer_factors = eligible_suffix(aligned, peer.nse_symbol, peer_actions)
        report["actions"].extend(action_output(peer.nse_symbol, item) for item in peer_actions)
        if len(paired) <= MIN_RETURNS:
            report["warnings"].append("Portfolio unavailable because the pair has too few consecutive verified daily returns.")
            peer = None
        else:
            if len(paired) < len(aligned):
                report["warnings"].append("All results use the shorter window shared by both stocks.")
            aligned = paired

    benchmark_returns = [float(Decimal(current.benchmark["value"]) / Decimal(previous.benchmark["value"]) - 1)
                         for previous, current in zip(aligned, aligned[1:])]
    primary_returns = security_returns(aligned, symbol, factors)
    layers = {"primary": (symbol, primary_returns), "benchmark": (BENCHMARK, benchmark_returns)}
    if peer:
        other = security_returns(aligned, peer.nse_symbol, peer_factors)
        allocation = float(weight) / 100
        portfolio = [allocation * a + (1 - allocation) * b for a, b in zip(primary_returns, other, strict=True)]
        layers["peer"] = peer.nse_symbol, other
        layers["portfolio"] = "Rebalanced portfolio", portfolio
        if stdev(primary_returns) > 0 and stdev(other) > 0:
            report["correlation"] = correlation(primary_returns, other)

    curves = {key: growth_path(returns) for key, (_, returns) in layers.items()}
    report["actual_start"], report["actual_end"] = aligned[0].day.isoformat(), aligned[-1].day.isoformat()
    report["observations"] = len(aligned) - 1
    for event in report["actions"]:
        if event["factor"] and Decimal(event["factor"]) != 1 and not (
            report["actual_start"] < event["date"] <= report["actual_end"]
            and (event["symbol"] == symbol or (peer and event["symbol"] == peer.nse_symbol))
        ):
            event["treatment"] = "ratio identified outside the measured returns"
    report["series"] = [{"key": key, "label": label, **price_metrics(returns, benchmark_returns, rate)}
                        for key, (label, returns) in layers.items()]
    report["path"] = [{"date": item.day.isoformat(), **{key: round(curve[i], 4) for key, curve in curves.items()}}
                      for i, item in enumerate(aligned)]
    report["sources"] = [{"date": item.day.isoformat(), "benchmark": item.benchmark,
                          "primary": item.closes[symbol], "peer": item.closes[peer.nse_symbol] if peer else None}
                         for item in aligned]
    return report


def action_output(symbol: str, action: CorporateAction) -> dict:
    return {"symbol": symbol, "date": action.day.isoformat(), "subject": action.subject,
            "factor": str(action.factor) if action.factor is not None else None,
            "treatment": action.treatment, "locator": action.locator}
