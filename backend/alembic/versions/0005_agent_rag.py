"""Add immutable filing passages, full-text retrieval, and persisted agent runs."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

revision = "0005_agent_rag"
down_revision = "0004_nse_market"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE SCHEMA IF NOT EXISTS langgraph")
    op.create_table(
        "passages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("revision_id", sa.Integer, sa.ForeignKey("evidence_revisions.id"), nullable=False),
        sa.Column("index_version", sa.String(40), nullable=False),
        sa.Column("locator", sa.Text, nullable=False),
        sa.Column("section", sa.String(160), nullable=False),
        sa.Column("passage_text", sa.Text, nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("search_vector", TSVECTOR, sa.Computed("to_tsvector('english'::regconfig, passage_text)", persisted=True), nullable=False),
        sa.UniqueConstraint("revision_id", "index_version", "locator"),
    )
    op.create_index("ix_passages_revision_id", "passages", ["revision_id"])
    op.create_index("ix_passages_search", "passages", ["search_vector"], postgresql_using="gin")
    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("idempotency_key", sa.String(100), unique=True),
        sa.Column("request", JSONB, nullable=False),
        sa.Column("source_mode", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("progress", sa.String(60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("trace", JSONB, nullable=False),
        sa.Column("result", JSONB),
        sa.Column("error", sa.Text),
    )
    op.create_index("ix_analysis_runs_status", "analysis_runs", ["status"])


def downgrade():
    op.drop_table("analysis_runs")
    op.drop_table("passages")
