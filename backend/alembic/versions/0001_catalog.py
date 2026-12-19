"""Create issuer catalog and immutable evidence foundations."""

from alembic import op
import sqlalchemy as sa

revision = "0001_catalog"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    issuers = op.create_table(
        "issuers",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False, unique=True),
        sa.Column("nse_symbol", sa.String(20), nullable=False, unique=True),
        sa.Column("cik", sa.String(10), nullable=False, unique=True),
    )
    op.bulk_insert(issuers, [
        {"id": "issuer_infosys", "name": "Infosys Limited", "symbol": "INFY", "nse_symbol": "INFY", "cik": "0001067491"},
        {"id": "issuer_wipro", "name": "Wipro Limited", "symbol": "WIT", "nse_symbol": "WIPRO", "cik": "0001123799"},
    ])
    op.create_table(
        "filings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("issuer_id", sa.String(40), sa.ForeignKey("issuers.id"), nullable=False),
        sa.Column("accession", sa.String(25), nullable=False),
        sa.Column("exhibit", sa.String(30), nullable=False),
        sa.Column("official_url", sa.Text, nullable=False),
        sa.UniqueConstraint("issuer_id", "accession", "exhibit"),
    )
    op.create_table(
        "evidence_revisions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("filing_id", sa.Integer, sa.ForeignKey("filings.id"), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("parser_version", sa.String(40), nullable=False),
        sa.Column("source_mode", sa.String(10), nullable=False),
        sa.UniqueConstraint("filing_id", "content_hash", "parser_version", "source_mode"),
    )
    op.create_table(
        "facts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("revision_id", sa.Integer, sa.ForeignKey("evidence_revisions.id"), nullable=False),
        sa.Column("metric", sa.String(60), nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("value", sa.Numeric(30, 8), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("scale", sa.String(20), nullable=False),
        sa.Column("basis", sa.String(30), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("locator", sa.Text, nullable=False),
        sa.UniqueConstraint("revision_id", "metric", "period_start", "period_end", "locator"),
    )


def downgrade():
    op.drop_table("facts")
    op.drop_table("evidence_revisions")
    op.drop_table("filings")
    op.drop_table("issuers")
