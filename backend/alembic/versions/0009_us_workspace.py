"""Support U.S. issuer records and hash-verified narrative sources."""

from alembic import op
import sqlalchemy as sa

revision = "0009_us_workspace"
down_revision = "0008_risk_benchmark"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("issuers", "nse_symbol", existing_type=sa.String(20), new_column_name="archived_symbol", nullable=True)
    op.drop_constraint("issuers_symbol_key", "issuers", type_="unique")
    op.add_column("evidence_revisions", sa.Column("narrative_document", sa.LargeBinary()))
    op.add_column("evidence_revisions", sa.Column("narrative_hash", sa.String(64)))


def downgrade():
    op.drop_column("evidence_revisions", "narrative_hash")
    op.drop_column("evidence_revisions", "narrative_document")
    op.create_unique_constraint("issuers_symbol_key", "issuers", ["symbol"])
    op.alter_column("issuers", "archived_symbol", existing_type=sa.String(20), new_column_name="nse_symbol", nullable=False)
