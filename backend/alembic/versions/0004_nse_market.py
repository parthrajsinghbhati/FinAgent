"""Track NSE identities and support financial reporting periods and sources."""

from alembic import op
import sqlalchemy as sa

revision = "0004_nse_market"
down_revision = "0003_expand_catalog"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("issuers", sa.Column("isin", sa.String(12)))
    op.add_column("issuers", sa.Column("market_segment", sa.String(12)))
    op.add_column("issuers", sa.Column("industry", sa.String(100)))
    op.add_column("issuers", sa.Column("catalog_active", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("issuers", sa.Column("catalog_synced_at", sa.DateTime(timezone=True)))
    op.create_unique_constraint("uq_issuers_isin", "issuers", ["isin"])
    op.add_column("filings", sa.Column("provider", sa.String(10), server_default="edgar", nullable=False))
    op.add_column("filings", sa.Column("document_url", sa.Text))
    op.execute("UPDATE filings SET document_url = official_url")
    op.alter_column("evidence_revisions", "reporting_quarter", new_column_name="reporting_period_end")
    op.add_column("facts", sa.Column("period_type", sa.String(12), server_default="quarter", nullable=False))


def downgrade():
    op.drop_column("facts", "period_type")
    op.alter_column("evidence_revisions", "reporting_period_end", new_column_name="reporting_quarter")
    op.drop_column("filings", "document_url")
    op.drop_column("filings", "provider")
    op.drop_constraint("uq_issuers_isin", "issuers", type_="unique")
    for column in ("catalog_synced_at", "catalog_active", "industry", "market_segment", "isin"):
        op.drop_column("issuers", column)
