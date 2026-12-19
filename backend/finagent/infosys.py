"""Extract only validated quarterly columns of Infosys consolidated Ind AS tables."""

import re
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup, Tag

from finagent.evidence import Observation, ParsedResult

PARSER_VERSION = "infosys-ind-as-v1"
HEADING = re.compile(
    r"statement of consolidated (?:un)?audited results of infosys limited and its subsidiaries",
    re.I,
)
QUARTER_HEADER = re.compile(
    r"quarter ended ([a-z]+) (\d{1,2}),?\s*(\d{4})?", re.I
)


def normalize(text: str) -> str:
    return " ".join(text.split())


def before_table(table: Tag) -> str:
    # Restrict scope to the immediate heading and units; stop at the previous table.
    paragraphs = []
    for sibling in table.previous_siblings:
        if not isinstance(sibling, Tag):
            continue
        if sibling.name == "table" or len(paragraphs) >= 7:
            break
        text = normalize(sibling.get_text(" ", strip=True))
        if text:
            images = " ".join(img.get("src", "") + " " + img.get("alt", "") for img in sibling.find_all("img"))
            paragraphs.append(text + " " + images)
    return " ".join(reversed(paragraphs))


def table_rows(table: Tag) -> list[list[str]]:
    rows = []
    for row in table.find_all("tr"):
        if row.find_parent("table") is not table:
            continue
        cells = row.find_all(["td", "th"], recursive=False)
        expanded = []
        for cell in cells:
            if cell.get("rowspan", "1") != "1":
                # The supported statement layout has no row spans. Refuse
                # ambiguous alignment rather than guessing column positions.
                return []
            span = int(cell.get("colspan", "1"))
            if not 1 <= span <= 15:
                return []
            expanded.extend([normalize(cell.get_text(" ", strip=True))] * span)
        rows.append(expanded)
    return rows


def quarter_columns(rows: list[list[str]]) -> dict[int, tuple[date, date]]:
    for i, row in enumerate(rows[:4]):
        if not row or row[0].lower() != "particulars":
            continue
        years = rows[i + 1] if i + 1 < len(rows) else []
        quarters = {}
        for column, header in enumerate(row):
            match = QUARTER_HEADER.fullmatch(header)
            if not match:
                continue
            month, day, year = match.groups()
            year = year or (years[column] if column < len(years) else "")
            if not re.fullmatch(r"\d{4}", year):
                return {}
            try:
                end = datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date()
            except ValueError:
                return {}
            # Infosys reports calendar-aligned three-month periods.
            if end.month not in {3, 6, 9, 12} or end.day != monthrange(end.year, end.month)[1]:
                return {}
            quarters[column] = (date(end.year, end.month - 2, 1), end)
        return quarters
    return {}


def decimal_value(value: str) -> Decimal | None:
    text = value.replace(",", "").replace(" ", "").replace("−", "-")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def extract_table(rows: list[list[str]], table_index: int) -> ParsedResult | None:
    quarters = quarter_columns(rows)
    if not quarters:
        return None
    observations = []
    section = ""
    for row_index, row in enumerate(rows):
        if not row:
            continue
        label = row[0]
        lower = label.lower().rstrip(":")
        if lower.startswith("profit attributable to"):
            section = "profit"
        elif lower.startswith("total comprehensive income attributable to"):
            section = "comprehensive"
        elif lower.startswith("earnings per") and "share" in lower:
            section = "eps"

        if lower == "revenue from operations":
            metric, scale, definition = "revenue_from_operations", "crore", "reported_revenue_from_operations"
        elif section == "profit" and lower in {"owners of the company", "owners of the parent"}:
            metric, scale, definition = "profit_attributable_to_owners", "crore", "reported_profit_attributable_to_owners"
        elif section == "eps" and re.match(r"^basic(?:\s|$)", lower):
            metric, scale, definition = "basic_eps", "per_share", "reported_basic_earnings_per_equity_share"
        else:
            continue

        for column, (start, end) in quarters.items():
            if column >= len(row):
                continue
            value = decimal_value(row[column])
            if value is None:
                continue
            observations.append(Observation(
                metric, start, end, value, row[column], label, scale, definition,
                f"table:{table_index};row:{row_index};column:{column}",
            ))
    latest = max(end for _, end in quarters.values())
    required = {"revenue_from_operations", "profit_attributable_to_owners", "basic_eps"}
    latest_metrics = {fact.metric for fact in observations if fact.period_end == latest}
    # A release excerpt or unrelated table must not displace a full result.
    if not required.issubset(latest_metrics):
        return None
    keys = [(fact.metric, fact.period_end) for fact in observations]
    if len(set(keys)) != len(keys):
        return None
    return ParsedResult(latest, tuple(observations))


def parse_infosys(raw: bytes) -> ParsedResult | None:
    soup = BeautifulSoup(raw, "html.parser")
    for index, table in enumerate(soup.find_all("table")):
        context = before_table(table)
        if not HEADING.search(context):
            continue
        if not re.search(r"ind[-\s]?as|indian accounting standards", context, re.I):
            continue
        if not re.search(r"(?:₹|rupee|inr|rs\.?)\s*(?:[^)]{0,25}\s)?crore|crore[^)]{0,120}rupee", context, re.I):
            # The SEC exhibit embeds its rupee symbol as an image.
            if "crore" not in context.lower() or "rupee-symbol" not in context.lower():
                continue
        try:
            parsed = extract_table(table_rows(table), index)
        except (ValueError, TypeError, OverflowError):
            continue
        if parsed:
            return parsed
    return None
