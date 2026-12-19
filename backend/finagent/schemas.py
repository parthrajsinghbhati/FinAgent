from datetime import date

from pydantic import BaseModel, ConfigDict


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
