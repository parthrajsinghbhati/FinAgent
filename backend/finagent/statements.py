"""Read additional statements from the same pinned, verified filing revisions."""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import re
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup
from sqlalchemy import select

from finagent.infosys import before_table, decimal_value, normalize, parse_infosys, table_rows
from finagent.models import EvidenceRevision, Fact, Filing, Issuer
from finagent.nse_xbrl import BANKING, GENERAL_INSURANCE, LIFE_INSURANCE, MONEY_SCALE, SEBI_TAXONOMY, XBRL, classification, parse_financial_xbrl, text_of, unit_matches


INCOME = {
    "RevenueFromOperations": "revenue_from_operations", "OtherIncome": "other_income",
    "Income": "total_income", "Expenses": "total_expenses", "ProfitBeforeTax": "profit_before_tax",
    "ProfitLossForPeriod": "net_profit", "ProfitOrLossAttributableToOwnersOfParent": "profit_attributable_to_owners",
    "FinanceCosts": "finance_costs", "DepreciationDepletionAndAmortisationExpense": "depreciation_amortisation",
    "TaxExpense": "income_tax_expense", "CurrentTax": "current_tax", "DeferredTax": "deferred_tax",
    "PaidUpValueOfEquityShareCapital": "paid_up_share_capital",
    "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations": "basic_eps",
    "DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations": "diluted_eps",
}
BALANCE = {
    "Assets": "total_assets", "CurrentAssets": "current_assets", "NoncurrentAssets": "noncurrent_assets",
    "Liabilities": "total_liabilities", "CurrentLiabilities": "current_liabilities",
    "NoncurrentLiabilities": "noncurrent_liabilities", "Equity": "total_equity",
    "EquityAttributableToOwnersOfParent": "owners_equity", "NonControllingInterest": "noncontrolling_interest",
    "CashAndCashEquivalents": "cash_equivalents", "CurrentInvestments": "current_investments",
    "NoncurrentInvestments": "noncurrent_investments", "Inventories": "inventory",
    "TradeReceivablesCurrent": "trade_receivables", "PropertyPlantAndEquipment": "net_ppe",
    "BorrowingsCurrent": "current_borrowings", "BorrowingsNoncurrent": "noncurrent_borrowings",
    "EquityShareCapital": "equity_share_capital", "PrepaidExpensesCurrent": "prepaid_expenses",
    "PrepaymentsCurrent": "prepaid_expenses",
}
CASH_FLOW = {
    "CashFlowsFromUsedInOperatingActivities": "operating_cash_flow",
    "InterestPaidClassifiedAsOperatingActivities": "operating_interest_paid",
    "PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities": "financing_lease_payments",
    "CashFlowsFromUsedInInvestingActivities": "investing_cash_flow",
    "CashFlowsFromUsedInFinancingActivities": "financing_cash_flow",
    "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": "purchase_ppe",
    "ProceedsFromSalesOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": "sale_ppe",
    "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities": "purchase_intangibles",
    "ProceedsFromSalesOfIntangibleAssetsClassifiedAsInvestingActivities": "sale_intangibles",
    "PurchaseOfIntangibleAssetsUnderDevelopment": "purchase_intangibles_development",
    "ProceedsFromSalesOfIntangibleAssetsUnderDevelopment": "sale_intangibles_development",
    "ProceedsFromBorrowingsClassifiedAsFinancingActivities": "borrowings_proceeds",
    "RepaymentsOfBorrowingsClassifiedAsFinancingActivities": "borrowings_repaid",
}


FINANCIAL_BASES = {"Banking", "Ind AS (NBFC)", "Life insurance", "General insurance"}

SECTOR_INCOME = {
    "Banking": {
        **{tag: metric for tag, metric, *_ in BANKING},
        "ProfitLossForThePeriod": "net_profit",
        "InterestEarned": "interest_earned",
        "InterestExpended": "interest_expended",
        "ProfitLossFromOrdinaryActivitiesBeforeTax": "profit_before_tax",
    },
    "Life insurance": {
        **{tag: metric for tag, metric, *_ in LIFE_INSURANCE},
        "NetPremiumIncome": "net_premium_income",
        "ProfitLossBeforeTax": "profit_before_tax",
    },
    "General insurance": {
        **{tag: metric for tag, metric, *_ in GENERAL_INSURANCE},
        "NetPremiumWritten": "net_premium_written",
        "UnderwritingProfitOrLoss": "underwriting_result",
        "ProfitOrLossBeforeTax": "profit_before_tax",
    },
}

SECTOR_BALANCE = {
    "Banking": {
        "Capital": "bank_capital",
        "ReservesAndSurplus": "bank_reserves_and_surplus",
        "Deposits": "bank_deposits",
        "Advances": "bank_advances",
        "Borrowings": "reported_total_borrowings",
    },
    "Ind AS (NBFC)": {"Borrowings": "reported_total_borrowings"},
    "Life insurance": {"ShareholdersFunds": "owners_equity"},
    "General insurance": {"ShareCapital": "equity_share_capital"},
}


@dataclass(frozen=True)
class StatementLine:
    section: str
    metric: str
    value: Decimal
    start: date | None
    end: date
    raw_value: str
    label: str
    locator: str
    scale: str = "crore"
    scope: str = "consolidated"
    basis: str = "Ind AS"


def period_window(context: ET.Element) -> tuple[date | None, date] | None:
    if any(item.tag.rsplit("}", 1)[-1] in {"segment", "scenario"} for item in context.iter()):
        return None
    try:
        instant = text_of(context.find(f"{XBRL}period/{XBRL}instant"))
        if instant:
            return None, date.fromisoformat(instant)
        start = date.fromisoformat(text_of(context.find(f"{XBRL}period/{XBRL}startDate")))
        end = date.fromisoformat(text_of(context.find(f"{XBRL}period/{XBRL}endDate")))
        if start.day != 1 or end.day != monthrange(end.year, end.month)[1] or start > end:
            return None
        return start, end
    except ValueError:
        return None


def entity_identifier(context: ET.Element):
    identifier = context.find(f"{XBRL}entity/{XBRL}identifier")
    return (identifier.get("scheme"), text_of(identifier)) if identifier is not None else None


def parse_nse_statements(raw: bytes, document_url: str, symbol: str, isin: str, end: date) -> list[StatementLine]:
    taxonomy = classification(document_url)
    if taxonomy is None:
        return []
    validated = parse_financial_xbrl(raw, document_url, symbol, isin, end, "consolidated")
    scope = "consolidated"
    if not validated:
        scope = "standalone"
        validated = parse_financial_xbrl(raw, document_url, symbol, isin, end, scope)
    if not validated:
        return []
    basis = taxonomy[0]
    income = {**INCOME, **SECTOR_INCOME.get(basis, {})}
    balance = {**BALANCE, **SECTOR_BALANCE.get(basis, {})}
    cash_flow = dict(CASH_FLOW)
    if basis == "Banking":
        balance["CashAndCashEquivalentsCashFlowStatement"] = "cash_equivalents"
        cash_flow["PurchaseOfTangibleAssetsClassifiedAsInvestingActivities"] = "purchase_ppe"
        cash_flow["ProceedsFromSalesOfTangibleAssetsClassifiedAsInvestingActivities"] = "sale_ppe"
    root = ET.fromstring(raw)
    contexts = {item.get("id"): item for item in root.findall(XBRL + "context")}
    units = {item.get("id"): item for item in root.findall(XBRL + "unit")}
    primary_id = validated.observations[0].locator.split(";context:", 1)[1]
    identity = entity_identifier(contexts[primary_id])
    grouped: dict[tuple, list[StatementLine]] = {}
    for element in root:
        if not SEBI_TAXONOMY.match(element.tag):
            continue
        name = element.tag.rsplit("}", 1)[-1]
        context_id = element.get("contextRef")
        context = contexts.get(context_id)
        if context is None or identity is None or entity_identifier(context) != identity:
            continue
        window = period_window(context)
        if not window or window[1] > end:
            continue
        start, finish = window
        section, metric = next(((section, mapping[name]) for section, mapping in (
            ("income", income), ("balance", balance), ("cash_flow", cash_flow)
        ) if name in mapping), (None, None))
        if not section or (section == "balance") != (start is None):
            continue
        scale = {"basic_eps": "per_share", "diluted_eps": "per_share"}.get(metric, "crore")
        if not unit_matches(units.get(element.get("unitRef")), scale):
            continue
        raw_value = text_of(element)
        try:
            value = Decimal(raw_value) / MONEY_SCALE if scale == "crore" else Decimal(raw_value)
            if not value.is_finite():
                continue
        except InvalidOperation:
            continue
        item = StatementLine(section, metric, value, start, finish, raw_value, name,
                             f"xbrl:{name};context:{context_id}", scale, scope, basis)
        grouped.setdefault((section, metric, start, finish), []).append(item)
    return [items[0] for items in grouped.values() if len({item.value for item in items}) == 1]


SEC_INCOME = {
    "revenue from operations": "revenue_from_operations", "other income, net": "other_income",
    "total income": "total_income", "total expenses": "total_expenses",
    "profit before tax": "profit_before_tax", "profit for the period": "net_profit",
    "depreciation and amortisation expenses": "depreciation_amortisation",
    "finance cost": "finance_costs", "current tax": "current_tax", "deferred tax": "deferred_tax",
}
SEC_BALANCE = {
    "total assets": "total_assets", "total current assets": "current_assets",
    "total non-current assets": "noncurrent_assets", "total current liabilities": "current_liabilities",
    "total non-current liabilities": "noncurrent_liabilities", "total equity": "total_equity",
    "total equity attributable to equity holders of the company": "owners_equity",
    "cash and cash equivalents": "cash_equivalents", "trade receivables": "trade_receivables",
    "property, plant and equipment": "net_ppe", "non-controlling interests": "noncontrolling_interest",
    "equity share capital": "equity_share_capital", "inventories": "inventory",
}
SEC_CASH = {
    "net cash generated by operating activities": "operating_cash_flow",
    "net cash generated / (used in) from investing activities": "investing_cash_flow",
    "net cash used in investing activities": "investing_cash_flow",
    "net cash used in financing activities": "financing_cash_flow",
    "net cash generated by financing activities": "financing_cash_flow",
    "expenditure on property, plant and equipment and intangibles, net of sale proceeds": "net_capital_cash_flow",
    "expenditure on property, plant and equipment, net of sale proceeds": "net_capital_cash_flow",
}


def start_month(end: date, months: int) -> date:
    month = end.year * 12 + end.month - months
    return date(month // 12, month % 12 + 1, 1)


def sec_windows(rows: list[list[str]], section: str) -> dict[int, tuple[date | None, date]]:
    if len(rows) < 2 or rows[0][0].lower() != "particulars":
        return {}
    windows = {}
    for column, title in enumerate(rows[0][1:], 1):
        second = rows[1][column] if column < len(rows[1]) else ""
        try:
            if section == "balance" and title.lower() == "as at":
                end = datetime.strptime(second, "%B %d, %Y").date()
                windows[column] = None, end
                continue
            match = re.fullmatch(r"(Quarter|Half-year|Year) ended ([A-Za-z]+) (\d{1,2}),?\s*(\d{4})?", title, re.I)
            if not match:
                continue
            kind, month, day, year = match.groups()
            end = datetime.strptime(f"{month} {day} {year or second}", "%B %d %Y").date()
            months = {"quarter": 3, "half-year": 6, "year": 12}[kind.lower()]
            if end.day == monthrange(end.year, end.month)[1]:
                windows[column] = start_month(end, months), end
        except ValueError:
            continue
    return windows


def parse_sec_statements(raw: bytes) -> list[StatementLine]:
    # Only the already supported Infosys consolidated Ind AS exhibit qualifies.
    if not parse_infosys(raw):
        return []
    soup = BeautifulSoup(raw, "html.parser")
    result = []
    for index, table in enumerate(soup.find_all("table")):
        context = before_table(table).lower()
        if "crore" not in context or "standalone" in context:
            continue
        if re.search(r"audited consolidated statement of cash flows", context):
            section, mapping = "cash_flow", SEC_CASH
        elif re.search(r"audited consolidated balance sheet\s*\(", context):
            section, mapping = "balance", SEC_BALANCE
        elif re.search(r"statement of consolidated (?:un)?audited results of infosys limited and its subsidiaries", context):
            section, mapping = "income", SEC_INCOME
        else:
            continue
        try:
            rows = table_rows(table)
        except (ValueError, TypeError, OverflowError):
            continue
        windows = sec_windows(rows, section)
        subsection = ""
        for row_index, row in enumerate(rows[2:], 2):
            if not row:
                continue
            label = row[0]
            lower = normalize(label).lower().rstrip(":")
            if lower in {"current assets", "non-current assets", "current liabilities", "non-current liabilities",
                         "profit attributable to", "total comprehensive income attributable to"}:
                subsection = lower
            metric = mapping.get(lower)
            if section == "income" and subsection == "profit attributable to" and lower in {"owners of the company", "owners of the parent"}:
                metric = "profit_attributable_to_owners"
            if section == "balance" and lower == "investments":
                metric = {"current assets": "current_investments", "non-current assets": "noncurrent_investments"}.get(subsection)
            if section == "balance" and lower == "lease liabilities":
                metric = {"current liabilities": "current_lease_liabilities", "non-current liabilities": "noncurrent_lease_liabilities"}.get(subsection)
            if section == "balance" and lower == "borrowings":
                metric = {"current liabilities": "current_borrowings", "non-current liabilities": "noncurrent_borrowings"}.get(subsection)
            if section == "income" and lower.startswith("earnings per equity share"):
                subsection = "eps"
            if section == "income" and subsection == "eps":
                if re.match(r"^basic(?:\s|$)", lower):
                    metric = "basic_eps"
                elif re.match(r"^diluted(?:\s|$)", lower):
                    metric = "diluted_eps"
            if section == "income" and lower.startswith("paid up share capital"):
                metric = "paid_up_share_capital"
            if section == "balance" and lower == "prepaid expenses":
                metric = "prepaid_expenses"
            if not metric:
                continue
            scale = "per_share" if metric in {"basic_eps", "diluted_eps"} else "crore"
            for column, (start, end) in windows.items():
                if column >= len(row):
                    continue
                value = decimal_value(row[column])
                if value is not None:
                    result.append(StatementLine(section, metric, value, start, end, row[column], label,
                                                f"table:{index};row:{row_index};column:{column}", scale))
    # Conflicting values from equally scoped tables in a filing are unavailable.
    grouped: dict[tuple, list[StatementLine]] = {}
    for item in result:
        grouped.setdefault((item.section, item.metric, item.start, item.end), []).append(item)
    return [items[0] for items in grouped.values() if len({item.value for item in items}) == 1]


def cited_line(line: StatementLine, revision: EvidenceRevision, filing: Filing) -> dict:
    return {
        "metric": line.metric, "value": str(line.value), "scale": line.scale,
        "period_start": line.start.isoformat() if line.start else None, "period_end": line.end.isoformat(),
        "scope": line.scope, "basis": line.basis, "currency": "INR",
        "row_label": line.label, "raw_value": line.raw_value, "locator": line.locator,
        "revision_id": revision.id, "content_hash": revision.content_hash, "official_url": filing.official_url,
        "provider": filing.provider, "accession": filing.accession,
        "accepted_at": filing.accepted_at.isoformat() if filing.accepted_at else None,
    }


def load_statement_groups(db, issuer: Issuer, start: date, end: date, *,
                          as_of: datetime | None = None, additional_ends: set[date] | None = None,
                          provider: str | None = None, revision_ids: list[int] | None = None) -> dict:
    # Direct filings for the selected and opening dates, plus already indexed
    # comparative revisions. Each statement uses one complete source revision.
    opening = start - timedelta(days=1)
    fiscal_opening = date(end.year if end.month >= 4 else end.year - 1, 3, 31)
    wanted = {end, opening, fiscal_opening} | (additional_ends or set())
    now = datetime.now(timezone.utc)
    cutoff = as_of or now
    comparative = select(Fact.revision_id).where(Fact.period_end.in_(wanted))
    statement = select(EvidenceRevision, Filing).join(Filing).where(
        Filing.issuer_id == issuer.id, EvidenceRevision.source_mode == "live",
        Filing.accepted_at <= cutoff, EvidenceRevision.fetched_at <= now, Filing.exhibit != "shareholding",
        (EvidenceRevision.reporting_period_end.in_(wanted) | EvidenceRevision.id.in_(comparative)),
    )
    if provider:
        statement = statement.where(Filing.provider == provider)
    if revision_ids is not None:
        statement = statement.where(EvidenceRevision.id.in_(revision_ids))
    records = db.execute(statement.order_by(
        (EvidenceRevision.reporting_period_end == end).desc(), Filing.accepted_at.desc(), EvidenceRevision.id.desc(),
    ).limit(60)).all()
    by_format = {}
    seen = set()
    for revision, filing in records:
        if revision.content_hash in seen or not revision.raw_document:
            continue
        seen.add(revision.content_hash)
        if hashlib.sha256(revision.raw_document).hexdigest() != revision.content_hash:
            continue
        if filing.provider == "edgar" and issuer.id == "issuer_infosys":
            lines = parse_sec_statements(revision.raw_document)
        elif filing.provider == "nse" and issuer.isin and revision.reporting_period_end:
            lines = parse_nse_statements(revision.raw_document, filing.document_url or filing.official_url,
                                         issuer.nse_symbol, issuer.isin, revision.reporting_period_end)
        else:
            continue
        if not lines:
            continue
        groups = by_format.setdefault((lines[0].scope, lines[0].basis), {})
        per_statement = {}
        for line in lines:
            if line.end not in wanted:
                continue
            key = line.section, line.start, line.end
            per_statement.setdefault(key, {})[line.metric] = cited_line(line, revision, filing)
        for key, values in per_statement.items():
            # Prefer direct filing then the latest eligible complete statement.
            direct = revision.reporting_period_end == key[2]
            rank = (direct, filing.accepted_at, len(values), revision.id)
            if key not in groups or rank > groups[key][0]:
                groups[key] = rank, values
    if not by_format:
        return {}

    def format_rank(item):
        (scope, _), groups = item
        exact = groups.get(("income", start, end))
        current = [rank for (_, _, finish), (rank, _) in groups.items() if finish == end]
        newest = max(rank[1] for rank, _ in groups.values())
        return bool(current), scope == "consolidated", bool(exact), newest

    _, groups = max(by_format.items(), key=format_rank)
    return {key: item[1] for key, item in groups.items()}


def statement_format(groups: dict) -> tuple[str | None, str | None]:
    sample = next((line for group in groups.values() for line in group.values()), {})
    return sample.get("scope"), sample.get("basis")
