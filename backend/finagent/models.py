from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, LargeBinary, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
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
