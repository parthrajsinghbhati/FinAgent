"""Store original documents, source metadata and issuer refresh state."""

from alembic import op
import sqlalchemy as sa

revision = "0002_live_intake"
down_revision = "0001_catalog"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("filings", sa.Column("form", sa.String(10)))
    op.add_column("filings", sa.Column("accepted_at", sa.DateTime(timezone=True)))
    op.add_column("evidence_revisions", sa.Column("raw_document", sa.LargeBinary))
    op.add_column("evidence_revisions", sa.Column("fetched_at", sa.DateTime(timezone=True)))
    op.add_column("evidence_revisions", sa.Column("reporting_quarter", sa.Date))
    op.add_column("facts", sa.Column("row_label", sa.Text))
    op.add_column("facts", sa.Column("raw_value", sa.String(60)))
    op.add_column("facts", sa.Column("definition", sa.String(100)))
    op.create_table(
        "issuer_intake_state",
        sa.Column("issuer_id", sa.String(40), sa.ForeignKey("issuers.id"), primary_key=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text),
    )


def downgrade():
    op.drop_table("issuer_intake_state")
    for column in ("definition", "raw_value", "row_label"):
        op.drop_column("facts", column)
    for column in ("reporting_quarter", "fetched_at", "raw_document"):
        op.drop_column("evidence_revisions", column)
    op.drop_column("filings", "accepted_at")
    op.drop_column("filings", "form")
