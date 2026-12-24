"""Cache official daily benchmark archives."""

from alembic import op
import sqlalchemy as sa

revision = "0008_risk_benchmark"
down_revision = "0007_market_data"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "benchmark_sessions",
        sa.Column("trade_date", sa.Date(), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(64)),
        sa.Column("raw_archive", sa.LargeBinary()),
    )


def downgrade():
    op.drop_table("benchmark_sessions")
