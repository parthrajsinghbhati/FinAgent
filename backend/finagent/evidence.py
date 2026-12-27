"""Shared evidence contracts for official filing adapters."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


class IntakeError(Exception):
    """Safe, user-facing upstream or evidence error."""


@dataclass(frozen=True)
class Observation:
    metric: str
    period_start: date
    period_end: date
    value: Decimal
    raw_value: str
    row_label: str
    scale: str
    definition: str
    locator: str
    basis: str = "US GAAP"
    scope: str = "consolidated"
    period_type: str = "quarter"


@dataclass(frozen=True)
class ParsedResult:
    period_end: date
    observations: tuple[Observation, ...]


@dataclass(frozen=True)
class FilingCandidate:
    accession: str
    form: str
    accepted_at: datetime


@dataclass(frozen=True)
class DownloadedResult:
    filing: FilingCandidate
    exhibit: str
    url: str
    raw: bytes
    parsed: ParsedResult
    provider: str
    parser_version: str
    document_url: str
