from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class IssuerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    symbol: str
    nse_symbol: str
    cik: str | None
    isin: str | None
    market_segment: str | None
    industry: str | None
    live_data_available: bool = False


class QuarterOut(BaseModel):
    period_start: date
    period_end: date
    source_mode: str
    period_type: str


class FactOut(BaseModel):
    id: int
    metric: str
    period_start: date
    period_end: date
    period_type: str
    value: str
    currency: str
    scale: str
    basis: str
    scope: str
    row_label: str | None
    raw_value: str | None
    definition: str | None
    locator: str
    source_mode: str
    official_url: str
    provider: str
    document_url: str | None
    accession: str
    exhibit: str
    revision_id: int
    content_hash: str
    accepted_at: datetime | None = None
    fetched_at: datetime | None = None

class PeriodRange(BaseModel):
    period_start: date
    period_end: date
    period_type: str


class HistoricalTrendPoint(PeriodRange):
    value: str | None = None
    source: FactOut | None = None
    gap_reason: str | None = None


class HistoricalMetric(BaseModel):
    metric: str
    scale: str
    current: FactOut
    baseline: FactOut | None = None
    current_value: str | None = None
    baseline_value: str | None = None
    absolute_change: str | None = None
    growth_percent: str | None = None
    percentage_point_change: str | None = None
    gap_reason: str | None = None
    current_gap_reason: str | None = None
    growth_gap_reason: str | None = None
    sign_change: bool = False
    material_change: bool | None = None
    prior_reported: FactOut | None = None
    formula: str | None = None
    trend: list[HistoricalTrendPoint]


class HistoricalReport(BaseModel):
    issuer_id: str
    selected_period: PeriodRange
    baseline_period: PeriodRange
    baseline_mode: Literal["yoy", "qoq"]
    evidence_cutoff: datetime
    rows: list[HistoricalMetric]


class PeerSubject(BaseModel):
    issuer_id: str
    name: str
    nse_symbol: str
    industry: str | None
    intake_status: str
    checked_at: datetime | None = None
    intake_message: str | None = None
    has_selected_period: bool


class PeerValue(BaseModel):
    source: FactOut | None = None
    value: str | None = None
    scale: str | None = None
    gap_reason: str | None = None
    yoy_percent: str | None = None
    yoy_change_pp: str | None = None
    yoy_gap_reason: str | None = None
    prior_year_source: FactOut | None = None
    prior_year_value: str | None = None
    prior_reported: FactOut | None = None


class PeerMetric(BaseModel):
    metric: str
    primary: PeerValue
    peer: PeerValue
    spread: str | None = None
    spread_scale: str | None = None
    spread_gap_reason: str | None = None
    growth_spread_pp: str | None = None
    growth_spread_gap_reason: str | None = None


class PeerReport(BaseModel):
    primary: PeerSubject
    peer: PeerSubject
    selected_period: PeriodRange
    prior_year_period: PeriodRange
    earlier_common_periods: list[PeriodRange]
    evidence_cutoff: datetime
    rows: list[PeerMetric]



class InvestigationRequest(BaseModel):
    mode: Literal["historical", "peer"] = "historical"
    primary_issuer_id: str = Field(min_length=1, max_length=40)
    peer_issuer_id: str | None = Field(default=None, max_length=40)
    period_end: date | None = None
    period_start: date | None = None
    baseline: Literal["yoy", "qoq"] = "yoy"
    question: str = Field(default="What changed in revenue and profit, and what do the financial disclosures say?", min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_goal(self):
        if self.mode == "peer":
            if not self.peer_issuer_id or self.peer_issuer_id == self.primary_issuer_id:
                raise ValueError("A peer investigation requires two distinct issuers.")
            if self.baseline != "yoy":
                raise ValueError("Peer investigations use year-over-year comparisons.")
        elif self.peer_issuer_id:
            raise ValueError("Historical investigations have one issuer.")
        if self.period_start and not self.period_end:
            raise ValueError("A reporting start date requires an end date.")
        return self


class AnalysisRunOut(BaseModel):
    id: str
    status: str
    progress: str
    created_at: datetime
    updated_at: datetime
    trace: list[dict]
    request: dict
    attempts: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    report: dict | None = None
    error: str | None = None


class ReportFeedbackIn(BaseModel):
    finding_index: int | None = Field(default=None, ge=0)
    message: str = Field(min_length=3, max_length=1500)
