from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Computed, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from finagent.db import Base


class Issuer(Base):
    __tablename__ = "issuers"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    symbol: Mapped[str] = mapped_column(String(20), unique=True)
    nse_symbol: Mapped[str] = mapped_column(String(20), unique=True)
    cik: Mapped[str | None] = mapped_column(String(10), unique=True)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(120)), server_default="{}", default=list)
    isin: Mapped[str | None] = mapped_column(String(12), unique=True)
    market_segment: Mapped[str | None] = mapped_column(String(12))
    industry: Mapped[str | None] = mapped_column(String(100))
    catalog_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    catalog_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Filing(Base):
    __tablename__ = "filings"
    __table_args__ = (UniqueConstraint("issuer_id", "accession", "exhibit"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    issuer_id: Mapped[str] = mapped_column(ForeignKey("issuers.id"))
    accession: Mapped[str] = mapped_column(String(25))
    exhibit: Mapped[str] = mapped_column(String(30))
    official_url: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(10), server_default="edgar")
    document_url: Mapped[str | None] = mapped_column(Text)
    form: Mapped[str | None] = mapped_column(String(10))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvidenceRevision(Base):
    __tablename__ = "evidence_revisions"
    __table_args__ = (UniqueConstraint("filing_id", "content_hash", "parser_version", "source_mode"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id"))
    content_hash: Mapped[str] = mapped_column(String(64))
    parser_version: Mapped[str] = mapped_column(String(40))
    source_mode: Mapped[str] = mapped_column(String(10))
    raw_document: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reporting_period_end: Mapped[date | None] = mapped_column(Date)


class Fact(Base):
    __tablename__ = "facts"
    __table_args__ = (UniqueConstraint("revision_id", "metric", "period_start", "period_end", "locator"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("evidence_revisions.id"))
    metric: Mapped[str] = mapped_column(String(60))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    period_type: Mapped[str] = mapped_column(String(12), server_default="quarter")
    value: Mapped[Decimal] = mapped_column(Numeric(30, 8))
    currency: Mapped[str] = mapped_column(String(3))
    scale: Mapped[str] = mapped_column(String(20))
    basis: Mapped[str] = mapped_column(String(30))
    scope: Mapped[str] = mapped_column(String(20))
    locator: Mapped[str] = mapped_column(Text)
    row_label: Mapped[str | None] = mapped_column(Text)
    raw_value: Mapped[str | None] = mapped_column(String(60))
    definition: Mapped[str | None] = mapped_column(String(100))


class IssuerIntakeState(Base):
    __tablename__ = "issuer_intake_state"

    issuer_id: Mapped[str] = mapped_column(ForeignKey("issuers.id"), primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)

class Passage(Base):
    __tablename__ = "passages"
    __table_args__ = (
        UniqueConstraint("revision_id", "index_version", "locator"),
        Index("ix_passages_search", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("evidence_revisions.id"), index=True)
    index_version: Mapped[str] = mapped_column(String(40))
    locator: Mapped[str] = mapped_column(Text)
    section: Mapped[str] = mapped_column(String(160))
    passage_text: Mapped[str] = mapped_column(Text)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english'::regconfig, passage_text)", persisted=True),
    )


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key", name="uq_analysis_runs_owner_key"),)

    owner_id: Mapped[str | None] = mapped_column(String(128), index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request: Mapped[dict] = mapped_column(JSONB)
    source_mode: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), index=True)
    progress: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    trace: Mapped[list] = mapped_column(JSONB)
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)


class ReportFeedback(Base):
    __tablename__ = "report_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id"), index=True)
    owner_id: Mapped[str] = mapped_column(String(128))
    finding_index: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MarketSession(Base):
    __tablename__ = "market_sessions"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    official_url: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    raw_archive: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)


class MarketPrice(Base):
    __tablename__ = "market_prices"
    __table_args__ = (UniqueConstraint("trade_date", "isin", "symbol"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(ForeignKey("market_sessions.trade_date"), index=True)
    isin: Mapped[str] = mapped_column(String(12))
    symbol: Mapped[str] = mapped_column(String(20))
    close: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    traded_volume: Mapped[Decimal] = mapped_column(Numeric(24, 0))
    raw_close: Mapped[str] = mapped_column(String(40))
    source_row: Mapped[int] = mapped_column(Integer)


class BenchmarkSession(Base):
    __tablename__ = "benchmark_sessions"

    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    raw_archive: Mapped[bytes | None] = mapped_column(LargeBinary)
