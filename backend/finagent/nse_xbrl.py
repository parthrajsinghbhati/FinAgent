"""Extract verified financial facts from NSE's SEBI taxonomy XBRL filings."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation
import re
from xml.etree import ElementTree as ET

from finagent.evidence import Observation, ParsedResult

PARSER_VERSION = "nse-integrated-v1"
XBRL = "{http://www.xbrl.org/2003/instance}"
SEBI_TAXONOMY = re.compile(r"^\{https?://www\.sebi\.gov\.in/xbrl/[^}]+\}")
MONEY_SCALE = Decimal("10000000")

GENERAL = (
    ("RevenueFromOperations", "revenue_from_operations", "crore", "reported_revenue_from_operations"),
    ("ProfitOrLossAttributableToOwnersOfParent", "profit_attributable_to_owners", "crore", "reported_profit_attributable_to_owners"),
    ("BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations", "basic_eps", "per_share", "reported_basic_earnings_per_equity_share"),
)
BANKING = (
    ("Income", "bank_total_income", "crore", "reported_bank_total_income"),
    ("ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates", "bank_profit_after_tax", "crore", "reported_bank_profit_after_tax_and_minority_interest"),
    ("BasicEarningsPerShareAfterExtraordinaryItems", "basic_eps", "per_share", "reported_basic_eps_after_extraordinary_items"),
)
LIFE_INSURANCE = (
    ("GrossPremiumIncome", "gross_premium_income", "crore", "reported_gross_premium_income"),
    ("ProfitLossAfterTaxAndExtraordinaryItems", "insurance_profit_after_tax", "crore", "reported_insurance_profit_after_tax"),
    ("BasicAndDilutedEPSAfterExtraordinaryItemsNetOfTaxExpenseForThePeriodNotToBeAnnualized", "basic_eps", "per_share", "reported_basic_and_diluted_eps_after_extraordinary_items"),
)
GENERAL_INSURANCE = (
    ("GrossPremiumsWritten", "gross_premiums_written", "crore", "reported_gross_premiums_written"),
    ("ProfitLossAfterTax", "insurance_profit_after_tax", "crore", "reported_general_insurance_profit_after_tax"),
    LIFE_INSURANCE[2],
)
REIT = (
    GENERAL[0], GENERAL[1],
    ("BasicEarningsLossPerUnitFromContinuingAndDiscontinuedOperations", "basic_epu", "per_unit", "reported_basic_earnings_per_unit"),
)
FALLBACK_PROFIT = (
    ("ProfitLossForPeriod", "profit_for_period", "crore", "reported_profit_for_period"),
    ("ProfitLossForThePeriod", "profit_for_period", "crore", "reported_profit_for_period"),
)


def classification(url: str):
    name = url.rsplit("/", 1)[-1].upper()
    if name.startswith("INTEGRATED_FILING_NBFC_INDAS_"):
        return "Ind AS (NBFC)", GENERAL
    if name.startswith("INTEGRATED_FILING_INDAS_"):
        return "Ind AS", GENERAL
    if name.startswith("INTEGRATED_FILING_NONINDAS_"):
        return "Non-Ind AS", GENERAL
    if name.startswith("INTEGRATED_FILING_BANKING_"):
        return "Banking", BANKING
    if name.startswith("INTEGRATED_FILING_GI_"):
        return "General insurance", GENERAL_INSURANCE
    if name.startswith("INTEGRATED_FILING_LI_"):
        return "Life insurance", LIFE_INSURANCE
    if name.startswith("INTEGRATED_FILING_RESULTIR_"):
        return "REIT/InvIT", REIT
    return None


def text_of(element: ET.Element | None) -> str:
    return (element.text or "").strip() if element is not None else ""


def primary_period(start: date, end: date, reported: str) -> str | None:
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    if end < start or start.day != 1 or end.day != monthrange(end.year, end.month)[1]:
        return None
    label = re.sub(r"[^a-z]", "", reported.lower())
    return {
        (3, "quarterly"): "quarter",
        (6, "halfyearly"): "half_year",
        (12, "yearly"): "annual",
        (12, "annual"): "annual",
    }.get((months, label))


def unit_matches(unit: ET.Element | None, scale: str) -> bool:
    if unit is None:
        return False
    measures = [text_of(measure).split(":")[-1] for measure in unit.iter(XBRL + "measure")]
    if scale == "crore":
        return measures == ["INR"] and unit.find(XBRL + "divide") is None
    divide = unit.find(XBRL + "divide")
    if divide is None:
        return False
    denominators = {"shares"} if scale == "per_share" else {"units", "pure"}
    return len(measures) == 2 and measures[0] == "INR" and measures[1].casefold() in denominators


def parse_financial_xbrl(raw: bytes, url: str, symbol: str, isin: str, expected_end: date, expected_scope: str) -> ParsedResult | None:
    taxonomy = classification(url)
    if taxonomy is None:
        return None
    basis, mappings = taxonomy
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    if root.tag != XBRL + "xbrl":
        return None

    contexts = {element.get("id"): element for element in root.findall(XBRL + "context")}
    units = {element.get("id"): element for element in root.findall(XBRL + "unit")}
    grouped: dict[str, dict[str, list[ET.Element]]] = {}
    for element in root:
        if not SEBI_TAXONOMY.match(element.tag):
            continue
        context = element.get("contextRef")
        if context:
            grouped.setdefault(context, {}).setdefault(element.tag.split("}")[-1], []).append(element)

    for context_id, fields in grouped.items():
        def field(tag: str) -> str:
            values = {text_of(element) for element in fields.get(tag, [])}
            return next(iter(values)) if len(values) == 1 else ""

        if field("Symbol") != symbol or field("ISIN") != isin or field("DescriptionOfPresentationCurrency") != "INR":
            continue
        scope = field("NatureOfReportStandaloneConsolidated").casefold()
        if scope == "non-consolidated":
            scope = "standalone"
        if scope != expected_scope:
            continue
        context = contexts.get(context_id)
        if context is None or any(e.tag.split("}")[-1] in {"segment", "scenario"} for e in context.iter()):
            continue
        try:
            start = date.fromisoformat(field("DateOfStartOfReportingPeriod"))
            end = date.fromisoformat(field("DateOfEndOfReportingPeriod"))
        except ValueError:
            continue
        period_type = primary_period(start, end, field("TypeOfReportingPeriod"))
        if end != expected_end or period_type is None:
            continue
        if (
            text_of(context.find(f"{XBRL}period/{XBRL}startDate")) != start.isoformat()
            or text_of(context.find(f"{XBRL}period/{XBRL}endDate")) != end.isoformat()
        ):
            continue

        observations = []
        for tag, metric, scale, definition in (*mappings, *FALLBACK_PROFIT):
            if metric == "profit_for_period" and any("profit" in fact.metric for fact in observations):
                continue
            values = []
            for element in fields.get(tag, []):
                raw_value = text_of(element)
                if not unit_matches(units.get(element.get("unitRef")), scale):
                    continue
                try:
                    number = Decimal(raw_value)
                    if not number.is_finite():
                        continue
                    value = number / MONEY_SCALE if scale == "crore" else number
                except InvalidOperation:
                    continue
                values.append((value, raw_value))
            if not values or len({value for value, _ in values}) != 1:
                continue
            value, raw_value = values[0]
            observations.append(Observation(
                metric=metric, period_start=start, period_end=end, value=value,
                raw_value=raw_value, row_label=tag, scale=scale, definition=definition,
                locator=f"xbrl:{tag};context:{context_id}",
                basis=basis, scope=scope, period_type=period_type,
            ))
        if observations:
            return ParsedResult(end, tuple(observations))
    return None
