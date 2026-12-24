"""Cache official dated market archives and validated closing prices."""

from alembic import op
import sqlalchemy as sa

revision = "0007_market_data"
down_revision = "0006_private_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "market_sessions",
        sa.Column("trade_date", sa.Date(), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("official_url", sa.Text(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(64)),
        sa.Column("raw_archive", sa.LargeBinary()),
    )
    op.create_table(
        "market_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("trade_date", sa.Date(), sa.ForeignKey("market_sessions.trade_date"), nullable=False),
        sa.Column("isin", sa.String(12), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("close", sa.Numeric(20, 6), nullable=False),
        sa.Column("traded_volume", sa.Numeric(24, 0), nullable=False),
        sa.Column("raw_close", sa.String(40), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.UniqueConstraint("trade_date", "isin", "symbol"),
    )
    op.create_index("ix_market_prices_trade_date", "market_prices", ["trade_date"])


def downgrade():
    op.drop_table("market_prices")
    op.drop_table("market_sessions")
